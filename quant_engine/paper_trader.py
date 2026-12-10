"""10-day live paper-trading challenge engine with post-close analysis, pre-armed next-day triggers, and dynamic stop ratcheting."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import threading
from typing import Optional
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from quant_engine.data_sources import (
    fetch_daily_institutional_snapshot,
    fetch_liquid_tw_universe,
    fetch_realtime_quotes,
    fetch_stock_history,
    fetch_tw_sector_map,
    fetch_universe_histories,
    normalize_symbol,
)
from quant_engine.portfolio_optimizer import (
    compute_lw_portfolio_risk_metrics,
    compute_pit_top100_mask,
    record_forward_oos_snapshot,
)
from quant_engine.rigorous_audit import (
    SEALED_LOCK_PATH,
    TRIAL_REGISTRY_PATH,
    US_SEALED_LOCK_PATH,
    compute_trade_statistical_audit,
)
from quant_engine.strategies import (
    HORIZON_SPECS,
    compute_causal_ret60_ranks,
    compute_causal_sector_ranks,
    compute_horizon_features,
    compute_universe_breadth,
    run_horizon_backtest,
)
from quant_engine.us_market import (
    fetch_us_earnings_blackout,
    fetch_us_realtime_quotes,
    fetch_us_sector_map,
    fetch_us_stock_history,
    fetch_us_universe,
    fetch_us_universe_histories,
    normalize_us_symbol,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
PAPER_DIR = ROOT_DIR / "llm-wiki" / "paper_trading"
STATE_PATH = PAPER_DIR / "portfolio_state.json"
US_STATE_PATH = PAPER_DIR / "us_portfolio_state.json"
DAILY_DIR = PAPER_DIR / "daily_logs"
JOURNAL_PATH = ROOT_DIR / "llm-wiki" / "wiki" / "experiments" / "paper-10day-journal.md"
US_JOURNAL_PATH = ROOT_DIR / "llm-wiki" / "wiki" / "experiments" / "paper-10day-journal-us.md"

_TAIPEI_TZ = ZoneInfo("Asia/Taipei")
_NY_TZ = ZoneInfo("America/New_York")
_PAPER_LOCK = threading.RLock()
_MARKET_SCHEDULE = {
    "tw": {"tz": _TAIPEI_TZ, "open_hm": (9, 0), "close_hm": (13, 35), "trigger_hm": (13, 45)},
    "us": {"tz": _NY_TZ, "open_hm": (9, 30), "close_hm": (16, 5), "trigger_hm": (16, 20)},
}


def _norm_market(market: Optional[str]) -> str:
    return "us" if str(market or "tw").lower() == "us" else "tw"


def _state_path(market: Optional[str] = "tw") -> Path:
    return US_STATE_PATH if _norm_market(market) == "us" else STATE_PATH


def _journal_path(market: Optional[str] = "tw") -> Path:
    return US_JOURNAL_PATH if _norm_market(market) == "us" else JOURNAL_PATH


def _now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _default_state(market: str = "tw") -> dict:
    mkt = _norm_market(market)
    is_us = mkt == "us"
    cap = 100_000.0 if is_us else 1_000_000.0
    return {
        "initialized": False,
        "market": mkt,
        "currency": "USD" if is_us else "NTD",
        "initial_capital": cap,
        "cash": cap,
        "target_days": 10,
        "odd_lot": True,
        "strategy_mode": "wave_compound",
        "max_positions": 3,
        "max_per_sector": 2,
        "top_n": 180 if is_us else 200,
        "hot_sector_filter": True,
        "fee_discount": 0.0 if is_us else 0.60,
        "tax_rate": 0.0 if is_us else 0.003,
        "slippage_bps": 5.0 if is_us else 10.0,
        "started_at": None,
        "last_updated": None,
        "auto_schedule_enabled": True,
        "last_auto_market_date": None,
        "last_auto_run_at": None,
        "day_count": 0,
        "status": "IDLE",
        "latest_breadth_pct": None,
        "positions": [],
        "trades": [],
        "daily_snapshots": [],
        "optimization_log": [],
        "tomorrow_plan": {
            "analysis_close_date": None,
            "generated_at": None,
            "market_breadth_pct": None,
            "allow_new_entries": False,
            "buy_watchlist": [],
            "exit_watch_rules": [],
        },
    }


def get_auto_schedule_info(
    market: str = "tw",
    state: Optional[dict] = None,
    now_utc: Optional[datetime] = None,
) -> dict:
    """Compute next post-close auto-update timestamp (DST-aware) and whether current time should trigger."""
    mkt = _norm_market(market)
    cfg = _MARKET_SCHEDULE[mkt]
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now_mkt = now.astimezone(cfg["tz"])
    now_mkt_date = now_mkt.strftime("%Y-%m-%d")
    hm = (now_mkt.hour, now_mkt.minute)

    st = state if state is not None else {}
    enabled = bool(st.get("auto_schedule_enabled", True))
    initialized = bool(st.get("initialized", False))
    status = str(st.get("status", "IDLE"))
    last_auto = st.get("last_auto_market_date")
    analysis_close = (st.get("tomorrow_plan") or {}).get("analysis_close_date")

    trig_h, trig_m = cfg["trigger_hm"]
    is_weekday = now_mkt.weekday() < 5
    past_trigger = hm >= (trig_h, trig_m)
    is_open = is_weekday and (cfg["open_hm"] <= hm <= cfg["close_hm"])

    should_run = (
        initialized
        and enabled
        and status == "ACTIVE"
        and is_weekday
        and past_trigger
        and last_auto != now_mkt_date
        and analysis_close != now_mkt_date
    )

    # Next post-close schedule converted to Taipei time for clear display
    cand = now_mkt.replace(hour=trig_h, minute=trig_m, second=0, microsecond=0)
    for _ in range(10):
        cand_date = cand.strftime("%Y-%m-%d")
        if cand.weekday() < 5 and cand > now_mkt and cand_date != last_auto and cand_date != analysis_close:
            break
        cand = cand + timedelta(days=1)
    next_taipei = cand.astimezone(_TAIPEI_TZ).strftime("%Y-%m-%d %H:%M")

    return {
        "enabled": enabled,
        "market_tz": "America/New_York" if mkt == "us" else "Asia/Taipei",
        "trigger_local": f"{trig_h:02d}:{trig_m:02d} {'EST/EDT' if mkt == 'us' else 'TST'}",
        "next_run_taipei": next_taipei,
        "is_market_open_now": is_open,
        "should_run_post_close": should_run,
        "last_auto_market_date": last_auto,
        "last_auto_run_at": st.get("last_auto_run_at"),
    }


def load_paper_state(market: str = "tw") -> dict:
    mkt = _norm_market(market)
    PAPER_DIR.mkdir(parents=True, exist_ok=True)
    path = _state_path(mkt)
    if not path.exists():
        base = _default_state(mkt)
        base["auto_schedule"] = get_auto_schedule_info(mkt, base)
        return base
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        base = _default_state(mkt)
        base.update(loaded)
        base["market"] = mkt
        base["currency"] = "USD" if mkt == "us" else "NTD"
        base["auto_schedule"] = get_auto_schedule_info(mkt, base)
        return base
    except Exception:
        base = _default_state(mkt)
        base["auto_schedule"] = get_auto_schedule_info(mkt, base)
        return base


def save_paper_state(state: dict, market: Optional[str] = None) -> dict:
    mkt = _norm_market(market or state.get("market"))
    PAPER_DIR.mkdir(parents=True, exist_ok=True)
    DAILY_DIR.mkdir(parents=True, exist_ok=True)
    state["market"] = mkt
    state["last_updated"] = _now_iso()
    state["auto_schedule"] = get_auto_schedule_info(mkt, state)
    _state_path(mkt).write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return state


def _snapshot_holdings(state: dict) -> list[dict]:
    """Build compact per-position buy/current price snapshot for daily observation logs."""
    out: list[dict] = []
    for pos in state.get("positions", []):
        entry_p = float(pos["entry_price"])
        cur_p = float(pos.get("current_price") or entry_p)
        ret_pct = (
            float(pos["unrealized_pct"])
            if pos.get("unrealized_pct") is not None
            else (((cur_p / entry_p - 1.0) * 100.0) if entry_p > 0 else 0.0)
        )
        out.append(
            {
                "symbol": pos["symbol"],
                "name": pos.get("name", pos["symbol"]),
                "shares": int(pos["shares"]),
                "entry_price": round(entry_p, 2),
                "current_price": round(cur_p, 2),
                "return_pct": round(ret_pct, 2),
            }
        )
    return out


def _snapshot_closed_trades(state: dict, date_str: str) -> list[dict]:
    """Build compact closed-trade summary (entry -> exit price) for a given snapshot date."""
    return [
        {
            "symbol": t["symbol"],
            "name": t.get("name", t["symbol"]),
            "shares": int(t["shares"]),
            "entry_price": round(float(t["entry_price"]), 2),
            "exit_price": round(float(t["exit_price"]), 2),
            "return_pct": round(float(t["return_pct"]), 2),
            "exit_reason": t.get("exit_reason", ""),
        }
        for t in state.get("trades", [])
        if t.get("exit_date") == date_str
    ]


def _sync_today_snapshot(state: dict, date_str: str) -> None:
    """Keep today's snapshot synchronized with latest equity, holdings, and closed trades."""
    snaps = state.get("daily_snapshots", [])
    if not snaps or snaps[-1].get("date") != date_str:
        return
    summary = state.get("summary", {})
    snaps[-1].update(
        {
            "timestamp": _now_iso(),
            "equity": summary.get("equity", snaps[-1].get("equity", 0)),
            "cash": summary.get("cash", snaps[-1].get("cash", 0)),
            "invested_value": summary.get("invested_value", snaps[-1].get("invested_value", 0)),
            "daily_return_pct": summary.get("daily_return_pct", snaps[-1].get("daily_return_pct", 0.0)),
            "cum_return_pct": summary.get("cum_return_pct", snaps[-1].get("cum_return_pct", 0.0)),
            "open_count": len(state.get("positions", [])),
            "holdings": _snapshot_holdings(state),
            "closed_trades": _snapshot_closed_trades(state, date_str),
        }
    )


def _load_sealed_stat_benchmark(market: str) -> Optional[dict]:
    """Read frozen Sealed OOS statistical benchmark for the active market if available."""
    mkt = _norm_market(market)
    lock_path = US_SEALED_LOCK_PATH if mkt == "us" else SEALED_LOCK_PATH
    if not lock_path.exists():
        return None
    try:
        data = json.loads(lock_path.read_text(encoding="utf-8"))
        if mkt == "us":
            m = data.get("oos_metrics", {})
            sa = data.get("statistical_audit", {})
            return {
                "market": "us",
                "period": data.get("frozen_config", {}).get("oos_period", "2024-01-01 ~"),
                "cagr_pct": m.get("cagr_pct"),
                "sharpe": m.get("sharpe"),
                "max_drawdown_pct": m.get("max_drawdown_pct"),
                "win_rate_pct": m.get("win_rate_pct"),
                "profit_factor": m.get("profit_factor"),
                **sa,
            }
        wf = data.get("oos_walkforward_portfolio", {})
        h_short = (data.get("oos_horizons", {}).get("horizons") or [{}])[0]
        return {
            "market": "tw",
            "period": data.get("oos_horizons", {}).get("window", "2024-01-01 ~"),
            "cagr_pct": wf.get("cagr_pct"),
            "sharpe": wf.get("sharpe"),
            "max_drawdown_pct": wf.get("max_drawdown_pct"),
            "win_rate_pct": h_short.get("win_rate_pct"),
            "wilson_lb_pct": h_short.get("wilson_lb_pct"),
            "binomial_p_value": h_short.get("binomial_p_value"),
            "total_trades": h_short.get("total_trades"),
            "profit_factor": wf.get("profit_factor"),
        }
    except Exception:
        return None


def _recompute_summary(state: dict) -> dict:
    """Recompute equity, realized/unrealized PnL, win rate, and returns from positions/trades."""
    cash = float(state["cash"])
    invested = 0.0
    unrealized_total = 0.0
    sell_rate = 0.001425 * float(state["fee_discount"]) + float(state["tax_rate"])
    buy_fee = 0.001425 * float(state["fee_discount"])
    is_wave = str(state.get("strategy_mode", "wave_compound")) == "wave_compound"
    breadth_pct = float(state.get("latest_breadth_pct") or 50.0)
    trail_mult = 3.2 if breadth_pct >= 55.0 else 2.2

    for pos in state["positions"]:
        shares = int(pos["shares"])
        entry_p = float(pos["entry_price"])
        atr = max(float(pos.get("entry_atr", entry_p * 0.02)), entry_p * 0.005)
        cur_p = float(pos.get("current_price") or entry_p)
        mkt_val = shares * cur_p
        invested += mkt_val
        entry_cost = float(pos["entry_cost"])
        net_est = mkt_val * (1.0 - sell_rate) - entry_cost
        pos["market_value"] = round(mkt_val, 0)
        pos["unrealized_pnl"] = round(net_est, 0)
        pos["unrealized_pct"] = round((net_est / entry_cost * 100.0) if entry_cost > 0 else 0.0, 2)
        pos["stop_distance_pct"] = round(((cur_p - float(pos["trail_stop"])) / cur_p * 100.0) if cur_p > 0 else 0.0, 2)
        pos["today_stop_price"] = round(float(pos["trail_stop"]), 2)
        pos["today_catastrophe_stop"] = round(float(pos.get("catastrophe_stop", entry_p - 3.0 * atr)), 2)
        pos["today_ratchet_trigger"] = round(entry_p + (1.2 if is_wave else 1.0) * atr, 2)
        pos["today_breakeven_price"] = round(entry_p * (1.0 + buy_fee + sell_rate + (0.002 if is_wave else 0.003)), 2)
        pos["today_target_price"] = 0.0 if is_wave else round(entry_p + 2.0 * atr, 2)
        pos["today_trail_mult"] = trail_mult if is_wave else 1.9
        unrealized_total += net_est

    equity = cash + invested
    init_cap = float(state["initial_capital"])
    cum_ret = (equity / init_cap - 1.0) * 100.0 if init_cap > 0 else 0.0

    trades = state["trades"]
    wins = sum(1 for t in trades if float(t["net_pnl"]) > 0)
    win_rate = (wins / len(trades) * 100.0) if trades else 0.0
    realized_total = sum(float(t["net_pnl"]) for t in trades)

    snaps = state["daily_snapshots"]
    prev_eq = float(snaps[-2]["equity"]) if len(snaps) >= 2 else init_cap
    today_str = _today_str()
    if snaps and snaps[-1]["date"] != today_str:
        prev_eq = float(snaps[-1]["equity"])
    daily_ret = (equity / prev_eq - 1.0) * 100.0 if prev_eq > 0 else 0.0

    reg_trials = 1
    if TRIAL_REGISTRY_PATH.exists():
        try:
            reg_trials = max(int(json.loads(TRIAL_REGISTRY_PATH.read_text(encoding="utf-8")).get("total_trials", 1)), 1)
        except Exception:
            pass
    live_stat = compute_trade_statistical_audit(
        [float(t.get("return_pct", 0.0)) for t in trades],
        total_trials=reg_trials,
    )
    prev_lw = state.get("summary", {}).get("lw_risk") if isinstance(state.get("summary"), dict) else None
    state["summary"] = {
        "equity": round(equity, 0),
        "cash": round(cash, 0),
        "invested_value": round(invested, 0),
        "realized_pnl": round(realized_total, 0),
        "unrealized_pnl": round(unrealized_total, 0),
        "cum_return_pct": round(cum_ret, 2),
        "daily_return_pct": round(daily_ret, 2),
        "win_rate_pct": round(win_rate, 1),
        "total_trades": len(trades),
        "open_count": len(state["positions"]),
        "days_completed": len(snaps),
        "target_days": int(state["target_days"]),
        "statistical_audit": live_stat,
        "sealed_oos_benchmark": _load_sealed_stat_benchmark(state.get("market", "tw")),
    }
    if prev_lw is not None:
        state["summary"]["lw_risk"] = prev_lw
    return state


def _dynamic_ratchet_stop(pos: dict, live_price: float, atr_val: float, fee_discount: float, tax_rate: float) -> Optional[dict]:
    """Dynamically adjust trailing stop upward based on ATR profit tiers (never lowers stop)."""
    entry_p = float(pos["entry_price"])
    old_stop = float(pos["trail_stop"])
    atr = max(float(atr_val or pos.get("entry_atr", entry_p * 0.02)), entry_p * 0.005)
    pos["max_price_seen"] = round(max(float(pos.get("max_price_seen", entry_p)), live_price), 2)

    buy_fee = 0.001425 * fee_discount
    sell_fee = buy_fee + tax_rate
    breakeven_floor = entry_p * (1.0 + buy_fee + sell_fee + 0.003)

    gain_atr = (pos["max_price_seen"] - entry_p) / atr
    new_stop = old_stop
    reason = ""

    if gain_atr >= 1.0 and breakeven_floor > new_stop:
        new_stop = breakeven_floor
        reason = "保本棘輪觸發（浮盈達 1.0 ATR，鎖住稅費成本之上）"

    if gain_atr >= 1.8:
        profit_lock = entry_p + (pos["max_price_seen"] - entry_p) * 0.45
        if profit_lock > new_stop:
            new_stop = profit_lock
            reason = "鎖利棘輪觸發（浮盈達 1.8 ATR，鎖住 45% 峰值利潤）"

    if gain_atr >= 1.2:
        trail_candidate = pos["max_price_seen"] - 1.9 * atr
        if trail_candidate > new_stop:
            new_stop = trail_candidate
            reason = "動態波動跟隨上調（峰值回撤 1.9 ATR）"

    new_stop = round(new_stop, 2)
    if new_stop > old_stop + 0.01:
        pos["trail_stop"] = new_stop
        hist_entry = {"time": _now_iso(), "old_stop": round(old_stop, 2), "new_stop": new_stop, "reason": reason}
        pos.setdefault("stop_history", []).append(hist_entry)
        return hist_entry
    return None


def _build_exit_rules_for_position(pos: dict, latest_row: Optional[pd.Series], state: dict) -> dict:
    """Pre-compute tomorrow's exact exit triggers for an open position from today's closing bar."""
    entry_p = float(pos["entry_price"])
    atr = float(pos.get("entry_atr", entry_p * 0.02))
    buy_fee = 0.001425 * float(state["fee_discount"])
    sell_fee = buy_fee + float(state["tax_rate"])
    spec = HORIZON_SPECS["short"]
    is_wave = str(state.get("strategy_mode", "wave_compound")) == "wave_compound"
    max_hold = 60 if is_wave else spec.max_hold_days

    ratchet_trigger = round(entry_p + (1.2 if is_wave else 1.0) * atr, 2)
    breakeven_stop = round(entry_p * (1.0 + buy_fee + sell_fee + 0.003), 2)
    catastrophe_stop = round(float(pos.get("catastrophe_stop", entry_p - 3.0 * atr)), 2)
    target_profit = round(entry_p + (spec.target_atr or 2.0) * atr, 2)
    ema10 = round(float(latest_row["EMA_10"]), 2) if (latest_row is not None and pd.notna(latest_row.get("EMA_10"))) else None
    ema10_revert_price = round(max(ema10 or 0.0, entry_p * 1.016), 2) if ema10 is not None else round(entry_p * 1.016, 2)

    summary = (
        f"收盤跌破 {float(pos['trail_stop']):.2f} 停損（盤中 -3ATR {catastrophe_stop:.2f} 急崩止血）｜"
        f"收盤突破 {ratchet_trigger:.2f} 保本至 {breakeven_stop:.2f}｜"
        f"不設停利上限・最高點回落 3.2/2.2 ATR 移動棘輪追蹤｜滿 {max_hold} 天換血"
        if is_wave
        else f"收盤跌破 {float(pos['trail_stop']):.2f} 停損（盤中 -3ATR {catastrophe_stop:.2f} 急崩止血）｜"
        f"收盤突破 {ratchet_trigger:.2f} 停損上移至 {breakeven_stop:.2f}｜"
        f"達 {target_profit:.2f} 或站上 {ema10_revert_price:.2f} 停利｜"
        f"滿 {max_hold} 天強制換血"
    )
    return {
        "symbol": pos["symbol"],
        "name": pos.get("name", pos["symbol"]),
        "hold_days": int(pos.get("hold_days", 1)),
        "max_hold_days": max_hold,
        "hard_stop_price": round(float(pos["trail_stop"]), 2),
        "catastrophe_stop_price": catastrophe_stop,
        "ratchet_trigger_price": ratchet_trigger,
        "breakeven_lock_price": breakeven_stop,
        "target_profit_price": 0.0 if is_wave else target_profit,
        "ema10_revert_price": 0.0 if is_wave else ema10_revert_price,
        "rule_summary": summary,
    }


def _generate_optimization_diagnosis(state: dict, breadth: float) -> dict:
    """Evaluate current paper-trading performance and emit concrete optimization / risk diagnostics."""
    summary = state["summary"]
    trades = state["trades"]
    positions = state["positions"]
    plan = state.get("tomorrow_plan", {})
    n_candidates = len(plan.get("buy_watchlist", []))

    findings: list[str] = []
    actions: list[str] = []

    if breadth < 0.40:
        findings.append(f"收盤市場廣度偏弱（僅 {breadth*100:.1f}% 標的在 60MA 之上），低於 40% 安全門檻。")
        actions.append("已自動封鎖明日新開多單，保留現金以複製 2022 空頭僅 -1.32% 回撤的防守表現。")
    elif breadth >= 0.70:
        findings.append(f"收盤市場廣度強勢（{breadth*100:.1f}% 標的站上 60MA），今日篩出 {n_candidates} 檔高勝率明日預備買進股。")
    else:
        findings.append(f"收盤市場廣度中性偏多（{breadth*100:.1f}% 標的在 60MA 之上），今日篩出 {n_candidates} 檔明日預備買進股。")

    util = (summary["invested_value"] / max(summary["equity"], 1.0)) * 100.0
    is_us = _norm_market(state.get("market")) == "us"
    if (not is_us) and (not bool(state.get("odd_lot", True))) and float(state.get("initial_capital", 0.0)) < 500_000.0:
        findings.append("目前本金低於 50 萬且未勾選零股，高價強勢股會因單張金額不足而無法進場。")
        actions.append("建議於設定區勾選「允許零股精準控倉」，以波動率倒數權重正常建倉。")
    elif util < 25.0 and breadth >= 0.45 and len(positions) < int(state["max_positions"]) and n_candidates == 0:
        findings.append(f"目前資金利用率 {util:.1f}% 且今日盤後無深度拉回訊號，可維持百大母池等待族群拉回。")
        actions.append("維持族群熱度 + 波動率門檻不放水，確保進場結構品質。")

    if len(trades) >= 3:
        wr = summary["win_rate_pct"]
        stop_losses = sum(1 for t in trades if "STOP" in str(t.get("exit_reason", "")))
        if wr < 50.0:
            findings.append(f"已平倉勝率 {wr:.1f}% 暫低於 50%（停損出場 {stop_losses} 筆）。")
            actions.append("維持 2.1 ATR 停損並檢查預排進場股是否有重大跳空風險（已設開盤不追高上限 +3.5%）。")
        else:
            findings.append(f"已平倉勝率 {wr:.1f}%（共 {len(trades)} 筆）穩守 50% 目標之上。")

    if not actions:
        actions.append("已依據今日收盤結果預先設定明日進出場價格與動態棘輪停損線。")

    return {
        "timestamp": _now_iso(),
        "day_no": state["day_count"],
        "breadth_pct": round(breadth * 100.0, 1),
        "equity": summary["equity"],
        "cum_return_pct": summary["cum_return_pct"],
        "diagnosis": " ".join(findings),
        "recommendation": " ".join(actions),
    }


def _sync_paper_journal_md(state: dict) -> None:
    """Persist human-readable 10-day journal into llm-wiki/wiki/experiments/."""
    jpath = _journal_path(state.get("market"))
    jpath.parent.mkdir(parents=True, exist_ok=True)
    s = state.get("summary", {})
    plan = state.get("tomorrow_plan", {})
    cur = state.get("currency", "NTD")
    mkt_label = "US" if _norm_market(state.get("market")) == "us" else "TW"
    lines = [
        f"# 10-Day Live Paper Trading Challenge Journal ({mkt_label})",
        "",
        f"- **Status**: `{state['status']}` (`Day {s.get('days_completed', 0)} / {state['target_days']}`)",
        f"- **Started At**: `{state.get('started_at')}` | **Last Updated**: `{state.get('last_updated')}`",
        f"- **Initial Capital**: `{state['initial_capital']:,.0f} {cur}` | **Current Equity**: `{s.get('equity', 0):,.0f} {cur}` (`{s.get('cum_return_pct', 0):+.2f}%`)",
        f"- **Realized PnL**: `{s.get('realized_pnl', 0):+,.0f}` | **Win Rate**: `{s.get('win_rate_pct', 0):.1f}%` ({s.get('total_trades', 0)} trades)",
        "",
        "## Pre-Armed Tomorrow Plan",
        f"- **Based On Close**: `{plan.get('analysis_close_date')}` | **Breadth**: `{plan.get('market_breadth_pct')}%` | **Allow Entries**: `{plan.get('allow_new_entries')}`",
    ]
    for c in plan.get("buy_watchlist", []):
        lines.append(
            f"- **BUY WATCH `{c['symbol']}` ({c['name']})**: Hist WR `{c['hist_win_rate_pct']}%` (LB `{c['wilson_lb_pct']}%`), "
            f"Close `{c['signal_close']}`, Max Entry `{c['max_entry_price']}`, Preset Stop `{c['preset_stop_price']}`, Target `{c['preset_target_price']}`"
        )
    lines.extend([
        "",
        "## Daily Snapshots",
        f"| Day | Date | Equity ({cur}) | Daily % | Cum % | Breadth % | Open Pos | Buy -> Current Price |",
        "| :---: | :---: | ---: | ---: | ---: | ---: | :---: | :--- |",
    ])
    for idx, d in enumerate(state.get("daily_snapshots", []), start=1):
        parts = [
            f"{h['symbol']} ({h['shares']}sh): {h['entry_price']:.2f} -> {h['current_price']:.2f} ({h['return_pct']:+.2f}%)"
            for h in d.get("holdings", [])
        ]
        parts.extend(
            f"[平] {t['symbol']}: {t['entry_price']:.2f} -> {t['exit_price']:.2f} ({t['return_pct']:+.2f}%)"
            for t in d.get("closed_trades", [])
        )
        detail_str = "; ".join(parts) if parts else "空手"
        lines.append(
            f"| {idx} | {d['date']} | {d['equity']:,.0f} | {d['daily_return_pct']:+.2f}% | "
            f"{d['cum_return_pct']:+.2f}% | {d.get('breadth_pct', 0):.1f}% | {d.get('open_count', 0)} | {detail_str} |"
        )
    lines.extend(["", "## Autonomous Diagnostics & Stop Adjustments"])
    for log in state.get("optimization_log", [])[-10:]:
        lines.append(f"- **[{log['timestamp']}] Day {log['day_no']}**: {log['diagnosis']} -> {log['recommendation']}")
    jpath.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _load_market_context(state: dict) -> tuple[dict[str, pd.DataFrame], dict[str, str], dict[str, str], dict]:
    """Load top-N liquid TW or US stocks, histories, and live/close quotes merged as today's bar."""
    mkt = _norm_market(state.get("market"))
    top_n = int(state.get("top_n", 180 if mkt == "us" else 200))
    if mkt == "us":
        universe = fetch_us_universe(top_n=min(top_n, 180))
        name_map = {item["symbol"]: item.get("name", item["symbol"]) for item in universe}
        market_hints = {item["symbol"]: "US" for item in universe}
        ohlcv_map = fetch_us_universe_histories(universe, years=2, cache_ttl_seconds=3600)
        for pos in state["positions"]:
            sym = pos["symbol"]
            if sym not in ohlcv_map:
                df = fetch_us_stock_history(sym, years=2)
                if not df.empty:
                    ohlcv_map[sym] = df
        all_syms = list(dict.fromkeys([*ohlcv_map.keys(), *(p["symbol"] for p in state["positions"])]))
        live_map = {}
        try:
            for q in fetch_us_realtime_quotes(all_syms):
                live_map[q.symbol] = q
        except Exception:
            pass
        return ohlcv_map, name_map, market_hints, live_map

    universe = fetch_liquid_tw_universe(top_n=top_n)
    name_map = {item["symbol"]: item.get("name", item["symbol"]) for item in universe}
    market_hints = {item["symbol"]: item.get("market", "TWSE") for item in universe}
    ohlcv_map = fetch_universe_histories(universe, years=2, cache_ttl_seconds=3600, include_chips=True)
    insti_snap = fetch_daily_institutional_snapshot()

    for pos in state["positions"]:
        sym = pos["symbol"]
        if sym not in ohlcv_map:
            df = fetch_stock_history(sym, years=2, include_chips=False)
            if not df.empty:
                ohlcv_map[sym] = df

    all_syms = list(dict.fromkeys([*ohlcv_map.keys(), *(p["symbol"] for p in state["positions"])]))
    live_map = {}
    try:
        for q in fetch_realtime_quotes(all_syms, market_hints=market_hints):
            live_map[q.symbol] = q
    except Exception:
        pass

    today_str = _today_str()
    for sym, q in live_map.items():
        if sym not in ohlcv_map or np.isnan(q.price) or q.price <= 0:
            continue
        df = ohlcv_map[sym].copy()
        q_date_raw = (q.timestamp.split()[0] if q.timestamp else today_str).replace("/", "-")
        if len(q_date_raw) == 8 and q_date_raw.isdigit():
            q_date_raw = f"{q_date_raw[:4]}-{q_date_raw[4:6]}-{q_date_raw[6:8]}"
        bar_dt = pd.to_datetime(q_date_raw, errors="coerce")
        if pd.isna(bar_dt):
            bar_dt = pd.to_datetime(today_str)

        open_p = q.open if not np.isnan(q.open) and q.open > 0 else q.price
        high_p = q.high if not np.isnan(q.high) and q.high > 0 else max(open_p, q.price)
        low_p = q.low if not np.isnan(q.low) and q.low > 0 else min(open_p, q.price)
        vol_v = float(q.volume_shares) if q.volume_shares > 0 else float(df["Volume"].iloc[-1])
        insti_row = insti_snap.get(sym, {})
        df.loc[bar_dt] = {
            "Open": float(open_p),
            "High": float(high_p),
            "Low": float(low_p),
            "Close": float(q.price),
            "Volume": vol_v,
            "Foreign_Net": float(insti_row.get("Foreign_Net", 0.0)),
            "Trust_Net": float(insti_row.get("Trust_Net", 0.0)),
            "Dealer_Net": float(insti_row.get("Dealer_Net", 0.0)),
        }
        ohlcv_map[sym] = df.sort_index()

    return ohlcv_map, name_map, market_hints, live_map


def refresh_live_mtm(market: str = "tw") -> dict:
    """Refresh live market prices for all held positions and apply dynamic trailing stop ratchets."""
    mkt = _norm_market(market)
    state = load_paper_state(mkt)
    if not state.get("initialized"):
        return _recompute_summary(state)

    positions = state.get("positions", [])
    is_wave = str(state.get("strategy_mode", "wave_compound")) == "wave_compound"
    breadth_pct = float(state.get("latest_breadth_pct") or 50.0)
    buy_fee = 0.001425 * float(state["fee_discount"])
    sell_fee = buy_fee + float(state["tax_rate"])
    if positions:
        syms = [p["symbol"] for p in positions]
        try:
            quotes = fetch_us_realtime_quotes(syms) if mkt == "us" else fetch_realtime_quotes(syms)
            q_map = {q.symbol: q for q in quotes}
            for pos in positions:
                q = q_map.get(pos["symbol"])
                if q and not np.isnan(q.price) and q.price > 0:
                    live_p = float(q.price)
                    pos["current_price"] = round(live_p, 2)
                    pos["quote_time"] = q.timestamp
                    pos["name"] = q.name or pos.get("name", pos["symbol"])
                    entry_atr = float(pos.get("entry_atr", live_p * 0.02))
                    if is_wave:
                        entry_p = float(pos["entry_price"])
                        pos["max_price_seen"] = round(max(float(pos.get("max_price_seen", entry_p)), live_p), 2)
                        if (live_p - entry_p) >= 1.2 * entry_atr:
                            be_floor = round(entry_p * (1.0 + buy_fee + sell_fee + 0.002), 2)
                            if be_floor > float(pos["trail_stop"]):
                                old_s = float(pos["trail_stop"])
                                pos["trail_stop"] = be_floor
                                pos.setdefault("stop_history", []).append({"time": _now_iso(), "old_stop": old_s, "new_stop": be_floor, "reason": "波段保本棘輪（浮盈 1.2 ATR）"})
                        t_mult = 3.2 if breadth_pct >= 55.0 else 2.2
                        if (float(pos["max_price_seen"]) - entry_p) >= 2.0 * entry_atr:
                            trail_cand = round(float(pos["max_price_seen"]) - t_mult * entry_atr, 2)
                            if trail_cand > float(pos["trail_stop"]):
                                old_s = float(pos["trail_stop"])
                                pos["trail_stop"] = trail_cand
                                pos.setdefault("stop_history", []).append({"time": _now_iso(), "old_stop": old_s, "new_stop": trail_cand, "reason": f"波段移動停利追蹤（最高價回落 {t_mult} ATR）"})
                    else:
                        _dynamic_ratchet_stop(
                            pos,
                            live_p,
                            entry_atr,
                            float(state["fee_discount"]),
                            float(state["tax_rate"]),
                        )
        except Exception:
            pass

    _recompute_summary(state)
    _sync_today_snapshot(state, _today_str())
    return save_paper_state(state, mkt)


def init_paper_account(
    initial_capital: float = 1_000_000.0,
    target_days: int = 10,
    odd_lot: bool = True,
    top_n: int = 200,
    hot_sector_filter: bool = True,
    strategy_mode: str = "wave_compound",
    auto_run_day1: bool = True,
    market: str = "tw",
) -> dict:
    """Reset/create a 10-day live paper-trading challenge account with user capital."""
    mkt = _norm_market(market)
    mode = "wave_compound" if strategy_mode not in ("wave_compound", "defensive_short") else strategy_mode
    state = _default_state(mkt)
    state.update(
        {
            "initialized": True,
            "market": mkt,
            "currency": "USD" if mkt == "us" else "NTD",
            "initial_capital": float(initial_capital),
            "cash": float(initial_capital),
            "target_days": max(1, int(target_days)),
            "odd_lot": bool(odd_lot),
            "strategy_mode": mode,
            "max_positions": 3 if mode == "wave_compound" else 5,
            "top_n": max(20, min(int(top_n), 180 if mkt == "us" else 220)),
            "hot_sector_filter": bool(hot_sector_filter),
            "started_at": _now_iso(),
            "status": "ACTIVE",
        }
    )
    _recompute_summary(state)
    save_paper_state(state, mkt)
    if auto_run_day1:
        return run_daily_cycle(mkt)
    return state


def run_daily_cycle(market: str = "tw") -> dict:
    """Execute pre-armed rules on today's market, then run post-close analysis to pre-arm tomorrow's plan."""
    mkt = _norm_market(market)
    is_us = mkt == "us"
    state = load_paper_state(mkt)
    if not state.get("initialized"):
        raise RuntimeError("尚未設定模擬資金，請先輸入金額並啟動 10 日實戰。")

    today_str = _today_str()
    ohlcv_map, name_map, _, live_map = _load_market_context(state)
    market_breadth = compute_universe_breadth(ohlcv_map)
    latest_breadth = float(market_breadth.iloc[-1]) if not market_breadth.empty else 1.0
    state["latest_breadth_pct"] = round(latest_breadth * 100.0, 1)

    sector_map = fetch_us_sector_map() if is_us else fetch_tw_sector_map()
    sector_ranks = compute_causal_sector_ranks(ohlcv_map, sector_map)
    ret60_ranks = compute_causal_ret60_ranks(ohlcv_map)
    pit_masks = compute_pit_top100_mask(ohlcv_map, top_k=min(100, len(ohlcv_map)))
    has_chips = (
        False
        if is_us
        else sum(1 for df in ohlcv_map.values() if "Trust_Net" in df.columns and df["Trust_Net"].tail(20).abs().sum() > 0)
        >= max(5, len(ohlcv_map) // 5)
    )
    use_hot_sector = bool(state.get("hot_sector_filter", True)) and bool(sector_ranks)
    trust_filter_active = use_hot_sector and has_chips and (not is_us)
    bear_defense_active = use_hot_sector and (latest_breadth < 0.55)
    atr_pct_min = 0.015 if is_us else 0.022

    feature_map = {
        sym: compute_horizon_features(
            df,
            market_breadth=market_breadth,
            sector_rank=sector_ranks.get(sym),
            ret60_rank=ret60_ranks.get(sym),
            pit_top100=pit_masks.get(sym),
            require_hot_sector_vol=use_hot_sector,
            require_trust_acc=trust_filter_active,
            atr_pct_min=atr_pct_min,
        )
        for sym, df in ohlcv_map.items()
        if len(df) >= 130
    }

    fee_discount = float(state["fee_discount"])
    tax_rate = float(state["tax_rate"])
    slip = float(state["slippage_bps"]) / 10_000.0
    buy_fee = 0.001425 * fee_discount
    sell_fee = buy_fee + tax_rate
    spec = HORIZON_SPECS["short"]

    # 1. Execute exits on open positions using pre-armed triggers + dynamic ratchet
    surviving_positions = []
    for pos in state["positions"]:
        sym = pos["symbol"]
        q = live_map.get(sym)
        feats = feature_map.get(sym)
        last_row = feats.iloc[-1] if feats is not None and not feats.empty else None

        cur_price = float(q.price) if (q and not np.isnan(q.price) and q.price > 0) else (
            float(last_row["Close"]) if last_row is not None else float(pos["entry_price"])
        )
        atr_val = float(last_row["ATR"]) if (last_row is not None and pd.notna(last_row["ATR"])) else float(pos["entry_atr"])
        pos["current_price"] = round(cur_price, 2)
        if q:
            pos["quote_time"] = q.timestamp
            pos["name"] = q.name or pos.get("name", name_map.get(sym, sym))

        if pos.get("last_counted_date") != today_str:
            pos["hold_days"] = int(pos.get("hold_days", 0)) + 1
            pos["last_counted_date"] = today_str

        # Trial #13 & #16: evaluate normal stops on Close; wave_compound removes EMA10/+2ATR cap and rides 3.2/2.2 ATR trail
        is_wave = str(state.get("strategy_mode", "wave_compound")) == "wave_compound"
        eval_price = float(last_row["Close"]) if last_row is not None else cur_price
        cat_stop = float(pos.get("catastrophe_stop", float(pos["entry_price"]) - 3.0 * float(pos["entry_atr"])))

        exit_reason = None
        if cur_price <= cat_stop:
            exit_reason = "CATASTROPHE_STOP_3ATR"
        elif is_wave:
            pos["max_price_seen"] = round(max(float(pos.get("max_price_seen", pos["entry_price"])), eval_price), 2)
            entry_p = float(pos["entry_price"])
            entry_atr = float(pos["entry_atr"])
            if (eval_price - entry_p) >= 1.2 * entry_atr:
                be_floor = round(entry_p * (1.0 + buy_fee + sell_fee + 0.002), 2)
                if be_floor > float(pos["trail_stop"]):
                    old_s = float(pos["trail_stop"])
                    pos["trail_stop"] = be_floor
                    pos.setdefault("stop_history", []).append({"time": _now_iso(), "old_stop": old_s, "new_stop": be_floor, "reason": "波段保本棘輪（浮盈 1.2 ATR）"})
            t_mult = 3.2 if latest_breadth >= 0.55 else 2.2
            if (float(pos["max_price_seen"]) - entry_p) >= 2.0 * entry_atr:
                trail_cand = round(float(pos["max_price_seen"]) - t_mult * atr_val, 2)
                if trail_cand > float(pos["trail_stop"]):
                    old_s = float(pos["trail_stop"])
                    pos["trail_stop"] = trail_cand
                    pos.setdefault("stop_history", []).append({"time": _now_iso(), "old_stop": old_s, "new_stop": trail_cand, "reason": f"波段移動停利追蹤（最高價回落 {t_mult} ATR）"})
            if eval_price < float(pos["trail_stop"]):
                exit_reason = "CHANDELIER_WAVE"
            elif pos["hold_days"] >= 60:
                exit_reason = "TIME_EXIT"
        else:
            _dynamic_ratchet_stop(pos, eval_price, atr_val, fee_discount, tax_rate)
            if eval_price < float(pos["trail_stop"]):
                exit_reason = "STOP_RATCHET"
            elif (eval_price - float(pos["entry_price"])) >= (spec.target_atr or 2.0) * float(pos["entry_atr"]):
                exit_reason = "TARGET_PROFIT"
            elif (
                last_row is not None
                and pos["hold_days"] >= 2
                and eval_price >= float(last_row["EMA_10"])
                and eval_price >= float(pos["entry_price"]) * 1.016
            ):
                exit_reason = "EMA10_REVERT"
            elif pos["hold_days"] >= spec.max_hold_days:
                exit_reason = "TIME_EXIT"

        if exit_reason is not None:
            fill_p = cur_price * (1.0 - slip)
            shares = int(pos["shares"])
            revenue = shares * fill_p * (1.0 - sell_fee)
            net_pnl = revenue - float(pos["entry_cost"])
            ret_pct = (revenue / float(pos["entry_cost"]) - 1.0) * 100.0 if float(pos["entry_cost"]) > 0 else 0.0
            state["cash"] = float(state["cash"]) + revenue
            state["trades"].append(
                {
                    "symbol": sym,
                    "name": pos.get("name", name_map.get(sym, sym)),
                    "entry_date": pos["entry_date"],
                    "exit_date": today_str,
                    "entry_price": round(float(pos["entry_price"]), 2),
                    "exit_price": round(fill_p, 2),
                    "shares": shares,
                    "hold_days": pos["hold_days"],
                    "net_pnl": round(net_pnl, 0),
                    "return_pct": round(ret_pct, 2),
                    "exit_reason": exit_reason,
                }
            )
        else:
            surviving_positions.append(pos)

    state["positions"] = surviving_positions

    # 2. Execute any pre-armed tomorrow_plan entries with sector clustering cap & mode sizing
    is_wave_mode = str(state.get("strategy_mode", "wave_compound")) == "wave_compound"
    held_syms = {p["symbol"] for p in state["positions"]}
    max_pos = int(state["max_positions"])
    max_per_sector = int(state.get("max_per_sector", 2))
    held_sector_counts: dict[str, int] = {}
    for p in state["positions"]:
        scode = p.get("sector_code") or sector_map.get(p["symbol"], {}).get("code", f"SINGLE_{p['symbol']}")
        held_sector_counts[scode] = held_sector_counts.get(scode, 0) + 1

    prev_plan = state.get("tomorrow_plan", {})
    preset_buys = prev_plan.get("buy_watchlist", []) if prev_plan.get("allow_new_entries") else []

    if preset_buys and len(state["positions"]) < max_pos and latest_breadth >= 0.40:
        _recompute_summary(state)
        total_eq = float(state["summary"]["equity"])
        for item in preset_buys:
            if len(state["positions"]) >= max_pos:
                break
            sym = item["symbol"]
            sec_code = item.get("sector_code") or sector_map.get(sym, {}).get("code", f"SINGLE_{sym}")
            if sym in held_syms or sym not in feature_map:
                continue
            if held_sector_counts.get(sec_code, 0) >= max_per_sector:
                continue
            q = live_map.get(sym)
            feats = feature_map[sym]
            raw_price = float(q.open) if (q and not np.isnan(q.open) and q.open > 0) else (
                float(q.price) if (q and not np.isnan(q.price) and q.price > 0) else float(feats.iloc[-1]["Close"])
            )
            if raw_price <= 0 or raw_price > float(item["max_entry_price"]):
                continue
            fill_p = raw_price * (1.0 + slip)
            atr_val = float(item["atr"])
            atr_pct = float(item.get("atr_pct", (atr_val / max(raw_price, 1.0)) * 100.0)) / 100.0
            slot_weight = 0.33 if is_wave_mode else min(0.25, max(0.10, 0.008 / max(atr_pct, 0.01)))
            budget = min(total_eq * slot_weight, float(state["cash"]))
            raw_shares = budget / (fill_p * (1.0 + buy_fee))
            buy_shares = int(raw_shares) if (is_us or state.get("odd_lot", True)) else int(raw_shares // 1000) * 1000
            if buy_shares <= 0:
                continue
            cost = buy_shares * fill_p * (1.0 + buy_fee)
            if cost > float(state["cash"]):
                continue
            state["cash"] = float(state["cash"]) - cost
            init_stop = round(fill_p - (2.2 if is_wave_mode else spec.stop_atr) * atr_val, 2)
            cat_stop = round(fill_p - 3.0 * atr_val, 2)
            state["positions"].append(
                {
                    "symbol": sym,
                    "name": (q.name if q else None) or item.get("name", sym),
                    "sector_code": sec_code,
                    "sector_name": item.get("sector_name", "強勢族群"),
                    "shares": buy_shares,
                    "entry_date": today_str,
                    "last_counted_date": today_str,
                    "entry_price": round(fill_p, 2),
                    "current_price": round(float(q.price) if (q and not np.isnan(q.price) and q.price > 0) else raw_price, 2),
                    "entry_cost": round(cost, 2),
                    "entry_atr": round(atr_val, 2),
                    "trail_stop": init_stop,
                    "catastrophe_stop": cat_stop,
                    "max_price_seen": round(raw_price, 2),
                    "hold_days": 1,
                    "quote_time": q.timestamp if q else today_str,
                    "stop_history": [
                        {
                            "time": _now_iso(),
                            "old_stop": init_stop,
                            "new_stop": init_stop,
                            "reason": f"依前日盤後預排進場（權重 {slot_weight*100:.0f}% · 緊急止血 {cat_stop}）",
                        }
                    ],
                }
            )
            held_syms.add(sym)
            held_sector_counts[sec_code] = held_sector_counts.get(sec_code, 0) + 1

    # 3. Post-close analysis: screen structural setups on TODAY's close (zero Galton WR bias, sector cap <= 2)
    _recompute_summary(state)
    total_eq = float(state["summary"]["equity"])
    close_dates = [df.index[-1] for df in feature_map.values() if not df.empty]
    analysis_close_date = max(close_dates).strftime("%Y-%m-%d") if close_dates else today_str

    buy_watchlist = []
    if latest_breadth >= 0.40:
        ranked = []
        for sym, feats in feature_map.items():
            if sym in held_syms or feats.empty:
                continue
            row = feats.iloc[-1]
            if not (bool(row.get("Sig_short", False)) and pd.notna(row.get("ATR")) and float(row["ATR"]) > 0):
                continue
            # Keep 2y stats purely informational; do NOT hard-reject by small-sample individual WR (Galton fix)
            bt = run_horizon_backtest(
                sym,
                ohlcv_map[sym],
                "short",
                fee_discount=fee_discount,
                tax_rate=tax_rate,
                slippage_bps=float(state["slippage_bps"]),
                precomputed=feats,
            )
            wr = float(bt.metrics.get("win_rate_pct", 0.0))
            lb = float(bt.wilson_lb_pct)
            n_tr = int(bt.metrics.get("total_trades", 0))
            z5 = float(row["Z_5"]) if pd.notna(row["Z_5"]) else 0.0
            er20 = float(row["Efficiency_20"]) if pd.notna(row["Efficiency_20"]) else 0.0
            sec_rk = float(row.get("Sector_Rank", 0.5))
            ret60_rk = float(row.get("Ret60_Rank", 0.5))
            trust_20d = float(row.get("Trust_20D_Ratio", 0.0))
            composite = (
                ret60_rk * (40.0 if is_wave_mode else 10.0)
                + sec_rk * (30.0 if is_wave_mode else 35.0)
                + (-z5) * 10.0
                + er20 * 15.0
                + float(np.clip(trust_20d * 200.0, -5.0, 10.0))
            )
            ranked.append((composite, sym, row, wr, lb, n_tr, float(bt.metrics.get("profit_factor", 0.0))))

        ranked.sort(key=lambda x: x[0], reverse=True)
        earnings_info = (
            fetch_us_earnings_blackout([x[1] for x in ranked[: max_pos + 8]], within_days=4, ref_date=today_str)
            if is_us and ranked
            else {}
        )
        plan_sec_counts = dict(held_sector_counts)
        for composite, sym, row, wr, lb, n_tr, pf in ranked:
            if len(buy_watchlist) >= max_pos + 3:
                break
            if is_us and earnings_info.get(sym, {}).get("blackout"):
                continue
            close_p = float(row["Close"])
            atr_val = float(row["ATR"])
            sec_info = sector_map.get(sym, {})
            sec_code = sec_info.get("code", f"SINGLE_{sym}") if isinstance(sec_info, dict) else f"SINGLE_{sym}"
            sec_name = sec_info.get("name", "領漲個股") if isinstance(sec_info, dict) else "領漲個股"
            if plan_sec_counts.get(sec_code, 0) >= max_per_sector and len(buy_watchlist) < max_pos:
                continue
            sec_rk_pct = round(float(row.get("Sector_Rank", 0.5)) * 100.0, 1)
            ret60_rk_pct = round(float(row.get("Ret60_Rank", 0.5)) * 100.0, 1)
            vol_surge_val = round(float(row.get("Vol_Surge", 1.0)), 2)
            trust_20d_pct = round(float(row.get("Trust_20D_Ratio", 0.0)) * 100.0, 2)
            atr_pct_raw = float(row.get("ATR_Pct", 0.0))
            atr_pct_val = round(atr_pct_raw * 100.0, 2)
            slot_weight = 0.33 if is_wave_mode else min(0.25, max(0.10, 0.008 / max(atr_pct_raw, 0.01)))
            slot_budget = total_eq * slot_weight
            est_shares = int(slot_budget // (close_p * (1.0 + buy_fee))) if (is_us or state.get("odd_lot", True)) else int((slot_budget // (close_p * (1.0 + buy_fee))) // 1000) * 1000
            defense_tag = " · 空頭領頭羊防禦已啟動" if bear_defense_active else ""
            trust_tag = f" / 投信20日 {trust_20d_pct:+.2f}%" if trust_filter_active else ""
            earn_dt = earnings_info.get(sym, {}).get("next_earnings") if is_us else None
            earn_tag = f" · 下次財報 {earn_dt}" if earn_dt else ""
            unit_lbl = "USD" if is_us else "元"
            limit_lbl = "" if is_us else "且未漲停鎖死"
            init_stop_mult = 2.2 if is_wave_mode else spec.stop_atr
            buy_watchlist.append(
                {
                    "symbol": sym,
                    "name": (live_map[sym].name if sym in live_map else None) or name_map.get(sym, sym),
                    "sector_code": sec_code,
                    "sector_name": sec_name,
                    "sector_rank_pct": sec_rk_pct,
                    "ret60_rank_pct": ret60_rk_pct,
                    "vol_surge": vol_surge_val,
                    "trust_20d_ratio_pct": trust_20d_pct,
                    "atr_pct": atr_pct_val,
                    "planned_weight_pct": round(slot_weight * 100.0, 1),
                    "signal_close": round(close_p, 2),
                    "max_entry_price": round(close_p * 1.035, 2),
                    "atr": round(atr_val, 2),
                    "planned_shares": est_shares,
                    "preset_stop_price": round(close_p - init_stop_mult * atr_val, 2),
                    "preset_ratchet_price": round(close_p + (1.2 if is_wave_mode else 1.0) * atr_val, 2),
                    "preset_target_price": 0.0 if is_wave_mode else round(close_p + (spec.target_atr or 2.0) * atr_val, 2),
                    "hist_win_rate_pct": round(wr, 1),
                    "wilson_lb_pct": round(lb, 1),
                    "hist_trades": n_tr,
                    "hist_pf": round(pf, 2),
                    "score": round(composite, 1),
                    "next_earnings": earn_dt,
                    "entry_rule": f"[{sec_name} PR{sec_rk_pct:.0f}{trust_tag}{earn_tag} / 權重{slot_weight*100:.0f}% / ATR {atr_pct_val:.2f}%{defense_tag}] 明日開盤 <= {close_p * 1.035:.2f} {unit_lbl}{limit_lbl}則買進 {est_shares:,} 股；收盤停損 {close_p - init_stop_mult * atr_val:.2f}",
                }
            )
            plan_sec_counts[sec_code] = plan_sec_counts.get(sec_code, 0) + 1

    exit_watch_rules = [
        _build_exit_rules_for_position(
            pos,
            feature_map[pos["symbol"]].iloc[-1] if pos["symbol"] in feature_map and not feature_map[pos["symbol"]].empty else None,
            state,
        )
        for pos in state["positions"]
    ]

    state["tomorrow_plan"] = {
        "analysis_close_date": analysis_close_date,
        "generated_at": _now_iso(),
        "market_breadth_pct": state["latest_breadth_pct"],
        "allow_new_entries": latest_breadth >= 0.40,
        "bear_defense_active": bear_defense_active,
        "trust_filter_active": trust_filter_active,
        "buy_watchlist": buy_watchlist,
        "exit_watch_rules": exit_watch_rules,
    }

    # 4. Record today's snapshot + Ledoit-Wolf shrinkage risk + Blind Forward OOS Lock
    _recompute_summary(state)
    eq_now = max(float(state["summary"]["equity"]), 1.0)
    pos_syms = [p["symbol"] for p in state["positions"]]
    pos_weights = [(int(p["shares"]) * float(p.get("current_price", p["entry_price"]))) / eq_now for p in state["positions"]]
    state["summary"]["lw_risk"] = compute_lw_portfolio_risk_metrics(ohlcv_map, pos_syms, pos_weights)

    snaps = state["daily_snapshots"]
    snap_entry = {
        "date": today_str,
        "timestamp": _now_iso(),
        "equity": state["summary"]["equity"],
        "cash": state["summary"]["cash"],
        "invested_value": state["summary"]["invested_value"],
        "daily_return_pct": state["summary"]["daily_return_pct"],
        "cum_return_pct": state["summary"]["cum_return_pct"],
        "breadth_pct": state["latest_breadth_pct"],
        "open_count": len(state["positions"]),
        "holdings": _snapshot_holdings(state),
        "closed_trades": _snapshot_closed_trades(state, today_str),
    }
    if snaps and snaps[-1]["date"] == today_str:
        snaps[-1] = snap_entry
    else:
        snaps.append(snap_entry)

    state["day_count"] = len(snaps)
    state["status"] = "COMPLETED_10D" if state["day_count"] >= int(state["target_days"]) else "ACTIVE"
    _recompute_summary(state)
    state["summary"]["lw_risk"] = compute_lw_portfolio_risk_metrics(ohlcv_map, pos_syms, pos_weights)
    snap_entry["daily_return_pct"] = state["summary"]["daily_return_pct"]
    snap_entry["holdings"] = _snapshot_holdings(state)
    snap_entry["closed_trades"] = _snapshot_closed_trades(state, today_str)

    diag = _generate_optimization_diagnosis(state, latest_breadth)
    state["optimization_log"].append(diag)

    cfg = _MARKET_SCHEDULE[mkt]
    now_mkt = datetime.now(timezone.utc).astimezone(cfg["tz"])
    if now_mkt.weekday() < 5 and (now_mkt.hour, now_mkt.minute) >= cfg["trigger_hm"]:
        state["last_auto_market_date"] = now_mkt.strftime("%Y-%m-%d")
    elif analysis_close_date:
        state["last_auto_market_date"] = analysis_close_date

    save_paper_state(state, mkt)
    try:
        (DAILY_DIR / f"{today_str}_{mkt}.json").write_text(json.dumps(snap_entry, ensure_ascii=False, indent=2), encoding="utf-8")
        _sync_paper_journal_md(state)
        if not is_us:
            record_forward_oos_snapshot(
                {
                    "pool": "PIT_Top100_from_200",
                    "sector_rank_min": 0.65,
                    "atr_pct_min": 0.022,
                    "breadth_bear_switch": 0.55,
                    "trust_20d_ratio_min": 0.0,
                    "max_per_sector": max_per_sector,
                    "sizing": "inv_atr_0.008",
                    "stop_mode": "close_t1_plus_catastrophe_3atr",
                },
                snapshot={
                    **snap_entry,
                    "watchlist_count": len(buy_watchlist),
                    "watchlist_symbols": [w["symbol"] for w in buy_watchlist],
                    "lw_ann_vol_pct": state["summary"]["lw_risk"]["ann_vol_pct"],
                },
            )
    except Exception:
        pass
    return state


def adjust_position_stop(symbol: str, new_stop: float, reason: str = "手動/策略微調停損點", market: str = "tw") -> dict:
    """Adjust trailing stop for an open paper-trading position and log to stop_history."""
    mkt = _norm_market(market)
    state = load_paper_state(mkt)
    bare = normalize_us_symbol(symbol) if mkt == "us" else normalize_symbol(symbol)
    found = False
    for pos in state.get("positions", []):
        if pos["symbol"] == bare:
            old_stop = float(pos["trail_stop"])
            pos["trail_stop"] = round(float(new_stop), 2)
            pos.setdefault("stop_history", []).append(
                {"time": _now_iso(), "old_stop": old_stop, "new_stop": round(float(new_stop), 2), "reason": reason}
            )
            found = True
            break
    if not found:
        raise KeyError(f"Position {bare} not found")
    _recompute_summary(state)
    _sync_today_snapshot(state, _today_str())
    return save_paper_state(state, mkt)


def manual_close_position(symbol: str, market: str = "tw") -> dict:
    """Manually close an open position at live price (or last known price)."""
    mkt = _norm_market(market)
    state = load_paper_state(mkt)
    bare = normalize_us_symbol(symbol) if mkt == "us" else normalize_symbol(symbol)
    target = None
    remaining = []
    for pos in state.get("positions", []):
        if pos["symbol"] == bare and target is None:
            target = pos
        else:
            remaining.append(pos)
    if target is None:
        raise KeyError(f"Position {bare} not found")

    live_p = float(target.get("current_price") or target["entry_price"])
    try:
        quotes = fetch_us_realtime_quotes([bare]) if mkt == "us" else fetch_realtime_quotes([bare])
        if quotes and not np.isnan(quotes[0].price) and quotes[0].price > 0:
            live_p = float(quotes[0].price)
    except Exception:
        pass

    slip = float(state["slippage_bps"]) / 10_000.0
    sell_fee = 0.001425 * float(state["fee_discount"]) + float(state["tax_rate"])
    fill_p = live_p * (1.0 - slip)
    shares = int(target["shares"])
    revenue = shares * fill_p * (1.0 - sell_fee)
    net_pnl = revenue - float(target["entry_cost"])
    ret_pct = (revenue / float(target["entry_cost"]) - 1.0) * 100.0 if float(target["entry_cost"]) > 0 else 0.0

    state["cash"] = float(state["cash"]) + revenue
    state["positions"] = remaining
    state["trades"].append(
        {
            "symbol": bare,
            "name": target.get("name", bare),
            "entry_date": target["entry_date"],
            "exit_date": _today_str(),
            "entry_price": round(float(target["entry_price"]), 2),
            "exit_price": round(fill_p, 2),
            "shares": shares,
            "hold_days": int(target.get("hold_days", 1)),
            "net_pnl": round(net_pnl, 0),
            "return_pct": round(ret_pct, 2),
            "exit_reason": "MANUAL_EXIT",
        }
    )
    _recompute_summary(state)
    _sync_today_snapshot(state, _today_str())
    _sync_paper_journal_md(state)
    return save_paper_state(state, mkt)


def set_auto_schedule(enabled: bool, market: str = "tw") -> dict:
    """Enable or pause automatic post-close cycle and intraday MTM scheduling."""
    mkt = _norm_market(market)
    with _PAPER_LOCK:
        state = load_paper_state(mkt)
        state["auto_schedule_enabled"] = bool(enabled)
        return save_paper_state(state, mkt)


def _is_market_session_settled(market: str, target_date_str: str) -> bool:
    """Check via benchmark quote (2330 for TW, SPY for US) whether target_date_str actually traded."""
    mkt = _norm_market(market)
    try:
        if mkt == "us":
            quotes = fetch_us_realtime_quotes(["SPY"])
            if not quotes or not quotes[0].timestamp:
                return False
            dt_taipei = datetime.strptime(quotes[0].timestamp[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=_TAIPEI_TZ)
            return dt_taipei.astimezone(_NY_TZ).strftime("%Y-%m-%d") == target_date_str
        quotes = fetch_realtime_quotes(["2330"])
        if not quotes or not quotes[0].timestamp:
            return False
        return quotes[0].timestamp[:10] == target_date_str
    except Exception:
        return False


def run_scheduled_paper_tick(
    now_utc: Optional[datetime] = None,
    settled_checker=None,
) -> dict[str, str]:
    """Run due post-close cycles (13:45 TST / 16:20 NY) or intraday 5-min MTM refreshes for TW and US."""
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    checker = settled_checker or _is_market_session_settled
    actions: dict[str, str] = {}

    for mkt in ("tw", "us"):
        with _PAPER_LOCK:
            state = load_paper_state(mkt)
            if not state.get("initialized") or not bool(state.get("auto_schedule_enabled", True)):
                actions[mkt] = "idle_or_disabled"
                continue
            info = get_auto_schedule_info(mkt, state, now_utc=now)
            cfg = _MARKET_SCHEDULE[mkt]
            now_mkt = now.astimezone(cfg["tz"])
            target_dt = now_mkt.strftime("%Y-%m-%d")

            if info["should_run_post_close"]:
                if checker(mkt, target_dt):
                    updated = run_daily_cycle(mkt)
                    updated["last_auto_market_date"] = target_dt
                    updated["last_auto_run_at"] = _now_iso()
                    save_paper_state(updated, mkt)
                    actions[mkt] = f"ran_post_close:{target_dt}"
                else:
                    # Wait up to 90 min past trigger in case feed is slightly delayed; after that mark holiday/skip
                    trig_h, trig_m = cfg["trigger_hm"]
                    mins_past = (now_mkt.hour * 60 + now_mkt.minute) - (trig_h * 60 + trig_m)
                    if mins_past >= 90:
                        state["last_auto_market_date"] = target_dt
                        save_paper_state(state, mkt)
                        actions[mkt] = f"skipped_holiday:{target_dt}"
                    else:
                        actions[mkt] = f"waiting_close_settle:{target_dt}"
            elif info["is_market_open_now"] and state.get("positions"):
                last_upd = state.get("last_updated")
                stale = True
                if last_upd:
                    try:
                        last_dt = datetime.strptime(str(last_upd)[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=_TAIPEI_TZ)
                        stale = (now.astimezone(_TAIPEI_TZ) - last_dt).total_seconds() >= 270
                    except Exception:
                        stale = True
                if stale:
                    refresh_live_mtm(mkt)
                    actions[mkt] = "refreshed_intraday_mtm"
                else:
                    actions[mkt] = "intraday_fresh"
            else:
                actions[mkt] = "waiting_next_close"
    return actions
