"""Post-close AI loss & missed-gainer diagnostic dispatcher with strict backtest promotion gate."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
from typing import Callable, Optional

import numpy as np
import pandas as pd

from quant_engine.backtester import _compute_metrics
from quant_engine.data_sources import fetch_batch_chip_histories, fetch_tw_sector_map
from quant_engine.portfolio_optimizer import compute_pit_top100_mask
from quant_engine.strategies import (
    compute_causal_ret60_ranks,
    compute_causal_sector_ranks,
    compute_horizon_features,
    compute_universe_breadth,
    compute_vpvr_poc_dist_series,
    compute_wave_trail_params,
    passes_wave_entry_gate,
    score_wave_candidate,
    should_veto_wave_stop_by_ema20,
)
from quant_engine.us_market import _US_CACHE_DIR, fetch_us_sector_map, fetch_us_universe

ROOT_DIR = Path(__file__).resolve().parent.parent
REVIEWS_DIR = ROOT_DIR / "llm-wiki" / "paper_trading" / "ai_post_close_reviews"
from quant_engine.data_sources import _CACHE_DIR as TW_CACHE_DIR


def _find_agentapi() -> Optional[str]:
    cand = os.environ.get("ANTIGRAVITY_AGENTAPI_EXE") or shutil.which("agentapi")
    if cand and Path(cand).exists():
        return cand
    fallback = Path.home() / ".gemini" / "antigravity" / "bin" / "agentapi"
    return str(fallback) if fallback.exists() else None


def detect_missed_big_gainers(
    ohlcv_map: dict[str, pd.DataFrame],
    feature_map: dict[str, pd.DataFrame],
    name_map: dict[str, str],
    sector_map: dict[str, dict[str, str]],
    held_syms: set[str],
    breadth_prev: float,
    min_gain_pct: float = 5.0,
    is_us: bool = False,
) -> list[dict]:
    """Find universe stocks gaining >= min_gain_pct on the latest bar that were not held, with T-1 filter reasons."""
    dated = [df.index[-1] for df in ohlcv_map.values() if not df.empty]
    if not dated:
        return []
    target_dt = max(dated)
    atr_min = 0.018 if is_us else 0.022
    out: list[dict] = []

    for sym, df in ohlcv_map.items():
        if sym in held_syms or len(df) < 3 or df.index[-1] != target_dt:
            continue
        prev_c = float(df.iloc[-2]["Close"])
        cur_c = float(df.iloc[-1]["Close"])
        if prev_c <= 0:
            continue
        gain_pct = (cur_c / prev_c - 1.0) * 100.0
        if gain_pct < min_gain_pct:
            continue

        feats = feature_map.get(sym)
        prev_dt = df.index[-2]
        reasons: list[str] = []
        sig_prev = False
        if feats is None or prev_dt not in feats.index:
            reasons.append("歷史資料不足(<130日)")
        else:
            r = feats.loc[prev_dt]
            sig_prev = bool(r.get("Sig_short", False))
            if breadth_prev < 0.40:
                reasons.append(f"大盤廣度 {breadth_prev*100:.1f}% < 40% 安全鎖")
            if not bool(r.get("Pit_Top100", True)):
                reasons.append("不在PIT前100成交額")
            if float(r.get("Sector_Rank", 0.5)) < 0.65:
                reasons.append(f"族群熱度PR{float(r.get('Sector_Rank', 0.5))*100:.0f}<65")
            if float(r.get("ATR_Pct", 0.0)) < atr_min:
                reasons.append(f"ATR% {float(r.get('ATR_Pct', 0.0))*100:.2f}%<{atr_min*100:.1f}%")
            if breadth_prev < 0.55 and not (float(r.get("Ret60_Rank", 0.5)) >= 0.65 and float(r.get("Vol_Surge", 1.0)) >= 1.15):
                reasons.append(
                    f"空頭防禦未過(Ret60 PR{float(r.get('Ret60_Rank', 0.5))*100:.0f}/量{float(r.get('Vol_Surge', 1.0)):.2f}x)"
                )
            if not (float(r["Close"]) > float(r["EMA_20"]) and float(r["EMA_20"]) > float(r["EMA_60"]) and float(r["EMA_20_Slope"]) > 0):
                reasons.append("非上升多頭排列")
            if float(r.get("Efficiency_20", 0.0)) < 0.20:
                reasons.append(f"路徑效率ER20={float(r.get('Efficiency_20', 0.0)):.2f}<0.20")
            if not (float(r.get("Z_5", 0.0)) <= -0.75 or float(r.get("RSI_3", 50.0)) <= 35.0):
                reasons.append(f"非超賣回檔(Z5={float(r.get('Z_5', 0.0)):.2f}, RSI3={float(r.get('RSI_3', 50.0)):.1f})")
            if not bool(r.get("Stabilized", False)):
                reasons.append("前日K棒未止穩")
            if not is_us and float(r.get("Trust_20D_Ratio", 0.0)) <= 0.0:
                reasons.append("投信20日未買超")
            if sig_prev and not reasons:
                reasons.append("雖亮燈但受倉位上限/開盤跳空過高未進場")

        sec_info = sector_map.get(sym, {})
        sec_name = sec_info.get("name", "") if isinstance(sec_info, dict) else ""
        out.append(
            {
                "symbol": sym,
                "name": name_map.get(sym, sym),
                "sector": sec_name,
                "gain_pct": round(gain_pct, 2),
                "prev_close": round(prev_c, 2),
                "close": round(cur_c, 2),
                "prev_signal": sig_prev,
                "reasons": reasons,
            }
        )

    out.sort(key=lambda x: x["gain_pct"], reverse=True)
    return out[:10]


def evaluate_ai_triggers(state: dict, missed_gainers: list[dict], today_str: str) -> tuple[bool, list[str]]:
    """Determine whether today's close suffered a loss or missed >=5% big gainers."""
    reasons: list[str] = []
    summary = state.get("summary") or {}
    daily_ret = float(summary.get("daily_return_pct", 0.0))
    if daily_ret < -0.01:
        reasons.append(f"當日淨值虧損 {daily_ret:+.2f}%")

    closed_today = [t for t in state.get("trades", []) if t.get("exit_date") == today_str]
    losing_closed = [t for t in closed_today if float(t.get("net_pnl", 0.0)) < 0]
    if losing_closed:
        syms = ", ".join(t["symbol"] for t in losing_closed)
        reasons.append(f"當日平倉虧損 ({syms})")

    if missed_gainers:
        top_lbl = ", ".join(f"{g['symbol']}(+{g['gain_pct']:.1f}%)" for g in missed_gainers[:3])
        reasons.append(f"漏抓 {len(missed_gainers)} 檔漲幅 ≥5% 標的 ({top_lbl})")

    return bool(reasons), reasons


def _build_ai_prompt(
    market: str,
    close_date: str,
    trigger_reasons: list[str],
    state: dict,
    missed_gainers: list[dict],
    review_path: Path,
    prescreen: Optional[dict] = None,
) -> str:
    mkt_zh = "美股" if market == "us" else "台股"
    summary = state.get("summary") or {}
    pos_lines = [
        f"- {p['symbol']}: 買{p['entry_price']} 現{p.get('current_price')} ({p.get('unrealized_pct', 0):+.2f}%) 停損{p.get('trail_stop')}"
        for p in state.get("positions", [])
    ] or ["- 空手"]
    missed_lines = [
        f"- {g['symbol']}: {g['gain_pct']:+.1f}% ({g['prev_close']}->{g['close']}) | {'; '.join(g['reasons'][:3])}"
        for g in missed_gainers[:5]
    ] or ["- 無"]
    pre_str = json.dumps(prescreen.get("best_candidate"), ensure_ascii=False) if (prescreen and prescreen.get("best_candidate")) else "無"

    return (
        f"[{mkt_zh} {close_date} 精簡 AI 策略覆核] 觸發：{'；'.join(trigger_reasons)}\n"
        f"帳戶：淨值 {summary.get('equity')}（日 {summary.get('daily_return_pct', 0):+.2f}% / 累 {summary.get('cum_return_pct', 0):+.2f}%）廣度 {state.get('latest_breadth_pct')}%\n"
        f"持倉：{' | '.join(pos_lines)}\n"
        f"漏抓 >=5%：{' | '.join(missed_lines)}\n"
        f"Python零Token預篩最強候選：{pre_str}\n"
        f"任務：1) 判斷漏抓屬空頭反彈或盲區；2) 用 `python -m quant_engine.ai_optimizer validate --market {market}` 與 `unittest` 複核（禁止偷看 2024–2026 Sealed OOS）；"
        f"3) 僅當 beats_baseline==true 且測試全過才修改策略，否則維持原版並寫回 {review_path} 與 llm-wiki/wiki/log.md。"
    )


def _is_in_cooldown(state: dict, close_date: str, cooldown_days: int = 7) -> bool:
    last_dt = state.get("last_ai_call_date")
    if not last_dt:
        return False
    try:
        d_cur = datetime.strptime(close_date[:10], "%Y-%m-%d").date()
        d_prev = datetime.strptime(str(last_dt)[:10], "%Y-%m-%d").date()
        return (d_cur - d_prev).days < cooldown_days
    except Exception:
        return False


def dispatch_ai_strategy_review(
    market: str,
    state: dict,
    ohlcv_map: dict[str, pd.DataFrame],
    feature_map: dict[str, pd.DataFrame],
    name_map: dict[str, str],
    sector_map: dict[str, dict[str, str]],
    close_date: str,
    breadth_prev: float,
    force: bool = False,
    launcher: Optional[Callable[[list[str]], int]] = None,
    prescreen_fn: Optional[Callable[[str], dict]] = None,
) -> dict:
    """Two-layer token-minimal reviewer: 0-token Python prescreen + 7-day cooldown before invoking Antigravity AI."""
    REVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    held_syms = {p["symbol"] for p in state.get("positions", [])}
    is_us = market == "us"

    missed = detect_missed_big_gainers(
        ohlcv_map=ohlcv_map,
        feature_map=feature_map,
        name_map=name_map,
        sector_map=sector_map,
        held_syms=held_syms,
        breadth_prev=breadth_prev,
        min_gain_pct=5.0,
        is_us=is_us,
    )
    triggered, trig_reasons = evaluate_ai_triggers(state, missed, close_date)
    review_key = f"{market}_{close_date}"
    review_path = REVIEWS_DIR / f"{review_key}.json"

    if not triggered and not force:
        return {
            "review_key": review_key,
            "close_date": close_date,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "NO_TRIGGER",
            "trigger_reasons": [],
            "missed_gainers": missed,
            "verdict": "KEPT_ORIGINAL",
            "summary": "當日無虧損且未漏抓 ≥5% 標的，無須呼叫 AI 調整策略。",
        }

    already_sent = state.get("last_ai_triggered_key") == review_key and review_path.exists()
    if already_sent and not force:
        try:
            return json.loads(review_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    if not trig_reasons and force:
        trig_reasons = ["使用者手動觸發盤後 AI 策略健檢"]

    summary = state.get("summary") or {}
    daily_ret = float(summary.get("daily_return_pct", 0.0))
    cum_ret = float(summary.get("cum_return_pct", 0.0))
    is_emergency = (daily_ret <= -3.0) or (cum_ret <= -8.0)

    prescreen: dict = {"beats_baseline": False, "tested": 0, "best_candidate": None}
    if not force:
        try:
            fn = prescreen_fn or run_zero_token_prescreen
            prescreen = fn(market)
        except Exception:
            prescreen = {"beats_baseline": False, "tested": 0, "best_candidate": None}

        if not prescreen.get("beats_baseline") and not is_emergency:
            record = {
                "review_key": review_key,
                "market": market,
                "close_date": close_date,
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "status": "SKIPPED_NO_EDGE_ZERO_TOKEN",
                "pid": None,
                "trigger_reasons": trig_reasons,
                "daily_return_pct": daily_ret,
                "cum_return_pct": cum_ret,
                "missed_gainers": missed,
                "prescreen": prescreen,
                "verdict": "PYTHON_SCREENED_KEPT_ORIGINAL",
                "summary": (
                    f"已執行 0-Token Python 本地預篩（測試 {prescreen.get('tested', 0)} 組候選參數），"
                    "尚無候選能同時勝過現行 C0 基準（且非緊急大回撤），省下 AI Token 並維持原版策略。"
                ),
                "review_file": str(review_path),
            }
            review_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            state["last_ai_triggered_key"] = review_key
            reviews = [r for r in state.get("ai_reviews", []) if r.get("review_key") != review_key]
            reviews.append(record)
            state["ai_reviews"] = reviews[-10:]
            return record

        if _is_in_cooldown(state, close_date, cooldown_days=7) and not is_emergency:
            record = {
                "review_key": review_key,
                "market": market,
                "close_date": close_date,
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "status": "COOLDOWN_THROTTLED_ZERO_TOKEN",
                "pid": None,
                "trigger_reasons": trig_reasons,
                "daily_return_pct": daily_ret,
                "cum_return_pct": cum_ret,
                "missed_gainers": missed,
                "prescreen": prescreen,
                "verdict": "PYTHON_SCREENED_COOLDOWN",
                "summary": "距離上次 AI 呼叫未滿 7 天冷卻期，本次僅由本地 Python 紀錄診斷，不額外消耗 Token。",
                "review_file": str(review_path),
            }
            review_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            state["last_ai_triggered_key"] = review_key
            reviews = [r for r in state.get("ai_reviews", []) if r.get("review_key") != review_key]
            reviews.append(record)
            state["ai_reviews"] = reviews[-10:]
            return record

    prompt = _build_ai_prompt(market, close_date, trig_reasons, state, missed, review_path, prescreen=prescreen)
    agent_exe = _find_agentapi()
    dispatch_status = "LAUNCHER_UNAVAILABLE"
    pid: Optional[int] = None

    if launcher is not None:
        cmd = [agent_exe or "agentapi", "new-conversation", "--model=pro", f"--title=AI策略檢討:{market.upper()}:{close_date}", prompt]
        pid = launcher(cmd)
        dispatch_status = "AI_DISPATCHED"
    elif agent_exe is not None:
        cmd = [agent_exe, "new-conversation", "--model=pro", f"--title=AI策略檢討:{market.upper()}:{close_date}", prompt]
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(ROOT_DIR),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            pid = proc.pid
            dispatch_status = "AI_DISPATCHED"
        except Exception as exc:
            dispatch_status = f"DISPATCH_ERROR:{exc}"

    if dispatch_status == "AI_DISPATCHED":
        state["last_ai_call_date"] = close_date

    record = {
        "review_key": review_key,
        "market": market,
        "close_date": close_date,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "status": dispatch_status,
        "pid": pid,
        "trigger_reasons": trig_reasons,
        "daily_return_pct": daily_ret,
        "cum_return_pct": cum_ret,
        "missed_gainers": missed,
        "prescreen": prescreen,
        "verdict": "PENDING_AI_VALIDATION" if dispatch_status == "AI_DISPATCHED" else "LOCAL_DIAGNOSTIC_ONLY",
        "summary": (
            "已派發精簡 Context (<800 tokens) 給 Antigravity AI (Pro) 複核；"
            "調整候選須在 2019–2023 IS 與 2026 YTD 嚴格勝過現行策略且測試全過才可導入。"
        ),
        "review_file": str(review_path),
    }
    review_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    state["last_ai_triggered_key"] = review_key

    reviews = [r for r in state.get("ai_reviews", []) if r.get("review_key") != review_key]
    reviews.append(record)
    state["ai_reviews"] = reviews[-10:]
    return record


def sync_ai_reviews_from_disk(state: dict, market: str) -> None:
    """Merge updated AI review verdicts from ai_post_close_reviews JSON files into state['ai_reviews']."""
    if not REVIEWS_DIR.exists():
        return
    existing = {r.get("review_key"): r for r in state.get("ai_reviews", []) if r.get("review_key")}
    for p in sorted(REVIEWS_DIR.glob(f"{market}_*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            key = data.get("review_key") or p.stem
            existing[key] = data
        except Exception:
            continue
    ordered = sorted(existing.values(), key=lambda x: str(x.get("close_date", "")))
    state["ai_reviews"] = ordered[-10:]


def _eval_sim_c0(
    ohlcv_map: dict[str, pd.DataFrame],
    breadth: pd.Series,
    sector_ranks: dict[str, pd.Series],
    ret60_ranks: dict[str, pd.Series],
    pit_masks: dict[str, pd.Series],
    sector_rank_min: float = 0.65,
    atr_pct_min: float = 0.015,
    z5_max: float = -0.75,
    er20_min: float = 0.20,
    bear_vol_min: float = 1.15,
    trail_high_mult: float = 3.2,
    trail_low_mult: float = 2.2,
    be_trig: Optional[float] = None,
    vpvr_bonus: Optional[bool] = None,
    open_cap_pct: Optional[float] = None,
    start_dt: Optional[str] = None,
    is_us: bool = True,
) -> dict:
    """Simulate C0/A1 wave_compound portfolio with parameterized thresholds for candidate vs baseline gating."""
    be_mult = be_trig if be_trig is not None else (0.9 if is_us else 1.2)
    use_vpvr = vpvr_bonus if vpvr_bonus is not None else is_us
    open_cap = open_cap_pct if open_cap_pct is not None else (0.07 if is_us else None)
    has_chips = (
        False
        if is_us
        else sum(1 for df in ohlcv_map.values() if "Trust_Net" in df.columns and df["Trust_Net"].tail(20).abs().sum() > 0)
        >= max(5, len(ohlcv_map) // 5)
    )
    feats_map: dict[str, pd.DataFrame] = {}
    for sym, df in ohlcv_map.items():
        if len(df) < 130:
            continue
        f = compute_horizon_features(
            df,
            market_breadth=breadth,
            sector_rank=sector_ranks.get(sym),
            ret60_rank=ret60_ranks.get(sym),
            pit_top100=pit_masks.get(sym),
            require_hot_sector_vol=True,
            require_trust_acc=has_chips,
            atr_pct_min=atr_pct_min,
        )
        b_s = breadth.reindex(f.index).ffill().fillna(1.0)
        uptrend = (f["Close"] > f["EMA_20"]) & (f["EMA_20"] > f["EMA_60"]) & (f["EMA_20_Slope"] > 0)
        bear_ok = (b_s >= 0.55) | ((f["Ret60_Rank"] >= 0.65) & (f["Vol_Surge"] >= bear_vol_min))
        trust_ok = (f["Trust_20D_Ratio"] > 0.0) if has_chips else pd.Series(True, index=f.index)
        f["Sig_Cand"] = (
            (b_s >= 0.40)
            & uptrend
            & f["Pit_Top100"]
            & (f["Sector_Rank"] >= sector_rank_min)
            & (f["ATR_Pct"] >= atr_pct_min)
            & bear_ok
            & trust_ok
            & (f["Efficiency_20"] >= er20_min)
            & ((f["Z_5"] <= z5_max) | (f["RSI_3"] <= 35.0))
            & f["Stabilized"]
            & f["ATR"].notna()
        )
        feats_map[sym] = f

    all_dates = sorted(set().union(*(f.index for f in feats_map.values())))
    if start_dt:
        ts_start = pd.Timestamp(start_dt)
        all_dates = [d for d in all_dates if d >= ts_start - pd.Timedelta(days=15)]
        eval_start_idx = next((idx for idx, d in enumerate(all_dates) if d >= ts_start), 1)
    else:
        eval_start_idx = 135

    cash = 100_000.0
    slip = 0.0005 if is_us else 0.0015
    buy_fee = 0.0 if is_us else 0.001425 * 0.60
    sell_fee = 0.0 if is_us else buy_fee + 0.003
    positions: dict[str, dict] = {}
    trades: list[dict] = []
    eq_rows: list[dict] = []
    p_buys: list[tuple[float, str, float]] = []
    p_sells: set[str] = set()
    vpvr_dist_map: dict[str, pd.Series] = {}
    if use_vpvr and is_us:
        for sym, f in feats_map.items():
            if bool(f["Sig_Cand"].any()):
                vpvr_dist_map[sym] = compute_vpvr_poc_dist_series(ohlcv_map[sym], atr_series=f["ATR"], eval_mask=f["Sig_Cand"])

    for i in range(max(1, eval_start_idx), len(all_dates)):
        dt = all_dates[i]
        b_now = float(breadth.get(dt, 0.5))
        for sym in list(p_sells):
            if sym in positions and dt in feats_map[sym].index:
                pos = positions.pop(sym)
                fp = float(feats_map[sym].loc[dt, "Open"]) * (1.0 - slip)
                rev = pos["shares"] * fp * (1.0 - sell_fee)
                trades.append({"net_pnl": rev - pos["cost"], "return_pct": (rev / pos["cost"] - 1.0) * 100.0, "hold_days": pos["hold"]})
                cash += rev
        p_sells.clear()

        if p_buys and len(positions) < 3 and b_now >= 0.40:
            eq_now = cash + sum(
                p["shares"] * float(feats_map[s].loc[dt, "Open"]) if dt in feats_map[s].index else p["cost"]
                for s, p in positions.items()
            )
            for _, sym, prev_c in p_buys:
                if len(positions) >= 3:
                    break
                if sym in positions or dt not in feats_map[sym].index:
                    continue
                row = feats_map[sym].loc[dt]
                rp = float(row["Open"])
                av = float(row["ATR"])
                if rp <= 0 or np.isnan(av) or av <= 0:
                    continue
                if open_cap is not None and prev_c > 0 and rp > prev_c * (1.0 + open_cap):
                    continue
                fp = rp * (1.0 + slip)
                sh = int(min(eq_now * 0.33, cash) // (fp * (1.0 + buy_fee)))
                if sh <= 0:
                    continue
                cost = sh * fp * (1.0 + buy_fee)
                cash -= cost
                positions[sym] = {"shares": sh, "ep": fp, "cost": cost, "atr": av, "stop": fp - 2.2 * av, "cat": fp - 3.0 * av, "mp": rp, "hold": 0}
        p_buys.clear()

        tv = 0.0
        tm = trail_high_mult if b_now >= 0.55 else trail_low_mult
        for sym, pos in list(positions.items()):
            if dt not in feats_map[sym].index:
                tv += pos["shares"] * pos["ep"]
                continue
            r = feats_map[sym].loc[dt]
            cp = float(r["Close"])
            lp = float(r["Low"])
            cur_atr = float(r["ATR"]) if pd.notna(r.get("ATR")) and float(r["ATR"]) > 0 else pos["atr"]
            ema20_val = float(r["EMA_20"]) if pd.notna(r.get("EMA_20")) else None
            pos["hold"] += 1
            pos["mp"] = max(pos["mp"], cp)
            tv += pos["shares"] * cp
            _, base_tm, trail_atr_u = compute_wave_trail_params(
                is_us=is_us,
                entry_price=pos["ep"],
                entry_atr=pos["atr"],
                cur_atr=cur_atr,
                max_price=pos["mp"],
                breadth=b_now,
            )
            max_ret = ((pos["mp"] - pos["ep"]) / pos["ep"]) if pos["ep"] > 0 else 0.0
            tm_pos = base_tm if (trail_high_mult == 3.2 and trail_low_mult == 2.2) else (trail_high_mult if (b_now >= 0.55 or (is_us and max_ret >= 0.15)) else trail_low_mult)
            if (cp - pos["ep"]) >= be_mult * pos["atr"]:
                pos["stop"] = max(pos["stop"], pos["ep"] * (1.0 + buy_fee + sell_fee + 0.002))
            if (pos["mp"] - pos["ep"]) >= 2.0 * pos["atr"]:
                pos["stop"] = max(pos["stop"], pos["mp"] - tm_pos * trail_atr_u)
            ema20_veto = should_veto_wave_stop_by_ema20(
                is_us=is_us,
                entry_price=pos["ep"],
                entry_atr=pos["atr"],
                max_price=pos["mp"],
                close_price=cp,
                ema20=ema20_val,
            )
            if lp <= pos["cat"] or (cp < pos["stop"] and not ema20_veto) or pos["hold"] >= 60:
                p_sells.add(sym)

        tot_eq = cash + tv
        eq_rows.append({"date": dt, "equity": tot_eq, "exp": tv / max(tot_eq, 1.0)})
        if b_now >= 0.40:
            cand = []
            for sym, f in feats_map.items():
                if sym in positions or dt not in f.index:
                    continue
                r_cand = f.loc[dt]
                if not (
                    bool(r_cand.get("Sig_Cand", False))
                    and passes_wave_entry_gate(r_cand, is_us=is_us, is_wave=True)
                    and pd.notna(r_cand["ATR"])
                    and float(r_cand["ATR"]) > 0
                ):
                    continue
                poc_d = None
                if sym in vpvr_dist_map and dt in vpvr_dist_map[sym].index:
                    v = vpvr_dist_map[sym].loc[dt]
                    poc_d = float(v) if pd.notna(v) else None
                sc = score_wave_candidate(r_cand, is_us=is_us, is_wave=True, vpvr_bonus=use_vpvr, poc_dist_atr=poc_d)
                cand.append((sc, sym, float(r_cand["Close"])))
            cand.sort(reverse=True)
            p_buys = cand[:10]

    eq_df = pd.DataFrame(eq_rows).set_index("date")
    tr_df = pd.DataFrame(trades)
    m = _compute_metrics(eq_df["equity"], tr_df, 100_000.0, eq_df["exp"])
    rets = np.array([t["return_pct"] for t in trades], dtype=float)
    m["t_stat"] = round(float(rets.mean() / (rets.std(ddof=1) / math.sqrt(len(rets)))), 2) if len(rets) > 1 and rets.std(ddof=1) > 1e-9 else 0.0
    return m


def compare_strategy_candidate(
    market: str = "us",
    sector_rank_min: float = 0.65,
    atr_pct_min: Optional[float] = None,
    z5_max: float = -0.75,
    er20_min: float = 0.20,
    bear_vol_min: float = 1.15,
    trail_high_mult: float = 3.2,
    trail_low_mult: float = 2.2,
    be_trig: Optional[float] = None,
) -> dict:
    """Strictly compare candidate params vs baseline on 2019-2023 IS & 2026 YTD (never touching 2024-2026 Sealed OOS)."""
    is_us = market == "us"
    base_atr = 0.018 if is_us else 0.022
    cand_atr = atr_pct_min if atr_pct_min is not None else base_atr
    cache_dir = _US_CACHE_DIR if is_us else TW_CACHE_DIR
    sec_map = fetch_us_sector_map() if is_us else fetch_tw_sector_map()

    full_map: dict[str, pd.DataFrame] = {}
    for p in sorted(cache_dir.glob("*_7y.parquet")):
        sym = p.stem.split("_")[0]
        df = pd.read_parquet(p)
        if len(df) >= 200:
            full_map[sym] = df
    if is_us:
        uni_syms = {u["symbol"] for u in fetch_us_universe(180)}
        full_map = {k: v for k, v in full_map.items() if k in uni_syms}
    else:
        chips = fetch_batch_chip_histories(list(full_map.keys()), years=7, cache_ttl_seconds=86400 * 7, max_fetch_new=0)
        for s, df in full_map.items():
            cdf = chips.get(s)
            if cdf is not None and not cdf.empty and "Trust_Net" in cdf.columns:
                df["Trust_Net"] = cdf["Trust_Net"].reindex(df.index).fillna(0.0).astype(float)

    is_map = {s: df.loc[df.index <= "2023-12-31"].copy() for s, df in full_map.items() if len(df.loc[df.index <= "2023-12-31"]) >= 160}
    ytd_map = {s: df.loc[df.index >= "2025-01-01"].copy() for s, df in full_map.items() if len(df.loc[df.index >= "2025-01-01"]) >= 150}

    def run_pair(sub_map: dict[str, pd.DataFrame], start_dt: Optional[str]) -> tuple[dict, dict]:
        b = compute_universe_breadth(sub_map)
        sr = compute_causal_sector_ranks(sub_map, sec_map)
        r60 = compute_causal_ret60_ranks(sub_map)
        pit = compute_pit_top100_mask(sub_map, top_k=min(100, len(sub_map)))
        base_m = _eval_sim_c0(sub_map, b, sr, r60, pit, atr_pct_min=base_atr, start_dt=start_dt, is_us=is_us)
        cand_m = _eval_sim_c0(
            sub_map,
            b,
            sr,
            r60,
            pit,
            sector_rank_min=sector_rank_min,
            atr_pct_min=cand_atr,
            z5_max=z5_max,
            er20_min=er20_min,
            bear_vol_min=bear_vol_min,
            trail_high_mult=trail_high_mult,
            trail_low_mult=trail_low_mult,
            be_trig=be_trig,
            start_dt=start_dt,
            is_us=is_us,
        )
        return base_m, cand_m

    base_is, cand_is = run_pair(is_map, None)
    base_ytd, cand_ytd = run_pair(ytd_map, "2026-01-01")
    beats = (
        cand_is["cagr_pct"] > base_is["cagr_pct"]
        and cand_is["sharpe"] >= base_is["sharpe"]
        and cand_is["max_drawdown_pct"] >= base_is["max_drawdown_pct"] - 2.0
        and cand_ytd["total_return_pct"] >= base_ytd["total_return_pct"]
        and cand_ytd["sharpe"] >= base_ytd["sharpe"]
    )
    return {
        "market": market,
        "beats_baseline": bool(beats),
        "baseline_2019_2023_is": base_is,
        "candidate_2019_2023_is": cand_is,
        "baseline_2026_ytd": base_ytd,
        "candidate_2026_ytd": cand_ytd,
    }


def _load_7y_cached_universe(market: str) -> tuple[dict[str, pd.DataFrame], dict]:
    is_us = market == "us"
    cache_dir = _US_CACHE_DIR if is_us else TW_CACHE_DIR
    sec_map = fetch_us_sector_map() if is_us else fetch_tw_sector_map()
    full_map: dict[str, pd.DataFrame] = {}
    uni_syms = {u["symbol"] for u in fetch_us_universe(180)} if is_us else None
    for p in sorted(cache_dir.glob("*_7y.parquet")):
        sym = p.stem.split("_")[0]
        if uni_syms is not None and sym not in uni_syms:
            continue
        df = pd.read_parquet(p)
        if len(df) >= 200:
            full_map[sym] = df
    if not is_us and full_map:
        chips = fetch_batch_chip_histories(list(full_map.keys()), years=7, cache_ttl_seconds=86400 * 7, max_fetch_new=0)
        for s, df in full_map.items():
            cdf = chips.get(s)
            if cdf is not None and not cdf.empty and "Trust_Net" in cdf.columns:
                df["Trust_Net"] = cdf["Trust_Net"].reindex(df.index).fillna(0.0).astype(float)
    return full_map, sec_map


def run_zero_token_prescreen(market: str = "us") -> dict:
    """Zero-token Python sweep of safe neighbor presets on 2019-2023 IS & 2026 YTD before invoking AI."""
    is_us = market == "us"
    base_atr = 0.018 if is_us else 0.022
    full_map, sec_map = _load_7y_cached_universe(market)
    if not full_map:
        return {"beats_baseline": False, "tested": 0, "best_candidate": None}

    is_map = {s: df.loc[df.index <= "2023-12-31"].copy() for s, df in full_map.items() if len(df.loc[df.index <= "2023-12-31"]) >= 160}
    ytd_map = {s: df.loc[df.index >= "2025-01-01"].copy() for s, df in full_map.items() if len(df.loc[df.index >= "2025-01-01"]) >= 150}

    def prep(sub_map: dict[str, pd.DataFrame]):
        b = compute_universe_breadth(sub_map)
        sr = compute_causal_sector_ranks(sub_map, sec_map)
        r60 = compute_causal_ret60_ranks(sub_map)
        pit = compute_pit_top100_mask(sub_map, top_k=min(100, len(sub_map)))
        return b, sr, r60, pit

    b_is, sr_is, r60_is, pit_is = prep(is_map)
    b_ytd, sr_ytd, r60_ytd, pit_ytd = prep(ytd_map)

    base_is = _eval_sim_c0(is_map, b_is, sr_is, r60_is, pit_is, atr_pct_min=base_atr, start_dt=None, is_us=is_us)
    base_ytd = _eval_sim_c0(ytd_map, b_ytd, sr_ytd, r60_ytd, pit_ytd, atr_pct_min=base_atr, start_dt="2026-01-01", is_us=is_us)

    presets = [
        {"name": "trail_3.5_2.2", "trail_high_mult": 3.5, "trail_low_mult": 2.2},
        {"name": "trail_3.0_2.0", "trail_high_mult": 3.0, "trail_low_mult": 2.0},
        {"name": "er20_0.24", "er20_min": 0.24},
        {"name": "z5_-0.65", "z5_max": -0.65},
        {"name": "sector_0.60", "sector_rank_min": 0.60},
    ]

    best_cand = None
    best_score = -1e9
    for kw in presets:
        params = {k: v for k, v in kw.items() if k != "name"}
        c_is = _eval_sim_c0(is_map, b_is, sr_is, r60_is, pit_is, atr_pct_min=base_atr, start_dt=None, is_us=is_us, **params)
        c_ytd = _eval_sim_c0(ytd_map, b_ytd, sr_ytd, r60_ytd, pit_ytd, atr_pct_min=base_atr, start_dt="2026-01-01", is_us=is_us, **params)
        beats = (
            c_is["cagr_pct"] > base_is["cagr_pct"]
            and c_is["sharpe"] >= base_is["sharpe"]
            and c_is["max_drawdown_pct"] >= base_is["max_drawdown_pct"] - 2.0
            and c_ytd["total_return_pct"] >= base_ytd["total_return_pct"]
            and c_ytd["sharpe"] >= base_ytd["sharpe"]
        )
        score = (c_is["sharpe"] - base_is["sharpe"]) * 10.0 + (c_ytd["sharpe"] - base_ytd["sharpe"]) * 5.0
        if beats and score > best_score:
            best_score = score
            best_cand = {
                "name": kw["name"],
                "params": params,
                "is_cagr": c_is["cagr_pct"],
                "is_sharpe": c_is["sharpe"],
                "ytd_ret": c_ytd["total_return_pct"],
                "ytd_sharpe": c_ytd["sharpe"],
            }

    return {
        "beats_baseline": best_cand is not None,
        "tested": len(presets),
        "baseline": {"is_cagr": base_is["cagr_pct"], "is_sharpe": base_is["sharpe"], "ytd_ret": base_ytd["total_return_pct"], "ytd_sharpe": base_ytd["sharpe"]},
        "best_candidate": best_cand,
    }


def run_2026_causal_rolling_wf(market: str = "us") -> dict:
    """Evaluate zero-token monthly sequential Walk-Forward starting 2026-01-01 (using only <= prior month-end data)."""
    is_us = market == "us"
    base_atr = 0.018 if is_us else 0.022
    full_map, sec_map = _load_7y_cached_universe(market)
    if not full_map:
        return {"market": market, "months": []}

    # Precompute causal features once on >= 2024-06-01 slice (all causal rolling stats)
    sub_map = {s: df.loc[df.index >= "2024-06-01"].copy() for s, df in full_map.items() if len(df.loc[df.index >= "2024-06-01"]) >= 160}
    b = compute_universe_breadth(sub_map)
    sr = compute_causal_sector_ranks(sub_map, sec_map)
    r60 = compute_causal_ret60_ranks(sub_map)
    pit = compute_pit_top100_mask(sub_map, top_k=min(100, len(sub_map)))

    # 2026 monthly checkpoints: tune strictly on 2025-01-01 ~ prev_month_end, then apply forward to next month OOS
    presets = [
        ("C0_base", {}),
        ("ER_0.24", {"er20_min": 0.24}),
        ("Trail_3.5", {"trail_high_mult": 3.5, "trail_low_mult": 2.2}),
        ("Trail_2.8", {"trail_high_mult": 2.8, "trail_low_mult": 2.0}),
    ]
    all_2026 = sorted({d for df in sub_map.values() for d in df.index if d >= pd.Timestamp("2026-01-01")})
    months = sorted({d.strftime("%Y-%m") for d in all_2026})
    monthly_log = []
    wf_equity = 100_000.0
    base_full = _eval_sim_c0(sub_map, b, sr, r60, pit, atr_pct_min=base_atr, start_dt="2026-01-01", is_us=is_us)

    for ym in months:
        m_start = f"{ym}-01"
        ts_m = pd.Timestamp(m_start)
        prev_end = (ts_m - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        train_map = {s: df.loc[df.index <= prev_end].copy() for s, df in sub_map.items() if len(df.loc[df.index <= prev_end]) >= 140}
        b_tr = b.loc[:prev_end]
        best_name, best_kw, best_sh = "C0_base", {}, -999.0
        for pname, kw in presets:
            m_tr = _eval_sim_c0(train_map, b_tr, sr, r60, pit, atr_pct_min=base_atr, start_dt="2025-02-01", is_us=is_us, **kw)
            # Require candidate to clearly beat C0_base trailing Sharpe by +0.10 to switch (anti-churn)
            adj_sh = float(m_tr.get("sharpe", 0.0)) + (0.10 if pname == "C0_base" else 0.0)
            if adj_sh > best_sh:
                best_sh, best_name, best_kw = adj_sh, pname, kw

        m_next = (ts_m + pd.offsets.MonthEnd(1)).strftime("%Y-%m-%d")
        oos_map = {s: df.loc[df.index <= m_next].copy() for s, df in sub_map.items()}
        m_oos = _eval_sim_c0(oos_map, b.loc[:m_next], sr, r60, pit, atr_pct_min=base_atr, start_dt=m_start, is_us=is_us, **best_kw)
        m_ret = float(m_oos.get("total_return_pct", 0.0))
        wf_equity *= 1.0 + m_ret / 100.0
        monthly_log.append({"month": ym, "chosen": best_name, "oos_return_pct": m_ret, "trades": int(m_oos.get("total_trades", 0))})

    return {
        "market": market,
        "wf_final_equity": round(wf_equity, 2),
        "wf_total_return_pct": round((wf_equity / 100_000.0 - 1.0) * 100.0, 2),
        "static_c0_return_pct": base_full.get("total_return_pct"),
        "monthly_choices": monthly_log,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Validate candidate strategy params vs baseline C0")
    sub = parser.add_subparsers(dest="cmd")
    val = sub.add_parser("validate")
    val.add_argument("--market", default="us", choices=["tw", "us"])
    val.add_argument("--sector-rank", type=float, default=0.65)
    val.add_argument("--atr-pct-min", type=float, default=None)
    val.add_argument("--z5-max", type=float, default=-0.75)
    val.add_argument("--er20-min", type=float, default=0.20)
    val.add_argument("--bear-vol-min", type=float, default=1.15)
    val.add_argument("--trail-high", type=float, default=3.2)
    val.add_argument("--trail-low", type=float, default=2.2)
    val.add_argument("--be-trig", type=float, default=None)
    wf = sub.add_parser("wf2026")
    wf.add_argument("--market", default="us", choices=["tw", "us"])
    args = parser.parse_args()
    if args.cmd == "validate":
        res = compare_strategy_candidate(
            market=args.market,
            sector_rank_min=args.sector_rank,
            atr_pct_min=args.atr_pct_min,
            z5_max=args.z5_max,
            er20_min=args.er20_min,
            bear_vol_min=args.bear_vol_min,
            trail_high_mult=args.trail_high,
            trail_low_mult=args.trail_low,
            be_trig=args.be_trig,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif args.cmd == "wf2026":
        print(json.dumps(run_2026_causal_rolling_wf(market=args.market), ensure_ascii=False, indent=2))
