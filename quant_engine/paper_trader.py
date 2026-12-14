"""10-day live paper-trading challenge engine with post-close analysis, pre-armed next-day triggers, and dynamic stop ratcheting."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import threading
from typing import Optional
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from quant_engine.ai_optimizer import dispatch_ai_strategy_review, sync_ai_reviews_from_disk
from quant_engine.macro_signals import (
    get_latest_tw_sox_signal,
    get_latest_us_macro_sweep_status,
)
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
    compute_causal_vpvr_poc,
    compute_horizon_features,
    compute_spy_ema50_gate,
    compute_universe_breadth,
    compute_wave_max_hold_days,
    compute_wave_trail_params,
    passes_tw_breakout_b5_entry,
    passes_tw_medquant_entry,
    passes_wave_entry_gate,
    rank_protected_momentum_candidates,
    run_horizon_backtest,
    score_tw_breakout_b5_candidate,
    score_tw_medquant_candidate,
    score_wave_candidate,
    should_veto_wave_stop_by_ema20,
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


def _wave_be_atr(market: Optional[str] = "tw") -> float:
    """Breakeven ratchet trigger multiple in ATR units for wave_compound (US: A1 0.9 ATR, TW: C0 1.2 ATR)."""
    return 0.9 if _norm_market(market) == "us" else 1.2


def _max_entry_mult(market: Optional[str] = "tw") -> float:
    """Maximum next-day T+1 Open vs prior close multiplier (US: +7.0% uncapped-equivalent, TW: +3.5%)."""
    return 1.07 if _norm_market(market) == "us" else 1.035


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
        "strategy_mode": "wave_compound" if is_us else "tri_engine",
        "max_positions": 3 if is_us else 6,
        "max_per_sector": 2,
        "top_n": 180 if is_us else 200,
        "hot_sector_filter": True,
        "fee_discount": 0.0 if is_us else 0.60,
        "tax_rate": 0.0 if is_us else 0.003,
        "slippage_bps": 5.0 if is_us else 10.0,
        "started_at": None,
        "last_updated": None,
        "auto_schedule_enabled": True,
        "auto_ai_review_enabled": True,
        "last_auto_market_date": None,
        "last_auto_run_at": None,
        "last_ai_triggered_key": None,
        "last_ai_call_date": None,
        "day_count": 0,
        "status": "IDLE",
        "latest_breadth_pct": None,
        "positions": [],
        "trades": [],
        "daily_snapshots": [],
        "optimization_log": [],
        "ai_reviews": [],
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
        sync_ai_reviews_from_disk(base, mkt)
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
    is_wave = str(state.get("strategy_mode", "wave_compound")) in ("tri_engine", "wave_compound", "dual_engine")
    is_us = _norm_market(state.get("market", "tw")) == "us"
    be_mult = _wave_be_atr(state.get("market", "tw")) if is_wave else 1.0
    breadth_pct = float(state.get("latest_breadth_pct") or 50.0)

    for pos in state["positions"]:
        shares = int(pos["shares"])
        entry_p = float(pos["entry_price"])
        atr = max(float(pos.get("entry_atr", entry_p * 0.02)), entry_p * 0.005)
        cur_p = float(pos.get("current_price") or entry_p)
        max_p = max(float(pos.get("max_price_seen", entry_p)), cur_p)
        is_mom = pos.get("sleeve") == "MOM_25"
        is_med = pos.get("sleeve") in ("MED_50", "MED_33")
        is_bo = pos.get("sleeve") == "BO_33"
        is_qqq_sweep = pos.get("sleeve") == "QQQ_SWEEP"
        _, trail_mult, _ = compute_wave_trail_params(
            is_us=is_us,
            entry_price=entry_p,
            entry_atr=atr,
            cur_atr=float(pos.get("latest_atr", atr)),
            max_price=max_p,
            breadth=breadth_pct / 100.0,
        )
        mkt_val = shares * cur_p
        invested += mkt_val
        entry_cost = float(pos["entry_cost"])
        net_est = mkt_val * (1.0 - sell_rate) - entry_cost
        pos["market_value"] = round(mkt_val, 0)
        pos["unrealized_pnl"] = round(net_est, 0)
        pos["unrealized_pct"] = round((net_est / entry_cost * 100.0) if entry_cost > 0 else 0.0, 2)
        if is_qqq_sweep:
            pos["stop_distance_pct"] = 0.0
            pos["today_stop_price"] = 0.0
            pos["today_catastrophe_stop"] = 0.0
            pos["today_ratchet_trigger"] = 0.0
            pos["today_breakeven_price"] = 0.0
            pos["today_target_price"] = 0.0
            pos["today_trail_mult"] = 0.0
        else:
            pos["stop_distance_pct"] = round(((cur_p - float(pos["trail_stop"])) / cur_p * 100.0) if cur_p > 0 else 0.0, 2)
            pos["today_stop_price"] = round(float(pos["trail_stop"]), 2)
            pos["today_catastrophe_stop"] = round(float(pos.get("catastrophe_stop", entry_p - 3.0 * atr)), 2)
            pos["today_ratchet_trigger"] = 0.0 if is_mom else round(entry_p + (1.5 if is_bo else (1.0 if is_med else be_mult)) * atr, 2)
            pos["today_breakeven_price"] = 0.0 if is_mom else round(entry_p * (1.0 + buy_fee + sell_rate + (0.002 if (is_wave or is_med or is_bo) else 0.003)), 2)
            pos["today_target_price"] = 0.0 if (is_wave or is_mom or is_med or is_bo) else round(entry_p + 2.0 * atr, 2)
            pos["today_trail_mult"] = 3.0 if (is_mom or is_bo) else (2.5 if is_med else (trail_mult if is_wave else 1.9))
        unrealized_total += net_est

    plan = state.get("tomorrow_plan")
    if isinstance(plan, dict) and isinstance(plan.get("exit_watch_rules"), list):
        pos_by_sym = {str(p["symbol"]): p for p in state["positions"]}
        for rule in plan["exit_watch_rules"]:
            p = pos_by_sym.get(str(rule.get("symbol", "")))
            if p is not None:
                rule["ratchet_trigger_price"] = p["today_ratchet_trigger"]
                if isinstance(rule.get("rule_summary"), str):
                    rule["rule_summary"] = re.sub(
                        r"收盤突破 \d+\.\d+",
                        f"收盤突破 {p['today_ratchet_trigger']:.2f}",
                        rule["rule_summary"],
                    )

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
    is_mom = pos.get("sleeve") == "MOM_25"
    is_med = pos.get("sleeve") in ("MED_50", "MED_33")
    is_bo = pos.get("sleeve") == "BO_33"
    is_qqq_sweep = pos.get("sleeve") == "QQQ_SWEEP"
    if is_qqq_sweep:
        return {
            "symbol": pos["symbol"],
            "name": pos.get("name", pos["symbol"]),
            "sleeve": "QQQ_SWEEP",
            "hold_days": int(pos.get("hold_days", 1)),
            "max_hold_days": 0,
            "hard_stop_price": 0.0,
            "catastrophe_stop_price": 0.0,
            "ratchet_trigger_price": 0.0,
            "breakeven_lock_price": 0.0,
            "target_profit_price": 0.0,
            "ema10_revert_price": 0.0,
            "rule_summary": "[宏觀閒置停泊 TQQQ] QQQ≥EMA50 且 VIX/VIX3M<1.05（無恐慌倒掛）時停泊 65% 閒置現金（嚴格零融資，保留 35% 現金緩衝）；個股主訊號觸發或任一宏觀轉弱時自動開盤撤回現金。",
        }
    is_wave = (not is_mom) and (not is_med) and (not is_bo) and str(state.get("strategy_mode", "wave_compound")) in ("tri_engine", "wave_compound", "dual_engine")
    is_us = _norm_market(state.get("market", "tw")) == "us"
    ema20_preview = float(latest_row["EMA_20"]) if (latest_row is not None and pd.notna(latest_row.get("EMA_20"))) else pos.get("latest_ema20")
    cur_preview = float(pos.get("current_price", entry_p))
    wave_max_hold = compute_wave_max_hold_days(
        is_us=is_us,
        entry_price=entry_p,
        close_price=cur_preview,
        ema20=float(ema20_preview) if ema20_preview is not None else None,
    )
    max_hold = 0 if is_mom else (wave_max_hold if is_wave else (60 if is_bo else (28 if is_med else spec.max_hold_days)))

    ratchet_trigger = 0.0 if is_mom else round(entry_p + (1.5 if is_bo else (1.0 if is_med else (_wave_be_atr(state.get("market", "tw")) if is_wave else 1.0))) * atr, 2)
    breakeven_stop = 0.0 if is_mom else round(entry_p * (1.0 + buy_fee + sell_fee + (0.002 if (is_wave or is_med or is_bo) else 0.003)), 2)
    catastrophe_stop = round(float(pos.get("catastrophe_stop", entry_p - 3.0 * atr)), 2)
    target_profit = round(entry_p + (spec.target_atr or 2.0) * atr, 2)
    ema10 = round(float(latest_row["EMA_10"]), 2) if (latest_row is not None and pd.notna(latest_row.get("EMA_10"))) else None
    ema20 = round(float(latest_row["EMA_20"]), 2) if (latest_row is not None and pd.notna(latest_row.get("EMA_20"))) else pos.get("latest_ema20")
    ema10_revert_price = round(max(ema10 or 0.0, entry_p * 1.016), 2) if ema10 is not None else round(entry_p * 1.016, 2)
    wave_trail_desc = (
        "最高點回落 3.2/2.2 ATR（浮盈≥15%豁免廣度收緊・站上EMA20可續抱至120天）"
        if is_us
        else f"最高點回落 3.2/2.2 動態ATR（浮盈≥1.5ATR且收盤≥EMA20 {ema20 if ema20 is not None else '—'} 續抱）"
    )

    if is_mom:
        summary = (
            f"[長線動能25%] 收盤跌破 {float(pos['trail_stop']):.2f} 停損（高點回落 3.0 ATR · 盤中 -3ATR {catastrophe_stop:.2f} 急崩止血）｜"
            f"無持股天數上限・每10交易日隨 SPY>=EMA50 與廣度>=50% 動能調倉"
        )
    elif is_bo:
        summary = (
            f"[突破起爆50% B5・3倉] 收盤跌破 {float(pos['trail_stop']):.2f} 停損（浮盈≥2.5ATR啟動3.0動態ATR追蹤 · 浮盈≥2ATR且收盤≥EMA20 {ema20 if ema20 is not None else '—'} 續抱 · 盤中-3ATR {catastrophe_stop:.2f}）｜"
            f"收盤突破 {ratchet_trigger:.2f} 保本至 {breakeven_stop:.2f}｜大盤廣度 < 40% 同步退場｜滿 60 天換血"
        )
    elif is_med:
        med_lbl = "中線量化50%"
        summary = (
            f"[{med_lbl}] 收盤跌破 {float(pos['trail_stop']):.2f} 停損（高點回落 2.5 動態ATR · 盤中 -3ATR {catastrophe_stop:.2f} 急崩止血）｜"
            f"收盤突破 {ratchet_trigger:.2f} 保本至 {breakeven_stop:.2f}｜大盤廣度 < 40% 同步退場｜滿 28 天換血"
        )
    elif is_wave:
        summary = (
            f"收盤跌破 {float(pos['trail_stop']):.2f} 停損（盤中 -3ATR {catastrophe_stop:.2f} 急崩止血）｜"
            f"收盤突破 {ratchet_trigger:.2f} 保本至 {breakeven_stop:.2f}｜"
            f"不設停利上限・{wave_trail_desc}｜滿 {max_hold} 天換血"
        )
    else:
        summary = (
            f"收盤跌破 {float(pos['trail_stop']):.2f} 停損（盤中 -3ATR {catastrophe_stop:.2f} 急崩止血）｜"
            f"收盤突破 {ratchet_trigger:.2f} 停損上移至 {breakeven_stop:.2f}｜"
            f"達 {target_profit:.2f} 或站上 {ema10_revert_price:.2f} 停利｜"
            f"滿 {max_hold} 天強制換血"
        )
    return {
        "symbol": pos["symbol"],
        "name": pos.get("name", pos["symbol"]),
        "sleeve": pos.get("sleeve", "WAVE_75"),
        "hold_days": int(pos.get("hold_days", 1)),
        "max_hold_days": max_hold,
        "hard_stop_price": round(float(pos["trail_stop"]), 2),
        "catastrophe_stop_price": catastrophe_stop,
        "ratchet_trigger_price": ratchet_trigger,
        "breakeven_lock_price": breakeven_stop,
        "target_profit_price": 0.0 if (is_wave or is_mom or is_med or is_bo) else target_profit,
        "ema10_revert_price": 0.0 if (is_wave or is_mom or is_med or is_bo) else ema10_revert_price,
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
            max_cap_pct = (_max_entry_mult(state.get("market")) - 1.0) * 100.0
            actions.append(f"維持停損紀律並檢查預排進場股是否有重大跳空風險（已設開盤不追高上限 +{max_cap_pct:.1f}%）。")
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
    is_wave = str(state.get("strategy_mode", "wave_compound")) in ("tri_engine", "wave_compound", "dual_engine")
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
                    if pos.get("sleeve") == "QQQ_SWEEP":
                        pos["max_price_seen"] = round(max(float(pos.get("max_price_seen", live_p)), live_p), 2)
                    elif pos.get("sleeve") == "MOM_25":
                        entry_p = float(pos["entry_price"])
                        pos["max_price_seen"] = round(max(float(pos.get("max_price_seen", entry_p)), live_p), 2)
                        trail_cand = round(float(pos["max_price_seen"]) - 3.0 * entry_atr, 2)
                        if trail_cand > float(pos["trail_stop"]):
                            old_s = float(pos["trail_stop"])
                            pos["trail_stop"] = trail_cand
                            pos.setdefault("stop_history", []).append({"time": _now_iso(), "old_stop": old_s, "new_stop": trail_cand, "reason": "長線動能移動停利（高點回落 3.0 ATR）"})
                    elif pos.get("sleeve") in ("MED_50", "MED_33"):
                        entry_p = float(pos["entry_price"])
                        cur_atr = float(pos.get("latest_atr", entry_atr))
                        pos["max_price_seen"] = round(max(float(pos.get("max_price_seen", entry_p)), live_p), 2)
                        if (live_p - entry_p) >= 1.0 * entry_atr:
                            be_floor = round(entry_p * (1.0 + buy_fee + sell_fee + 0.002), 2)
                            if be_floor > float(pos["trail_stop"]):
                                old_s = float(pos["trail_stop"])
                                pos["trail_stop"] = be_floor
                                pos.setdefault("stop_history", []).append({"time": _now_iso(), "old_stop": old_s, "new_stop": be_floor, "reason": "中線量化保本棘輪（浮盈 1.0 ATR）"})
                        trail_cand = round(float(pos["max_price_seen"]) - 2.5 * cur_atr, 2)
                        if trail_cand > float(pos["trail_stop"]):
                            old_s = float(pos["trail_stop"])
                            pos["trail_stop"] = trail_cand
                            pos.setdefault("stop_history", []).append({"time": _now_iso(), "old_stop": old_s, "new_stop": trail_cand, "reason": "中線量化移動停利（高點回落 2.5 動態ATR）"})
                    elif pos.get("sleeve") == "BO_33":
                        entry_p = float(pos["entry_price"])
                        cur_atr = float(pos.get("latest_atr", entry_atr))
                        pos["max_price_seen"] = round(max(float(pos.get("max_price_seen", entry_p)), live_p), 2)
                        if (live_p - entry_p) >= 1.5 * entry_atr:
                            be_floor = round(entry_p * (1.0 + buy_fee + sell_fee + 0.002), 2)
                            if be_floor > float(pos["trail_stop"]):
                                old_s = float(pos["trail_stop"])
                                pos["trail_stop"] = be_floor
                                pos.setdefault("stop_history", []).append({"time": _now_iso(), "old_stop": old_s, "new_stop": be_floor, "reason": "突破起爆保本棘輪（浮盈 1.5 ATR）"})
                        if (float(pos["max_price_seen"]) - entry_p) >= 2.5 * entry_atr:
                            trail_cand = round(float(pos["max_price_seen"]) - 3.0 * cur_atr, 2)
                            if trail_cand > float(pos["trail_stop"]):
                                old_s = float(pos["trail_stop"])
                                pos["trail_stop"] = trail_cand
                                pos.setdefault("stop_history", []).append({"time": _now_iso(), "old_stop": old_s, "new_stop": trail_cand, "reason": "突破起爆移動停利（高點回落 3.0 動態ATR）"})
                    elif is_wave:
                        entry_p = float(pos["entry_price"])
                        pos["max_price_seen"] = round(max(float(pos.get("max_price_seen", entry_p)), live_p), 2)
                        be_mult, t_mult, trail_atr_u = compute_wave_trail_params(
                            is_us=(mkt == "us"),
                            entry_price=entry_p,
                            entry_atr=entry_atr,
                            cur_atr=float(pos.get("latest_atr", entry_atr)),
                            max_price=float(pos["max_price_seen"]),
                            breadth=breadth_pct / 100.0,
                        )
                        if (live_p - entry_p) >= be_mult * entry_atr:
                            be_floor = round(entry_p * (1.0 + buy_fee + sell_fee + 0.002), 2)
                            if be_floor > float(pos["trail_stop"]):
                                old_s = float(pos["trail_stop"])
                                pos["trail_stop"] = be_floor
                                pos.setdefault("stop_history", []).append({"time": _now_iso(), "old_stop": old_s, "new_stop": be_floor, "reason": f"波段保本棘輪（浮盈 {be_mult:g} ATR）"})
                        if (float(pos["max_price_seen"]) - entry_p) >= 2.0 * entry_atr:
                            trail_cand = round(float(pos["max_price_seen"]) - t_mult * trail_atr_u, 2)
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
    strategy_mode: Optional[str] = None,
    auto_run_day1: bool = True,
    market: str = "tw",
) -> dict:
    """Reset/create a 10-day live paper-trading challenge account with user capital."""
    mkt = _norm_market(market)
    default_mode = "wave_compound" if mkt == "us" else "tri_engine"
    valid_modes = ("dual_engine", "wave_compound", "defensive_short") if mkt == "us" else ("tri_engine", "dual_engine", "wave_compound", "defensive_short")
    mode = default_mode if strategy_mode not in valid_modes else str(strategy_mode)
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
            "max_positions": 6 if mode in ("tri_engine", "dual_engine") else (3 if mode == "wave_compound" else 5),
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


def _prepare_market_features(state: dict) -> dict:
    """Load market context, breadth, sector ranks, and causal features shared by daily cycle and AI reviews."""
    mkt = _norm_market(state.get("market"))
    is_us = mkt == "us"
    ohlcv_map, name_map, _, live_map = _load_market_context(state)
    market_breadth = compute_universe_breadth(ohlcv_map)
    latest_breadth = float(market_breadth.iloc[-1]) if not market_breadth.empty else 1.0
    breadth_prev = float(market_breadth.iloc[-2]) if len(market_breadth) >= 2 else latest_breadth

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
    atr_pct_min = 0.018 if is_us else 0.022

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
    return {
        "ohlcv_map": ohlcv_map,
        "name_map": name_map,
        "live_map": live_map,
        "market_breadth": market_breadth,
        "latest_breadth": latest_breadth,
        "breadth_prev": breadth_prev,
        "sector_map": sector_map,
        "feature_map": feature_map,
        "trust_filter_active": trust_filter_active,
        "bear_defense_active": bear_defense_active,
    }


def run_daily_cycle(market: str = "tw") -> dict:
    """Execute pre-armed rules on today's market, then run post-close analysis to pre-arm tomorrow's plan."""
    mkt = _norm_market(market)
    is_us = mkt == "us"
    state = load_paper_state(mkt)
    if not state.get("initialized"):
        raise RuntimeError("尚未設定模擬資金，請先輸入金額並啟動 10 日實戰。")

    today_str = _today_str()
    ctx = _prepare_market_features(state)
    ohlcv_map = ctx["ohlcv_map"]
    name_map = ctx["name_map"]
    live_map = ctx["live_map"]
    latest_breadth = ctx["latest_breadth"]
    breadth_prev = ctx["breadth_prev"]
    sector_map = ctx["sector_map"]
    feature_map = ctx["feature_map"]
    trust_filter_active = ctx["trust_filter_active"]
    bear_defense_active = ctx["bear_defense_active"]
    state["latest_breadth_pct"] = round(latest_breadth * 100.0, 1)

    fee_discount = float(state["fee_discount"])
    tax_rate = float(state["tax_rate"])
    slip = float(state["slippage_bps"]) / 10_000.0
    buy_fee = 0.001425 * fee_discount
    sell_fee = buy_fee + tax_rate
    spec = HORIZON_SPECS["short"]

    # 1. Execute exits on open positions using pre-armed triggers + dynamic ratchet (+ exp-024 cross-domain gates)
    prev_plan = state.get("tomorrow_plan", {})
    mom_rebal_due_today = bool(prev_plan.get("mom_rebalance_due", False))
    mom_targets_today = set(prev_plan.get("mom_targets", []) or [])
    is_tri_mode = str(state.get("strategy_mode", "wave_compound")) == "tri_engine"
    is_dual_mode = str(state.get("strategy_mode", "wave_compound")) == "dual_engine"
    is_wave = str(state.get("strategy_mode", "wave_compound")) in ("tri_engine", "wave_compound", "dual_engine")
    sox_sig = get_latest_tw_sox_signal() if ((not is_us) and is_tri_mode) else None
    bo_breadth_min = 0.45 if (sox_sig and sox_sig.get("early_b5_active")) else 0.55
    us_sweep_sig = (
        get_latest_us_macro_sweep_status(latest_breadth)
        if (is_us and str(state.get("strategy_mode", "wave_compound")) == "wave_compound")
        else None
    )
    preset_buys_preview = prev_plan.get("buy_watchlist", []) if prev_plan.get("allow_new_entries") else []
    stock_pos_count_pre = sum(1 for p in state["positions"] if p.get("sleeve") != "QQQ_SWEEP")
    need_cash_for_us_stock = bool(preset_buys_preview) and (stock_pos_count_pre < int(state["max_positions"])) and latest_breadth >= 0.40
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

        is_qqq_sweep_pos = pos.get("sleeve") == "QQQ_SWEEP"
        is_mom_pos = pos.get("sleeve") == "MOM_25"
        is_med_pos = pos.get("sleeve") in ("MED_50", "MED_33")
        is_bo_pos = pos.get("sleeve") == "BO_33"
        eval_price = float(last_row["Close"]) if last_row is not None else cur_price
        cat_stop = float(pos.get("catastrophe_stop", float(pos["entry_price"]) - 3.0 * float(pos["entry_atr"])))

        exit_reason = None
        if is_qqq_sweep_pos:
            if us_sweep_sig is not None and not us_sweep_sig.get("sweep_active"):
                exit_reason = "QQQ_SWEEP_MACRO_OFF"
            elif need_cash_for_us_stock:
                exit_reason = "QQQ_SWEEP_TO_STOCK"
        elif cur_price <= cat_stop:
            exit_reason = "CATASTROPHE_STOP_3ATR"
        elif is_mom_pos:
            entry_atr = float(pos["entry_atr"])
            pos["max_price_seen"] = round(max(float(pos.get("max_price_seen", pos["entry_price"])), eval_price), 2)
            pos["latest_atr"] = round(atr_val, 2)
            trail_cand = round(float(pos["max_price_seen"]) - 3.0 * entry_atr, 2)
            if trail_cand > float(pos["trail_stop"]):
                old_s = float(pos["trail_stop"])
                pos["trail_stop"] = trail_cand
                pos.setdefault("stop_history", []).append({"time": _now_iso(), "old_stop": old_s, "new_stop": trail_cand, "reason": "長線動能移動停利（高點回落 3.0 ATR）"})
            if is_dual_mode and mom_rebal_due_today and (sym not in mom_targets_today):
                exit_reason = "MOM_BIWEEKLY_ROTATE"
            elif eval_price < float(pos["trail_stop"]):
                exit_reason = "MOM_3ATR_TRAIL"
        elif is_med_pos:
            entry_p = float(pos["entry_price"])
            entry_atr = float(pos["entry_atr"])
            pos["max_price_seen"] = round(max(float(pos.get("max_price_seen", entry_p)), eval_price), 2)
            pos["latest_atr"] = round(atr_val, 2)
            if (eval_price - entry_p) >= 1.0 * entry_atr:
                be_floor = round(entry_p * (1.0 + buy_fee + sell_fee + 0.002), 2)
                if be_floor > float(pos["trail_stop"]):
                    old_s = float(pos["trail_stop"])
                    pos["trail_stop"] = be_floor
                    pos.setdefault("stop_history", []).append({"time": _now_iso(), "old_stop": old_s, "new_stop": be_floor, "reason": "中線量化保本棘輪（浮盈 1.0 ATR）"})
            trail_cand = round(float(pos["max_price_seen"]) - 2.5 * atr_val, 2)
            if trail_cand > float(pos["trail_stop"]):
                old_s = float(pos["trail_stop"])
                pos["trail_stop"] = trail_cand
                pos.setdefault("stop_history", []).append({"time": _now_iso(), "old_stop": old_s, "new_stop": trail_cand, "reason": "中線量化移動停利（高點回落 2.5 動態ATR）"})
            if latest_breadth < 0.40:
                exit_reason = "MED_BREADTH_40"
            elif eval_price < float(pos["trail_stop"]):
                exit_reason = "MED_25ATR_TRAIL"
            elif pos["hold_days"] >= 28:
                exit_reason = "MED_TIME_EXIT"
        elif is_bo_pos:
            entry_p = float(pos["entry_price"])
            entry_atr = float(pos["entry_atr"])
            pos["max_price_seen"] = round(max(float(pos.get("max_price_seen", entry_p)), eval_price), 2)
            pos["latest_atr"] = round(atr_val, 2)
            ema20_val = float(last_row["EMA_20"]) if (last_row is not None and pd.notna(last_row.get("EMA_20"))) else None
            if ema20_val is not None:
                pos["latest_ema20"] = round(ema20_val, 2)
            gain_atr = (float(pos["max_price_seen"]) - entry_p) / max(entry_atr, 1e-6)
            if (eval_price - entry_p) >= 1.5 * entry_atr:
                be_floor = round(entry_p * (1.0 + buy_fee + sell_fee + 0.002), 2)
                if be_floor > float(pos["trail_stop"]):
                    old_s = float(pos["trail_stop"])
                    pos["trail_stop"] = be_floor
                    pos.setdefault("stop_history", []).append({"time": _now_iso(), "old_stop": old_s, "new_stop": be_floor, "reason": "突破起爆保本棘輪（浮盈 1.5 ATR）"})
            if gain_atr >= 2.5:
                trail_cand = round(float(pos["max_price_seen"]) - 3.0 * atr_val, 2)
                if trail_cand > float(pos["trail_stop"]):
                    old_s = float(pos["trail_stop"])
                    pos["trail_stop"] = trail_cand
                    pos.setdefault("stop_history", []).append({"time": _now_iso(), "old_stop": old_s, "new_stop": trail_cand, "reason": "突破起爆移動停利（高點回落 3.0 動態ATR）"})
            bo_ema20_veto = (ema20_val is not None) and (gain_atr >= 2.0) and (eval_price >= ema20_val)
            if latest_breadth < 0.40:
                exit_reason = "BO_BREADTH_40"
            elif eval_price < float(pos["trail_stop"]) and not bo_ema20_veto:
                exit_reason = "BO_3ATR_TRAIL"
            elif pos["hold_days"] >= 60:
                exit_reason = "TIME_EXIT"
        elif is_wave:
            pos["max_price_seen"] = round(max(float(pos.get("max_price_seen", pos["entry_price"])), eval_price), 2)
            pos["latest_atr"] = round(atr_val, 2)
            ema20_val = float(last_row["EMA_20"]) if (last_row is not None and pd.notna(last_row.get("EMA_20"))) else None
            if ema20_val is not None:
                pos["latest_ema20"] = round(ema20_val, 2)
            entry_p = float(pos["entry_price"])
            entry_atr = float(pos["entry_atr"])
            be_mult, t_mult, trail_atr_u = compute_wave_trail_params(
                is_us=is_us,
                entry_price=entry_p,
                entry_atr=entry_atr,
                cur_atr=atr_val,
                max_price=float(pos["max_price_seen"]),
                breadth=latest_breadth,
            )
            if (eval_price - entry_p) >= be_mult * entry_atr:
                be_floor = round(entry_p * (1.0 + buy_fee + sell_fee + 0.002), 2)
                if be_floor > float(pos["trail_stop"]):
                    old_s = float(pos["trail_stop"])
                    pos["trail_stop"] = be_floor
                    pos.setdefault("stop_history", []).append({"time": _now_iso(), "old_stop": old_s, "new_stop": be_floor, "reason": f"波段保本棘輪（浮盈 {be_mult:g} ATR）"})
            if (float(pos["max_price_seen"]) - entry_p) >= 2.0 * entry_atr:
                trail_cand = round(float(pos["max_price_seen"]) - t_mult * trail_atr_u, 2)
                if trail_cand > float(pos["trail_stop"]):
                    old_s = float(pos["trail_stop"])
                    pos["trail_stop"] = trail_cand
                    pos.setdefault("stop_history", []).append({"time": _now_iso(), "old_stop": old_s, "new_stop": trail_cand, "reason": f"波段移動停利追蹤（最高價回落 {t_mult} ATR）"})
            ema20_veto = should_veto_wave_stop_by_ema20(
                is_us=is_us,
                entry_price=entry_p,
                entry_atr=entry_atr,
                max_price=float(pos["max_price_seen"]),
                close_price=eval_price,
                ema20=ema20_val,
            )
            if eval_price < float(pos["trail_stop"]) and not ema20_veto:
                exit_reason = "CHANDELIER_WAVE"
            elif pos["hold_days"] >= compute_wave_max_hold_days(
                is_us=is_us, entry_price=entry_p, close_price=eval_price, ema20=ema20_val
            ):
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
                    "sleeve": pos.get("sleeve", "WAVE_75"),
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
    is_wave_mode = str(state.get("strategy_mode", "wave_compound")) in ("tri_engine", "wave_compound", "dual_engine")
    held_syms = {p["symbol"] for p in state["positions"]}
    stock_positions_now = [p for p in state["positions"] if p.get("sleeve") != "QQQ_SWEEP"]
    wave_count = sum(1 for p in stock_positions_now if p.get("sleeve", "WAVE_75") not in ("MOM_25", "MED_50", "MED_33", "BO_33"))
    mom_count = sum(1 for p in stock_positions_now if p.get("sleeve") == "MOM_25")
    med_count = sum(1 for p in stock_positions_now if p.get("sleeve") in ("MED_50", "MED_33"))
    bo_count = sum(1 for p in stock_positions_now if p.get("sleeve") == "BO_33")
    wave_cap = 0 if (is_tri_mode and not is_us) else (3 if is_wave_mode else int(state["max_positions"]))
    max_pos = int(state["max_positions"])
    max_per_sector = int(state.get("max_per_sector", 2))
    held_sector_counts: dict[str, int] = {}
    for p in stock_positions_now:
        scode = p.get("sector_code") or sector_map.get(p["symbol"], {}).get("code", f"SINGLE_{p['symbol']}")
        held_sector_counts[scode] = held_sector_counts.get(scode, 0) + 1

    preset_buys = prev_plan.get("buy_watchlist", []) if prev_plan.get("allow_new_entries") else []

    if preset_buys and len(stock_positions_now) < max_pos and latest_breadth >= 0.40:
        _recompute_summary(state)
        total_eq = float(state["summary"]["equity"])
        stock_count_live = len(stock_positions_now)
        for item in preset_buys:
            if stock_count_live >= max_pos:
                break
            sym = item["symbol"]
            sleeve = str(item.get("sleeve", "WAVE_75"))
            if sym in held_syms or sym not in feature_map:
                continue
            if sleeve == "MOM_25":
                if (not is_dual_mode) or (not is_us) or mom_count >= 3 or latest_breadth < 0.50:
                    continue
            elif sleeve in ("MED_50", "MED_33"):
                if (not (is_dual_mode or is_tri_mode)) or is_us or med_count >= 3 or latest_breadth < 0.40:
                    continue
            elif sleeve == "BO_33":
                if (not is_tri_mode) or is_us or bo_count >= 3 or latest_breadth < bo_breadth_min:
                    continue
            else:
                if wave_count >= wave_cap:
                    continue
            sec_code = item.get("sector_code") or sector_map.get(sym, {}).get("code", f"SINGLE_{sym}")
            if sleeve not in ("MOM_25", "MED_50", "MED_33", "BO_33") and held_sector_counts.get(sec_code, 0) >= max_per_sector:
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
            if sleeve == "MOM_25":
                slot_weight = 0.25 * 0.33
                init_stop = round(fill_p - 3.0 * atr_val, 2)
                reason_lbl = f"雙引擎[長線動能25%] 預排進場（權重 {slot_weight*100:.1f}% · 3.0 ATR停損）"
            elif sleeve in ("MED_50", "MED_33"):
                slot_weight = 0.50 * 0.33
                init_stop = round(fill_p - 2.5 * atr_val, 2)
                lbl = "雙主引擎[中線量化50%]" if is_tri_mode else "雙引擎[中線量化50%]"
                reason_lbl = f"{lbl} 預排進場（權重 {slot_weight*100:.1f}% · 2.5 ATR停損 · 廣度<40%退場）"
            elif sleeve == "BO_33":
                slot_weight = 0.50 * 0.33
                init_stop = round(fill_p - 2.2 * atr_val, 2)
                reason_lbl = f"雙主引擎[突破起爆50% B5・3倉] 預排進場（權重 {slot_weight*100:.1f}% · 2.2 ATR初始停損 · EMA20護城河）"
            else:
                wave_w = 0.15 if (is_tri_mode and not is_us) else (0.75 if (is_dual_mode and is_us) else (0.50 if is_dual_mode else 1.0))
                slot_weight = (wave_w * 0.33) if is_wave_mode else min(0.25, max(0.10, 0.008 / max(atr_pct, 0.01)))
                init_stop = round(fill_p - (2.2 if is_wave_mode else spec.stop_atr) * atr_val, 2)
                reason_lbl = f"依前日盤後預排進場（權重 {slot_weight*100:.1f}% · 緊急止血 {round(fill_p - 3.0 * atr_val, 2)}）"
            budget = min(total_eq * slot_weight, float(state["cash"]))
            raw_shares = budget / (fill_p * (1.0 + buy_fee))
            buy_shares = int(raw_shares) if (is_us or state.get("odd_lot", True)) else int(raw_shares // 1000) * 1000
            if buy_shares <= 0:
                continue
            cost = buy_shares * fill_p * (1.0 + buy_fee)
            if cost > float(state["cash"]):
                continue
            state["cash"] = float(state["cash"]) - cost
            cat_stop = round(fill_p - 3.0 * atr_val, 2)
            state["positions"].append(
                {
                    "symbol": sym,
                    "name": (q.name if q else None) or item.get("name", sym),
                    "sleeve": sleeve,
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
                            "reason": reason_lbl,
                        }
                    ],
                }
            )
            held_syms.add(sym)
            stock_count_live += 1
            if sleeve == "MOM_25":
                mom_count += 1
            elif sleeve in ("MED_50", "MED_33"):
                med_count += 1
            elif sleeve == "BO_33":
                bo_count += 1
            else:
                wave_count += 1
                held_sector_counts[sec_code] = held_sector_counts.get(sec_code, 0) + 1

    # 2b. US-X2 Clean-Trend Macro-Gated TQQQ 65% Idle-Cash Sweeper (strictly <= 100% cash, ZERO margin!)
    if (
        is_us
        and str(state.get("strategy_mode", "wave_compound")) == "wave_compound"
        and us_sweep_sig
        and us_sweep_sig.get("sweep_active")
        and not any(p.get("sleeve") == "QQQ_SWEEP" for p in state["positions"])
    ):
        _recompute_summary(state)
        tot_eq_now = float(state["summary"]["equity"])
        if float(state["cash"]) > tot_eq_now * 0.12:
            etf_sym = str(us_sweep_sig.get("etf_symbol") or "TQQQ")
            etf_name = "ProShares TQQQ (宏觀閒置停泊)" if etf_sym == "TQQQ" else "Invesco QQQ (宏觀閒置停泊)"
            sweep_frac = float(us_sweep_sig.get("sweep_frac_pct", 65.0)) / 100.0
            qqq_px = float(us_sweep_sig.get("tqqq_close") or us_sweep_sig.get("qqq_close") or 0.0)
            qqq_ts = today_str
            try:
                q_live = live_map.get(etf_sym)
                if q_live is None:
                    q_list = fetch_us_realtime_quotes([etf_sym])
                    q_live = q_list[0] if q_list else None
                if q_live and not np.isnan(q_live.price) and q_live.price > 0:
                    qqq_px = float(q_live.price)
                    qqq_ts = q_live.timestamp or today_str
            except Exception:
                pass
            if qqq_px > 0:
                fill_q = qqq_px * (1.0 + slip)
                q_shares = int((float(state["cash"]) * sweep_frac) // (fill_q * (1.0 + buy_fee)))
                if q_shares > 0:
                    q_cost = q_shares * fill_q * (1.0 + buy_fee)
                    if q_cost <= float(state["cash"]):
                        state["cash"] = float(state["cash"]) - q_cost
                        state["positions"].append(
                            {
                                "symbol": etf_sym,
                                "name": etf_name,
                                "sleeve": "QQQ_SWEEP",
                                "sector_code": "ETF",
                                "sector_name": "宏觀ETF停泊",
                                "shares": q_shares,
                                "entry_date": today_str,
                                "last_counted_date": today_str,
                                "entry_price": round(fill_q, 2),
                                "current_price": round(qqq_px, 2),
                                "entry_cost": round(q_cost, 2),
                                "entry_atr": round(qqq_px * 0.03, 2),
                                "trail_stop": 0.0,
                                "catastrophe_stop": 0.0,
                                "max_price_seen": round(qqq_px, 2),
                                "hold_days": 1,
                                "quote_time": qqq_ts,
                                "stop_history": [
                                    {
                                        "time": _now_iso(),
                                        "old_stop": 0.0,
                                        "new_stop": 0.0,
                                        "reason": f"US-X2 趨勢宏觀綠燈（QQQ≥EMA50 · VIX/VIX3M {us_sweep_sig.get('vix_ratio')} < 1.05）閒置現金 {int(sweep_frac*100)}% 停泊 {etf_sym}（零融資）",
                                    }
                                ],
                            }
                        )
                        held_syms.add(etf_sym)

    # 3. Post-close analysis: screen structural setups on TODAY's close (zero Galton WR bias, sector cap <= 2)
    _recompute_summary(state)
    total_eq = float(state["summary"]["equity"])
    close_dates = [df.index[-1] for df in feature_map.values() if not df.empty]
    analysis_close_date = max(close_dates).strftime("%Y-%m-%d") if close_dates else today_str

    buy_watchlist = []
    wave_watch_limit = (3 if is_wave_mode else max_pos) + 3
    if latest_breadth >= 0.40 and not (is_tri_mode and not is_us):
        ranked = []
        for sym, feats in feature_map.items():
            if sym in held_syms or feats.empty:
                continue
            row = feats.iloc[-1]
            if not (
                bool(row.get("Sig_short", False))
                and passes_wave_entry_gate(row, is_us=is_us, is_wave=is_wave_mode)
                and pd.notna(row.get("ATR"))
                and float(row["ATR"]) > 0
            ):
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
            atr_val = float(row["ATR"])
            poc_val = compute_causal_vpvr_poc(ohlcv_map[sym], len(ohlcv_map[sym]) - 1) if (is_us and is_wave_mode) else None
            poc_dist = ((float(row["Close"]) - poc_val) / atr_val) if (poc_val is not None and atr_val > 0) else None
            composite = score_wave_candidate(
                row,
                is_us=is_us,
                is_wave=is_wave_mode,
                vpvr_bonus=True,
                poc_dist_atr=poc_dist,
            )
            ranked.append((composite, sym, row, wr, lb, n_tr, float(bt.metrics.get("profit_factor", 0.0)), poc_val, poc_dist))

        ranked.sort(key=lambda x: x[0], reverse=True)
        earnings_info = (
            fetch_us_earnings_blackout([x[1] for x in ranked[: wave_watch_limit + 5]], within_days=4, ref_date=today_str)
            if is_us and ranked
            else {}
        )
        plan_sec_counts = dict(held_sector_counts)
        open_mult = _max_entry_mult(mkt)
        for composite, sym, row, wr, lb, n_tr, pf, poc_val, poc_dist in ranked:
            if len(buy_watchlist) >= wave_watch_limit:
                break
            if is_us and earnings_info.get(sym, {}).get("blackout"):
                continue
            close_p = float(row["Close"])
            atr_val = float(row["ATR"])
            sec_info = sector_map.get(sym, {})
            sec_code = sec_info.get("code", f"SINGLE_{sym}") if isinstance(sec_info, dict) else f"SINGLE_{sym}"
            sec_name = sec_info.get("name", "領漲個股") if isinstance(sec_info, dict) else "領漲個股"
            if plan_sec_counts.get(sec_code, 0) >= max_per_sector and len(buy_watchlist) < wave_cap:
                continue
            sec_rk_pct = round(float(row.get("Sector_Rank", 0.5)) * 100.0, 1)
            ret60_rk_pct = round(float(row.get("Ret60_Rank", 0.5)) * 100.0, 1)
            vol_surge_val = round(float(row.get("Vol_Surge", 1.0)), 2)
            trust_20d_pct = round(float(row.get("Trust_20D_Ratio", 0.0)) * 100.0, 2)
            atr_pct_raw = float(row.get("ATR_Pct", 0.0))
            atr_pct_val = round(atr_pct_raw * 100.0, 2)
            wave_w = 0.15 if (is_tri_mode and not is_us) else (0.75 if (is_dual_mode and is_us) else (0.50 if is_dual_mode else 1.0))
            slot_weight = (wave_w * 0.33) if is_wave_mode else min(0.25, max(0.10, 0.008 / max(atr_pct_raw, 0.01)))
            slot_budget = total_eq * slot_weight
            est_shares = int(slot_budget // (close_p * (1.0 + buy_fee))) if (is_us or state.get("odd_lot", True)) else int((slot_budget // (close_p * (1.0 + buy_fee))) // 1000) * 1000
            defense_tag = " · 空頭領頭羊防禦已啟動" if bear_defense_active else ""
            trust_tag = f" / 投信20日 {trust_20d_pct:+.2f}%" if trust_filter_active else ""
            earn_dt = earnings_info.get(sym, {}).get("next_earnings") if is_us else None
            earn_tag = f" · 下次財報 {earn_dt}" if earn_dt else ""
            unit_lbl = "USD" if is_us else "元"
            limit_lbl = "" if is_us else "且未漲停鎖死"
            init_stop_mult = 2.2 if is_wave_mode else spec.stop_atr
            vpvr_tag = " · VPVR支撐" if (is_us and is_wave_mode and poc_dist is not None and 0.0 <= poc_dist <= 1.8) else ""
            sleeve_tag = ("短波段15% · " if (is_tri_mode and not is_us) else ("短波段75% · " if is_us else "短波段50% · ")) if (is_dual_mode or is_tri_mode) else ""
            buy_watchlist.append(
                {
                    "symbol": sym,
                    "name": (live_map[sym].name if sym in live_map else None) or name_map.get(sym, sym),
                    "sleeve": "WAVE_34" if (is_tri_mode and not is_us) else ("WAVE_75" if (is_us or not is_dual_mode) else "WAVE_50"),
                    "sector_code": sec_code,
                    "sector_name": sec_name,
                    "sector_rank_pct": sec_rk_pct,
                    "ret60_rank_pct": ret60_rk_pct,
                    "vol_surge": vol_surge_val,
                    "trust_20d_ratio_pct": trust_20d_pct,
                    "atr_pct": atr_pct_val,
                    "planned_weight_pct": round(slot_weight * 100.0, 1),
                    "signal_close": round(close_p, 2),
                    "max_entry_price": round(close_p * open_mult, 2),
                    "atr": round(atr_val, 2),
                    "vpvr_poc": round(poc_val, 2) if poc_val is not None else None,
                    "planned_shares": est_shares,
                    "preset_stop_price": round(close_p - init_stop_mult * atr_val, 2),
                    "preset_ratchet_price": round(close_p + (_wave_be_atr(state.get("market", "tw")) if is_wave_mode else 1.0) * atr_val, 2),
                    "preset_target_price": 0.0 if is_wave_mode else round(close_p + (spec.target_atr or 2.0) * atr_val, 2),
                    "hist_win_rate_pct": round(wr, 1),
                    "wilson_lb_pct": round(lb, 1),
                    "hist_trades": n_tr,
                    "hist_pf": round(pf, 2),
                    "score": round(composite, 1),
                    "next_earnings": earn_dt,
                    "entry_rule": f"[{sleeve_tag}{sec_name} PR{sec_rk_pct:.0f}{trust_tag}{earn_tag}{vpvr_tag} / 權重{slot_weight*100:.1f}% / ATR {atr_pct_val:.2f}%{defense_tag}] 明日開盤 <= {close_p * open_mult:.2f} {unit_lbl}{limit_lbl}則買進 {est_shares:,} 股；收盤停損 {close_p - init_stop_mult * atr_val:.2f}",
                }
            )
            plan_sec_counts[sec_code] = plan_sec_counts.get(sec_code, 0) + 1

    mom_rebalance_due = False
    mom_spy_ok = True
    mom_targets: list[str] = []
    if (is_dual_mode or is_tri_mode) and (not is_us) and latest_breadth >= 0.40:
        # TW Dual / Tri Engine second sleeve: MedQuant_Bias45 (50% in Dual, 33% in Tri)
        med_ranked = []
        seen_watch_syms = {w["symbol"] for w in buy_watchlist}
        for sym, feats in feature_map.items():
            if sym in held_syms or sym in seen_watch_syms or feats.empty:
                continue
            row = feats.iloc[-1]
            if not passes_tw_medquant_entry(row):
                continue
            med_ranked.append((score_tw_medquant_candidate(row), sym, row))
        med_ranked.sort(key=lambda x: x[0], reverse=True)
        open_mult = _max_entry_mult(mkt)
        med_sleeve_w = 0.50
        med_sleeve_code = "MED_33" if is_tri_mode else "MED_50"
        med_sleeve_lbl = "中線量化50%"
        for m_score, sym, row in med_ranked[:6]:
            close_p = float(row["Close"])
            atr_val = float(row["ATR"])
            slot_weight = med_sleeve_w * 0.33
            slot_budget = total_eq * slot_weight
            est_shares = int(slot_budget // (close_p * (1.0 + buy_fee))) if state.get("odd_lot", True) else int((slot_budget // (close_p * (1.0 + buy_fee))) // 1000) * 1000
            sec_info = sector_map.get(sym, {})
            sec_name = sec_info.get("name", "強勢中線") if isinstance(sec_info, dict) else "強勢中線"
            sec_code = sec_info.get("code", f"SINGLE_{sym}") if isinstance(sec_info, dict) else f"SINGLE_{sym}"
            adx_v = round(float(row.get("ADX_14", 20.0)), 1)
            cmf_v = round(float(row.get("CMF_20", 0.0)), 3)
            d52_v = round(float(row.get("Dist_52W_High", 0.0)) * 100.0, 1)
            buy_watchlist.append(
                {
                    "symbol": sym,
                    "name": (live_map[sym].name if sym in live_map else None) or name_map.get(sym, sym),
                    "sleeve": med_sleeve_code,
                    "sector_code": sec_code,
                    "sector_name": sec_name,
                    "sector_rank_pct": round(float(row.get("Sector_Rank", 0.5)) * 100.0, 1),
                    "ret60_rank_pct": round(float(row.get("Ret60_Rank", 0.5)) * 100.0, 1),
                    "vol_surge": round(float(row.get("Vol_Surge", 1.0)), 2),
                    "trust_20d_ratio_pct": round(float(row.get("Trust_20D_Ratio", 0.0)) * 100.0, 2),
                    "atr_pct": round((atr_val / max(close_p, 1.0)) * 100.0, 2),
                    "planned_weight_pct": round(slot_weight * 100.0, 1),
                    "signal_close": round(close_p, 2),
                    "max_entry_price": round(close_p * open_mult, 2),
                    "atr": round(atr_val, 2),
                    "vpvr_poc": None,
                    "planned_shares": est_shares,
                    "preset_stop_price": round(close_p - 2.5 * atr_val, 2),
                    "preset_ratchet_price": round(close_p + 1.0 * atr_val, 2),
                    "preset_target_price": 0.0,
                    "hist_win_rate_pct": 0.0,
                    "wilson_lb_pct": 0.0,
                    "hist_trades": 0,
                    "hist_pf": 0.0,
                    "score": round(m_score, 1),
                    "next_earnings": None,
                    "entry_rule": f"[{med_sleeve_lbl} · ADX {adx_v} / CMF {cmf_v:+.2f} / 距52W高 {d52_v:+.1f}% / 權重{slot_weight*100:.1f}%] 明日開盤 <= {close_p * open_mult:.2f} 元且未漲停鎖死則買進 {est_shares:,} 股；2.5 ATR追蹤停損 {close_p - 2.5 * atr_val:.2f}（廣度<40%同步退場）",
                }
            )
            seen_watch_syms.add(sym)

        # TW Dual-Core second sleeve (exp-025 TW-2E3): 50% B5_Brd55 Parabolic Breakout 3-slot (or 45% early trigger via US ^SOX)
        if is_tri_mode and latest_breadth >= bo_breadth_min:
            bo_ranked = []
            for sym, feats in feature_map.items():
                if sym in held_syms or sym in seen_watch_syms or feats.empty:
                    continue
                row = feats.iloc[-1]
                if not passes_tw_breakout_b5_entry(row):
                    continue
                bo_ranked.append((score_tw_breakout_b5_candidate(row), sym, row))
            bo_ranked.sort(key=lambda x: x[0], reverse=True)
            sox_tag = " · 費半^SOX傳導提前啟動" if (bo_breadth_min < 0.55) else ""
            for b_score, sym, row in bo_ranked[:6]:
                close_p = float(row["Close"])
                atr_val = float(row["ATR"])
                slot_weight = 0.50 * 0.33
                slot_budget = total_eq * slot_weight
                est_shares = int(slot_budget // (close_p * (1.0 + buy_fee))) if state.get("odd_lot", True) else int((slot_budget // (close_p * (1.0 + buy_fee))) // 1000) * 1000
                sec_info = sector_map.get(sym, {})
                sec_name = sec_info.get("name", "突破強勢股") if isinstance(sec_info, dict) else "突破強勢股"
                sec_code = sec_info.get("code", f"SINGLE_{sym}") if isinstance(sec_info, dict) else f"SINGLE_{sym}"
                vol_r = round(float(row.get("Vol_Ratio_20", 1.0)), 2)
                tr5_p = round(float(row.get("Trust_5D_Ratio", 0.0)) * 100.0, 2)
                d52_v = round(float(row.get("Dist_52W_High", 0.0)) * 100.0, 1)
                buy_watchlist.append(
                    {
                        "symbol": sym,
                        "name": (live_map[sym].name if sym in live_map else None) or name_map.get(sym, sym),
                        "sleeve": "BO_33",
                        "sector_code": sec_code,
                        "sector_name": sec_name,
                        "sector_rank_pct": round(float(row.get("Sector_Rank", 0.5)) * 100.0, 1),
                        "ret60_rank_pct": round(float(row.get("Ret60_Rank", 0.5)) * 100.0, 1),
                        "vol_surge": vol_r,
                        "trust_20d_ratio_pct": round(float(row.get("Trust_20D_Ratio", 0.0)) * 100.0, 2),
                        "atr_pct": round((atr_val / max(close_p, 1.0)) * 100.0, 2),
                        "planned_weight_pct": round(slot_weight * 100.0, 1),
                        "signal_close": round(close_p, 2),
                        "max_entry_price": round(close_p * 1.07, 2),
                        "atr": round(atr_val, 2),
                        "vpvr_poc": None,
                        "planned_shares": est_shares,
                        "preset_stop_price": round(close_p - 2.2 * atr_val, 2),
                        "preset_ratchet_price": round(close_p + 1.5 * atr_val, 2),
                        "preset_target_price": 0.0,
                        "hist_win_rate_pct": 0.0,
                        "wilson_lb_pct": 0.0,
                        "hist_trades": 0,
                        "hist_pf": 0.0,
                        "score": round(b_score, 1),
                        "next_earnings": None,
                        "entry_rule": f"[突破起爆50% B5・3倉{sox_tag} · 量比{vol_r:.2f}x / 投信5D {tr5_p:+.2f}% / 距52W高 {d52_v:+.1f}% / 權重{slot_weight*100:.1f}%] 明日開盤 <= {close_p * 1.07:.2f} 元且未漲停鎖死則買進 {est_shares:,} 股；2.2 ATR停損 {close_p - 2.2 * atr_val:.2f}（浮盈≥2ATR站上EMA20續抱）",
                    }
                )
    elif is_dual_mode and is_us:
        try:
            spy_df = fetch_us_stock_history("SPY", years=2, cache_ttl_seconds=3600) if is_us else None
        except Exception:
            spy_df = None
        spy_gate = compute_spy_ema50_gate(spy_df, fallback_ohlcv_map=ohlcv_map)
        mom_spy_ok = bool(spy_gate.iloc[-1]) if not spy_gate.empty else True
        mom_rebalance_due = (len(state.get("daily_snapshots", [])) % 10) == 0
        if mom_rebalance_due:
            eval_ts = pd.Timestamp(analysis_close_date)
            mom_cands = rank_protected_momentum_candidates(
                ohlcv_map,
                eval_ts,
                breadth_val=latest_breadth,
                spy_ok=mom_spy_ok,
                top_k=6,
            )
            mom_earn = (
                fetch_us_earnings_blackout([c["symbol"] for c in mom_cands], within_days=4, ref_date=today_str)
                if is_us and mom_cands
                else {}
            )
            open_mult = _max_entry_mult(mkt)
            for mc in mom_cands:
                if len(mom_targets) >= 3:
                    break
                sym = mc["symbol"]
                if is_us and mom_earn.get(sym, {}).get("blackout"):
                    continue
                mom_targets.append(sym)
                if sym in held_syms:
                    continue
                close_p = float(mc["close"])
                atr_val = float(mc["atr"])
                slot_weight = 0.25 * 0.33
                slot_budget = total_eq * slot_weight
                est_shares = int(slot_budget // (close_p * (1.0 + buy_fee))) if (is_us or state.get("odd_lot", True)) else int((slot_budget // (close_p * (1.0 + buy_fee))) // 1000) * 1000
                sec_info = sector_map.get(sym, {})
                sec_name = sec_info.get("name", "動能強勢股") if isinstance(sec_info, dict) else "動能強勢股"
                sec_code = sec_info.get("code", f"SINGLE_{sym}") if isinstance(sec_info, dict) else f"SINGLE_{sym}"
                unit_lbl = "USD" if is_us else "元"
                buy_watchlist.append(
                    {
                        "symbol": sym,
                        "name": (live_map[sym].name if sym in live_map else None) or name_map.get(sym, sym),
                        "sleeve": "MOM_25",
                        "sector_code": sec_code,
                        "sector_name": sec_name,
                        "sector_rank_pct": 100.0,
                        "ret60_rank_pct": 100.0,
                        "vol_surge": 1.0,
                        "trust_20d_ratio_pct": 0.0,
                        "atr_pct": round((atr_val / max(close_p, 1.0)) * 100.0, 2),
                        "planned_weight_pct": round(slot_weight * 100.0, 1),
                        "signal_close": round(close_p, 2),
                        "max_entry_price": round(close_p * open_mult, 2),
                        "atr": round(atr_val, 2),
                        "vpvr_poc": None,
                        "planned_shares": est_shares,
                        "preset_stop_price": round(close_p - 3.0 * atr_val, 2),
                        "preset_ratchet_price": 0.0,
                        "preset_target_price": 0.0,
                        "hist_win_rate_pct": 0.0,
                        "wilson_lb_pct": 0.0,
                        "hist_trades": 0,
                        "hist_pf": 0.0,
                        "score": round(mc["score"] * 100.0, 1),
                        "next_earnings": mom_earn.get(sym, {}).get("next_earnings") if is_us else None,
                        "entry_rule": f"[長線動能25% · 14日保護Top-3 / 權重{slot_weight*100:.1f}% / 60日{mc['ret60_pct']:+.1f}%] 明日開盤 <= {close_p * open_mult:.2f} {unit_lbl} 買進 {est_shares:,} 股；3.0 ATR移動停損 {close_p - 3.0 * atr_val:.2f}",
                    }
                )

    exit_watch_rules = [
        _build_exit_rules_for_position(
            pos,
            feature_map[pos["symbol"]].iloc[-1] if pos["symbol"] in feature_map and not feature_map[pos["symbol"]].empty else None,
            state,
        )
        for pos in state["positions"]
    ]

    recommended_candidates = _build_recommended_candidates(
        feature_map=feature_map,
        live_map=live_map,
        name_map=name_map,
        sector_map=sector_map,
        held_syms=held_syms,
        latest_breadth=latest_breadth,
        total_eq=total_eq,
        state=state,
        bo_breadth_min=bo_breadth_min,
        limit=8,
    )

    state["tomorrow_plan"] = {
        "analysis_close_date": analysis_close_date,
        "generated_at": _now_iso(),
        "market_breadth_pct": state["latest_breadth_pct"],
        "allow_new_entries": latest_breadth >= 0.40 or bool(buy_watchlist),
        "bear_defense_active": bear_defense_active,
        "trust_filter_active": trust_filter_active,
        "mom_rebalance_due": mom_rebalance_due,
        "mom_spy_ok": mom_spy_ok,
        "mom_targets": mom_targets,
        "sox_lead_signal": sox_sig,
        "us_macro_sweep": us_sweep_sig,
        "buy_watchlist": buy_watchlist,
        "recommended_candidates": recommended_candidates,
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

    if bool(state.get("auto_ai_review_enabled", True)):
        try:
            dispatch_ai_strategy_review(
                market=mkt,
                state=state,
                ohlcv_map=ohlcv_map,
                feature_map=feature_map,
                name_map=name_map,
                sector_map=sector_map,
                close_date=analysis_close_date,
                breadth_prev=breadth_prev,
                force=False,
            )
        except Exception:
            pass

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


def _build_recommended_candidates(
    *,
    feature_map: dict[str, pd.DataFrame],
    live_map: dict,
    name_map: dict[str, str],
    sector_map: dict[str, dict[str, str]],
    held_syms: set[str],
    latest_breadth: float,
    total_eq: float,
    state: dict,
    bo_breadth_min: float = 0.55,
    limit: int = 8,
) -> list[dict]:
    """Always build Top-N structurally ranked candidates (Pullback + Breakout B5) with full pass/missing checklist for manual user evaluation."""
    mkt = _norm_market(state.get("market", "tw"))
    is_us = mkt == "us"
    mode = str(state.get("strategy_mode", "wave_compound"))
    buy_fee = 0.001425 * float(state.get("fee_discount", 0.0 if is_us else 0.60))
    odd_lot = bool(state.get("odd_lot", True))
    slot_weight = 0.33 if is_us else (0.165 if mode in ("tri_engine", "dual_engine") else 0.33)
    be_mult = _wave_be_atr(mkt)
    breadth_pct = round(latest_breadth * 100.0, 1)
    breadth_blocked = latest_breadth < 0.40

    pool = []
    for sym, feats in feature_map.items():
        if sym in held_syms or feats.empty:
            continue
        r = feats.iloc[-1]
        atr_raw = r.get("ATR")
        if pd.isna(atr_raw) or float(atr_raw) <= 0:
            continue
        atr_val = float(atr_raw)
        close_v = float(r.get("Close", 0.0))
        if close_v <= 0:
            continue
        ema20 = float(r.get("EMA_20", 0.0)) if pd.notna(r.get("EMA_20")) else 0.0
        ema60 = float(r.get("EMA_60", 0.0)) if pd.notna(r.get("EMA_60")) else 0.0
        ema20_slope = float(r.get("EMA_20_Slope", 0.0)) if pd.notna(r.get("EMA_20_Slope")) else 0.0
        adx = float(r.get("ADX_14", 0.0)) if pd.notna(r.get("ADX_14")) else 0.0
        cmf = float(r.get("CMF_20", 0.0)) if pd.notna(r.get("CMF_20")) else 0.0
        d52 = float(r.get("Dist_52W_High", -1.0)) if pd.notna(r.get("Dist_52W_High")) else -1.0
        z5 = float(r.get("Z_5", 0.0)) if pd.notna(r.get("Z_5")) else 0.0
        rsi3 = float(r.get("RSI_3", 50.0)) if pd.notna(r.get("RSI_3")) else 50.0
        er20 = float(r.get("Efficiency_20", 0.0)) if pd.notna(r.get("Efficiency_20")) else 0.0
        stab = bool(r.get("Stabilized", False))
        h60 = float(r["High_60_Prev"]) if pd.notna(r.get("High_60_Prev")) else float("nan")
        vol_r = float(r.get("Vol_Ratio_20", 1.0)) if pd.notna(r.get("Vol_Ratio_20")) else 1.0
        bias60 = float(r.get("Bias_60", (close_v / max(ema60, 1e-6) - 1.0)))
        tr5 = float(r.get("Trust_5D_Ratio", 0.0)) if pd.notna(r.get("Trust_5D_Ratio")) else 0.0
        in5 = float(r.get("Insti_5D_Ratio", 0.0)) if pd.notna(r.get("Insti_5D_Ratio")) else 0.0
        sec_rk = float(r.get("Sector_Rank", 0.5)) if pd.notna(r.get("Sector_Rank")) else 0.5
        sm60 = float(r.get("Sharpe_Mom_60", 0.0)) if pd.notna(r.get("Sharpe_Mom_60")) else 0.0

        # Track 1: 6-item Pullback structure
        pb_items = [
            (close_v > ema20 and ema20 > ema60 and ema20_slope > 0, "多頭均線排列", "差多頭均線排列(收>20E>60E)"),
            (adx >= 20.0, f"趨勢強度 ADX {adx:.0f}", f"差趨勢強度(ADX {adx:.0f}<20)"),
            (cmf > 0.0, f"主力流入 CMF {cmf:+.2f}", f"差資金流入(CMF {cmf:+.2f}≤0)"),
            (d52 >= -0.15, f"高檔無套牢 52W {d52*100:+.0f}%", f"差距52W高({d52*100:.0f}%<-15%)"),
            ((z5 <= -0.75) or (rsi3 <= 45.0), f"短線拉回 RSI3 {rsi3:.0f}", f"差短線拉回(RSI3 {rsi3:.0f}>45)"),
            ((er20 >= 0.20) and stab, f"K棒止穩 / ER {er20:.2f}", "差K棒止穩/路徑效率"),
        ]
        pb_passed_list = [ok_lbl for ok, ok_lbl, _ in pb_items if ok]
        pb_missing_list = [no_lbl for ok, _, no_lbl in pb_items if not ok]
        pb_cnt = len(pb_passed_list)

        # Track 2: 6-item Breakout B5 structure
        bo_flow_ok = (cmf > 0.0) if is_us else ((tr5 > 0.0) or (in5 > 0.0) or (cmf > 0.0))
        bo_items = [
            (np.isfinite(h60) and close_v > h60 and close_v > ema20 > ema60, "創60日新高多頭", "尚未突破60日高點"),
            (d52 >= -0.03, f"貼近52W創高 ({d52*100:+.1f}%)", f"距52W高 {d52*100:.0f}% (需≥-3%)"),
            (vol_r >= 1.4, f"放量突破 {vol_r:.1f}x", f"量比 {vol_r:.1f}x (需≥1.4x)"),
            (adx >= 18.0, f"動能起揚 ADX {adx:.0f}", f"ADX {adx:.0f} (<18)"),
            (bo_flow_ok, f"機構5D/資金轉強" if not is_us else f"CMF {cmf:+.2f}", "差機構5D/資金流入"),
            (bias60 <= 0.28, f"乖離健康 ({bias60*100:+.0f}%)", f"季線乖離過高 ({bias60*100:+.0f}%)"),
        ]
        bo_passed_list = [ok_lbl for ok, ok_lbl, _ in bo_items if ok]
        bo_missing_list = [no_lbl for ok, _, no_lbl in bo_items if not ok]
        bo_cnt = len(bo_passed_list)

        best_track = "breakout" if ((not is_us) and bo_cnt > pb_cnt) else "pullback"
        best_cnt = bo_cnt if best_track == "breakout" else pb_cnt
        if best_cnt < 3:
            continue

        passed_checks = list(bo_passed_list if best_track == "breakout" else pb_passed_list)
        missing_checks = list(bo_missing_list if best_track == "breakout" else pb_missing_list)
        if breadth_blocked:
            missing_checks.insert(0, f"大盤廣度 {breadth_pct:.1f}% < 40% 紅燈鎖")
        elif best_track == "breakout" and latest_breadth < bo_breadth_min:
            missing_checks.insert(0, f"突破需大盤廣度≥{int(round(bo_breadth_min * 100))}% (目前 {breadth_pct:.1f}%)")

        if breadth_blocked and best_cnt >= 5:
            verdict, tone = "個股結構極佳・受大盤紅燈壓抑（可小倉觀察）", "warn"
        elif (not breadth_blocked) and best_cnt >= 5:
            verdict, tone = ("🚀 B5 起爆結構達標・可評估進場" if best_track == "breakout" else "📉 回踩結構達標・可評估進場"), "up"
        else:
            verdict, tone = "結構偏強・尚缺 1–2 項條件", "warn"

        q = live_map.get(sym)
        ref_px = float(q.price) if (q and not np.isnan(q.price) and q.price > 0) else close_v
        cand_weight = 0.165 if ((not is_us) and mode == "tri_engine" and best_track == "breakout") else slot_weight
        slot_budget = total_eq * cand_weight
        raw_sh = slot_budget / (ref_px * (1.0 + buy_fee))
        est_shares = int(raw_sh) if (is_us or odd_lot) else int(raw_sh // 1000) * 1000
        sec_info = sector_map.get(sym, {})
        sec_name = sec_info.get("name", "強勢股") if isinstance(sec_info, dict) else "強勢股"

        rank_score = best_cnt * 100.0 + sec_rk * 25.0 + sm60 * 15.0 + adx * 0.5 + cmf * 30.0
        pool.append(
            (
                rank_score,
                {
                    "symbol": sym,
                    "name": (q.name if q else None) or name_map.get(sym, sym),
                    "sector_name": sec_name,
                    "close": round(ref_px, 2),
                    "atr": round(atr_val, 2),
                    "atr_pct": round((atr_val / ref_px) * 100.0, 2),
                    "planned_weight_pct": round(cand_weight * 100.0, 1),
                    "planned_shares": est_shares,
                    "preset_stop_price": round(max(ref_px - 2.2 * atr_val, 0.01), 2),
                    "catastrophe_stop_price": round(max(ref_px - 3.0 * atr_val, 0.01), 2),
                    "preset_ratchet_price": round(ref_px + (1.5 if best_track == "breakout" else be_mult) * atr_val, 2),
                    "pullback_passed": pb_cnt,
                    "pullback_total": 6,
                    "pullback_rate_pct": round(pb_cnt / 6.0 * 100.0, 0),
                    "breakout_passed": bo_cnt,
                    "breakout_total": 6,
                    "breakout_rate_pct": round(bo_cnt / 6.0 * 100.0, 0),
                    "best_track": best_track,
                    "passed_checks": passed_checks,
                    "missing_checks": missing_checks,
                    "verdict": verdict,
                    "verdict_tone": tone,
                    "adx_14": round(adx, 1),
                    "cmf_20": round(cmf, 3),
                    "dist_52w_high_pct": round(d52 * 100.0, 1),
                    "rsi_3": round(rsi3, 1),
                },
            )
        )
    pool.sort(key=lambda x: x[0], reverse=True)
    return [x[1] for x in pool[:limit]]


def ensure_recommended_candidates(market: str = "tw", force: bool = False) -> dict:
    """Populate tomorrow_plan.recommended_candidates on an initialized account without altering positions or trades."""
    mkt = _norm_market(market)
    with _PAPER_LOCK:
        state = load_paper_state(mkt)
        if not state.get("initialized"):
            return state
        plan = state.setdefault("tomorrow_plan", {})
        if (not force) and isinstance(plan.get("recommended_candidates"), list) and len(plan["recommended_candidates"]) > 0:
            return state
        ctx = _prepare_market_features(state)
        _recompute_summary(state)
        total_eq = float(state["summary"]["equity"])
        held_syms = {p["symbol"] for p in state.get("positions", [])}
        is_us = mkt == "us"
        mode = str(state.get("strategy_mode", "wave_compound"))
        sox_sig = get_latest_tw_sox_signal() if ((not is_us) and mode == "tri_engine") else None
        bo_breadth_min = 0.45 if (sox_sig and sox_sig.get("early_b5_active")) else 0.55
        us_sweep_sig = get_latest_us_macro_sweep_status(ctx["latest_breadth"]) if (is_us and mode == "wave_compound") else None
        recs = _build_recommended_candidates(
            feature_map=ctx["feature_map"],
            live_map={},
            name_map=ctx["name_map"],
            sector_map=ctx["sector_map"],
            held_syms=held_syms,
            latest_breadth=ctx["latest_breadth"],
            total_eq=total_eq,
            state=state,
            bo_breadth_min=bo_breadth_min,
            limit=8,
        )
        plan["recommended_candidates"] = recs
        plan["sox_lead_signal"] = sox_sig
        plan["us_macro_sweep"] = us_sweep_sig
        plan["market_breadth_pct"] = round(ctx["latest_breadth"] * 100.0, 1)
        state["latest_breadth_pct"] = round(ctx["latest_breadth"] * 100.0, 1)
        return save_paper_state(state, mkt)


def manual_buy_position(
    symbol: str,
    market: str = "tw",
    weight_pct: Optional[float] = None,
    sleeve: Optional[str] = None,
) -> dict:
    """Manually buy a stock in the live paper-trading account after user evaluates its structural checklist."""
    mkt = _norm_market(market)
    is_us = mkt == "us"
    bare = normalize_us_symbol(symbol) if is_us else normalize_symbol(symbol)
    with _PAPER_LOCK:
        state = load_paper_state(mkt)
        if not state.get("initialized"):
            raise RuntimeError("尚未啟動模擬帳戶，請先投入資金啟動回合。")
        if any(p["symbol"] == bare for p in state.get("positions", [])):
            raise ValueError(f"{bare} 目前已在模擬持倉中。")

        hist = fetch_us_stock_history(bare, years=1) if is_us else fetch_stock_history(bare, years=1, include_chips=True)
        if hist.empty:
            raise ValueError(f"找不到 {bare} 的歷史股價資料。")
        feats = compute_horizon_features(hist, atr_pct_min=0.018 if is_us else 0.022)
        last_r = feats.iloc[-1]
        close_p = float(last_r["Close"])
        atr_val = float(last_r["ATR"]) if (pd.notna(last_r.get("ATR")) and float(last_r["ATR"]) > 0) else max(close_p * 0.025, 0.01)

        live_p = close_p
        stock_name = bare
        quote_ts = _today_str()
        try:
            quotes = fetch_us_realtime_quotes([bare]) if is_us else fetch_realtime_quotes([bare])
            if quotes:
                q = quotes[0]
                if not np.isnan(q.price) and q.price > 0:
                    live_p = float(q.price)
                if q.name:
                    stock_name = q.name
                if q.timestamp:
                    quote_ts = q.timestamp
        except Exception:
            pass
        if stock_name == bare:
            recs = (state.get("tomorrow_plan") or {}).get("recommended_candidates") or []
            for rc in recs:
                if rc.get("symbol") == bare and rc.get("name"):
                    stock_name = str(rc["name"])
                    break

        _recompute_summary(state)
        total_eq = float(state["summary"]["equity"])
        mode = str(state.get("strategy_mode", "wave_compound"))
        chosen_sleeve = sleeve or ("BO_33" if (not is_us and mode == "tri_engine") else ("WAVE_75" if is_us else "WAVE_34"))
        default_w = 0.33 if is_us else (0.165 if mode in ("tri_engine", "dual_engine") else 0.33)
        slot_w = float(weight_pct) / 100.0 if (weight_pct is not None and weight_pct > 0) else default_w
        slot_w = min(max(slot_w, 0.05), 0.50)

        slip = float(state["slippage_bps"]) / 10_000.0
        buy_fee = 0.001425 * float(state["fee_discount"])
        fill_p = live_p * (1.0 + slip)
        budget = min(total_eq * slot_w, float(state["cash"]))
        raw_sh = budget / (fill_p * (1.0 + buy_fee))
        shares = int(raw_sh) if (is_us or bool(state.get("odd_lot", True))) else int(raw_sh // 1000) * 1000
        if shares <= 0:
            raise ValueError(f"可用現金不足以買進 {bare}（現金 {float(state['cash']):,.0f}，現價 {fill_p:.2f}）。")

        cost = shares * fill_p * (1.0 + buy_fee)
        if cost > float(state["cash"]):
            raise ValueError("可用現金不足。")
        init_stop = round(max(fill_p - 2.2 * atr_val, 0.01), 2)
        cat_stop = round(max(fill_p - 3.0 * atr_val, 0.01), 2)
        today_str = _today_str()
        state["cash"] = float(state["cash"]) - cost
        state["positions"].append(
            {
                "symbol": bare,
                "name": stock_name,
                "sleeve": chosen_sleeve,
                "sector_code": f"MANUAL_{bare}",
                "sector_name": "自主評估買進",
                "shares": shares,
                "entry_date": today_str,
                "last_counted_date": today_str,
                "entry_price": round(fill_p, 2),
                "current_price": round(live_p, 2),
                "entry_cost": round(cost, 2),
                "entry_atr": round(atr_val, 2),
                "trail_stop": init_stop,
                "catastrophe_stop": cat_stop,
                "max_price_seen": round(live_p, 2),
                "hold_days": 1,
                "quote_time": quote_ts,
                "stop_history": [
                    {
                        "time": _now_iso(),
                        "old_stop": init_stop,
                        "new_stop": init_stop,
                        "reason": f"自主評估手動買進（倉位 {slot_w*100:.1f}% · -2.2ATR 停損 {init_stop:.2f} / -3ATR 止血 {cat_stop:.2f}）",
                    }
                ],
            }
        )
        # Refresh exit rules & remove bought symbol from recommended_candidates
        plan = state.setdefault("tomorrow_plan", {})
        plan["recommended_candidates"] = [
            rc for rc in (plan.get("recommended_candidates") or []) if rc.get("symbol") != bare
        ]
        exit_rules = list(plan.get("exit_watch_rules") or [])
        exit_rules.append(_build_exit_rules_for_position(state["positions"][-1], last_r, state))
        plan["exit_watch_rules"] = exit_rules

        _recompute_summary(state)
        _sync_today_snapshot(state, today_str)
        _sync_paper_journal_md(state)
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


def set_ai_auto_review(enabled: bool, market: str = "tw") -> dict:
    """Enable or pause automatic AI diagnostic & strategy-validation invocation on loss/missed gainers."""
    mkt = _norm_market(market)
    with _PAPER_LOCK:
        state = load_paper_state(mkt)
        state["auto_ai_review_enabled"] = bool(enabled)
        return save_paper_state(state, mkt)


def trigger_manual_ai_review(market: str = "tw", force: bool = True, launcher=None) -> dict:
    """Immediately scan today's losses & >=5% missed gainers and dispatch Antigravity AI validation."""
    mkt = _norm_market(market)
    with _PAPER_LOCK:
        state = load_paper_state(mkt)
        if not state.get("initialized"):
            raise RuntimeError("尚未設定模擬資金，無法執行 AI 健檢。")
        ctx = _prepare_market_features(state)
        ohlcv_map = ctx["ohlcv_map"]
        dated = [df.index[-1] for df in ohlcv_map.values() if not df.empty]
        close_date = max(dated).strftime("%Y-%m-%d") if dated else _today_str()
        dispatch_ai_strategy_review(
            market=mkt,
            state=state,
            ohlcv_map=ohlcv_map,
            feature_map=ctx["feature_map"],
            name_map=ctx["name_map"],
            sector_map=ctx["sector_map"],
            close_date=close_date,
            breadth_prev=ctx["breadth_prev"],
            force=force,
            launcher=launcher,
        )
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
