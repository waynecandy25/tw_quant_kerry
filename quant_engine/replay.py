"""Strictly causal chronological replay simulator for YTD/custom start-date visualization."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from quant_engine.backtester import _compute_metrics, _is_limit_locked
from quant_engine.data_sources import (
    _CACHE_DIR,
    fetch_batch_chip_histories,
    fetch_daily_institutional_snapshot,
    fetch_liquid_tw_universe,
    fetch_tw_sector_map,
    fetch_universe_histories,
)
from quant_engine.macro_signals import (
    compute_tw_sox_early_b5_series,
    compute_us_qqq_sweep_gate_series,
    fetch_macro_ohlcv,
)
from quant_engine.portfolio_optimizer import compute_pit_top100_mask
from quant_engine.rigorous_audit import CONSERVATIVE_COSTS, exact_binomial_pvalue
from quant_engine.strategies import (
    HORIZON_SPECS,
    compute_causal_ret60_ranks,
    compute_causal_sector_ranks,
    compute_horizon_features,
    compute_spy_ema50_gate,
    compute_universe_breadth,
    compute_vpvr_poc_dist_series,
    compute_wave_max_hold_days,
    compute_wave_trail_params,
    passes_tw_breakout_b5_entry,
    passes_tw_medquant_entry,
    passes_wave_entry_gate,
    rank_protected_momentum_candidates,
    score_tw_breakout_b5_candidate,
    score_tw_medquant_candidate,
    score_wave_candidate,
    should_veto_wave_stop_by_ema20,
    wilson_lower_bound,
)
from quant_engine.us_market import (
    fetch_us_sector_map,
    fetch_us_stock_history,
    fetch_us_universe,
    fetch_us_universe_histories,
)


def _load_replay_dataset(top_n: int = 220, market: str = "tw") -> tuple[list[dict[str, str]], dict[str, pd.DataFrame], dict[str, dict[str, str]]]:
    if market == "us":
        uni = fetch_us_universe(top_n=min(top_n, 180))
        ohlcv_all = fetch_us_universe_histories(uni, years=7, cache_ttl_seconds=86400)
        sec_map = fetch_us_sector_map()
        bounded = {s: df.loc[df.index >= "2024-03-01"].copy() for s, df in ohlcv_all.items() if len(df.loc[df.index >= "2024-03-01"]) >= 150}
        return uni, bounded, sec_map
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    uni_cache = _CACHE_DIR / "universe_220.json"
    universe: list[dict[str, str]]
    if uni_cache.exists() and top_n <= 220:
        try:
            universe = json.loads(uni_cache.read_text(encoding="utf-8"))[:top_n]
        except Exception:
            universe = fetch_liquid_tw_universe(top_n=top_n, min_turnover_ntd=30_000_000.0)
    else:
        universe = fetch_liquid_tw_universe(top_n=top_n, min_turnover_ntd=30_000_000.0)

    # Prefer warm 7y parquets if present (so 2025+2026 loads in <0.5s), otherwise 2y
    years_to_use = 7 if (_CACHE_DIR / f"{universe[0]['symbol']}_7y.parquet").exists() else 2
    ohlcv_all = fetch_universe_histories(universe, years=years_to_use, cache_ttl_seconds=86400, include_chips=False)
    chips = fetch_batch_chip_histories(list(ohlcv_all.keys()), years=years_to_use, cache_ttl_seconds=86400 * 3, max_fetch_new=40)
    snap = fetch_daily_institutional_snapshot()
    sec_map = fetch_tw_sector_map()

    bounded: dict[str, pd.DataFrame] = {}
    for s, df in ohlcv_all.items():
        sub = df.loc[df.index >= "2025-01-01"].copy()
        cdf = chips.get(s)
        if cdf is not None and not cdf.empty:
            al = cdf.reindex(sub.index).fillna(0.0)
            for col in ("Foreign_Net", "Trust_Net", "Dealer_Net"):
                if col in al.columns:
                    sub[col] = al[col].astype(float)
        if s in snap and not sub.empty:
            sdt = pd.to_datetime(snap[s].get("date"), errors="coerce")
            if pd.notna(sdt) and sdt in sub.index:
                for col in ("Foreign_Net", "Trust_Net", "Dealer_Net"):
                    if col in snap[s]:
                        sub.loc[sdt, col] = float(snap[s][col])
        if len(sub) >= 150:
            bounded[s] = sub
    return universe, bounded, sec_map


def _run_replay_sim(
    bounded: dict[str, pd.DataFrame],
    feats_map: dict[str, pd.DataFrame],
    breadth: pd.Series,
    name_map: dict[str, str],
    sec_map: dict[str, dict[str, str]],
    start_date: str = "2026-01-01",
    initial_capital: float = 100_000.0,
    odd_lot: bool = True,
    mode: str = "wave_compound",
    build_charts: bool = True,
    market: str = "tw",
    return_raw: bool = False,
) -> dict:
    is_us = market == "us"
    buy_fee = 0.0 if is_us else 0.001425 * CONSERVATIVE_COSTS["fee_discount"]
    sell_fee = 0.0 if is_us else buy_fee + CONSERVATIVE_COSTS["tax_rate"]
    slip = (5.0 if is_us else CONSERVATIVE_COSTS["slippage_bps"]) / 10_000.0
    spec = HORIZON_SPECS["short"]
    is_wave = mode == "wave_compound"
    max_pos = 3 if is_wave else 5

    start_ts = pd.Timestamp(start_date)
    warmup_ts = start_ts - pd.Timedelta(days=15)
    all_dates = [d for d in sorted(set().union(*(df.index for df in bounded.values()))) if d >= warmup_ts]

    cash = float(initial_capital)
    positions: list[dict] = []
    trades: list[dict] = []
    eq_rows: list[dict] = []
    stop_lines_by_sym: dict[str, list[dict]] = {}
    vpvr_dist_map: dict[str, pd.Series] = {}
    qqq_df: Optional[pd.DataFrame] = None
    sweep_sym: str = "TQQQ"
    sweep_name: str = "ProShares TQQQ (宏觀閒置停泊)"
    qqq_gate: Optional[pd.Series] = None
    qqq_sweep: Optional[dict] = None
    if is_us and is_wave:
        for sym, f in feats_map.items():
            if bool(f["Sig_short"].any()):
                vpvr_dist_map[sym] = compute_vpvr_poc_dist_series(bounded[sym], atr_series=f["ATR"], eval_mask=f["Sig_short"])
        if not return_raw and all_dates:
            try:
                m_ohlcv = fetch_macro_ohlcv(("QQQ", "TQQQ", "VIX", "VIX3M"))
                if "TQQQ" in m_ohlcv and not m_ohlcv["TQQQ"].empty:
                    qqq_df = m_ohlcv["TQQQ"]
                    sweep_sym = "TQQQ"
                    sweep_name = "ProShares TQQQ (宏觀閒置停泊)"
                elif "QQQ" in m_ohlcv and not m_ohlcv["QQQ"].empty:
                    qqq_df = m_ohlcv["QQQ"]
                    sweep_sym = "QQQ"
                    sweep_name = "Invesco QQQ (宏觀閒置停泊)"
                if qqq_df is not None:
                    m_closes = {k: df["Close"].astype(float) for k, df in m_ohlcv.items()}
                    qqq_gate = compute_us_qqq_sweep_gate_series(pd.DatetimeIndex(all_dates), breadth, m_closes)
            except Exception:
                qqq_df, qqq_gate = None, None

    for i in range(1, len(all_dates)):
        prev_dt, cur_dt = all_dates[i - 1], all_dates[i]
        if cur_dt < start_ts:
            continue

        # 1a. Execute queued close-triggered exits at cur_dt Open
        surv = []
        for pos in positions:
            sym = pos["symbol"]
            df = bounded[sym]
            if cur_dt not in df.index:
                surv.append(pos)
                continue
            row = df.loc[cur_dt]
            prev_c = float(df.loc[prev_dt, "Close"]) if prev_dt in df.index else float(row["Open"])
            if pos.get("pending_sell") and not _is_limit_locked(row, prev_c, "DOWN"):
                fill_ex = float(row["Open"]) * (1.0 - slip)
                rev = pos["shares"] * fill_ex * (1.0 - sell_fee)
                net = rev - pos["entry_cost"]
                ret_pct = (rev / pos["entry_cost"] - 1.0) * 100.0 if pos["entry_cost"] > 0 else 0.0
                cash += rev
                trades.append(
                    {
                        "symbol": sym,
                        "name": name_map.get(sym, sym),
                        "sector": sec_map.get(sym, {}).get("name", ""),
                        "entry_date": pos["entry_date"].strftime("%Y-%m-%d"),
                        "exit_date": cur_dt.strftime("%Y-%m-%d"),
                        "entry_price": round(pos["entry_price"], 2),
                        "exit_price": round(fill_ex, 2),
                        "shares": pos["shares"],
                        "hold_days": pos["hold_days"],
                        "net_pnl": round(net, 0),
                        "return_pct": round(ret_pct, 2),
                        "exit_reason": pos["pending_reason"],
                    }
                )
                continue
            surv.append(pos)
        positions = surv

        # 1b. Entries at cur_dt Open from prev_dt causal signal (+ US-X1 QQQ Macro Idle-Cash Sweeper)
        prev_qqq_ok = bool(qqq_gate.get(prev_dt, False)) if (qqq_gate is not None and prev_dt in qqq_gate.index) else False
        cands = []
        if len(positions) < max_pos:
            held = {p["symbol"] for p in positions}
            for sym, f in feats_map.items():
                if sym in held or prev_dt not in f.index or cur_dt not in bounded[sym].index:
                    continue
                fp = f.loc[prev_dt]
                if not (bool(fp["Sig_short"]) and passes_wave_entry_gate(fp, is_us=is_us, is_wave=is_wave)):
                    continue
                atr_v, atr_pct = float(fp["ATR"]), float(fp["ATR_Pct"])
                if pd.isna(atr_v) or atr_v <= 0:
                    continue
                poc_d = None
                if sym in vpvr_dist_map and prev_dt in vpvr_dist_map[sym].index:
                    v = vpvr_dist_map[sym].loc[prev_dt]
                    poc_d = float(v) if pd.notna(v) else None
                sc = score_wave_candidate(fp, is_us=is_us, is_wave=is_wave, vpvr_bonus=True, poc_dist_atr=poc_d)
                cands.append((sc, sym, sec_map.get(sym, {}).get("code", f"S_{sym}"), atr_v, atr_pct))
            cands.sort(key=lambda x: x[0], reverse=True)

        # Liquidate TQQQ/QQQ idle-cash sweep at open if macro gate turned off OR stock candidates need cash
        if qqq_sweep is not None and qqq_df is not None and cur_dt in qqq_df.index:
            need_cash_for_stock = bool(cands) and len(positions) < max_pos
            if (not prev_qqq_ok) or need_cash_for_stock:
                q_op = float(qqq_df.loc[cur_dt, "Open"])
                if q_op > 0:
                    fill_q_ex = q_op * (1.0 - slip)
                    q_rev = qqq_sweep["shares"] * fill_q_ex
                    q_net = q_rev - qqq_sweep["entry_cost"]
                    q_ret = (q_rev / qqq_sweep["entry_cost"] - 1.0) * 100.0 if qqq_sweep["entry_cost"] > 0 else 0.0
                    cash += q_rev
                    trades.append(
                        {
                            "symbol": sweep_sym,
                            "name": sweep_name,
                            "sector": "宏觀ETF停泊",
                            "sleeve": f"宏觀閒置停泊 {sweep_sym}",
                            "entry_date": qqq_sweep["entry_date"].strftime("%Y-%m-%d"),
                            "exit_date": cur_dt.strftime("%Y-%m-%d"),
                            "entry_price": round(qqq_sweep["entry_price"], 2),
                            "exit_price": round(fill_q_ex, 2),
                            "shares": qqq_sweep["shares"],
                            "hold_days": max(1, int(qqq_sweep["hold_days"])),
                            "net_pnl": round(q_net, 0),
                            "return_pct": round(q_ret, 2),
                            "exit_reason": "QQQ_SWEEP_TO_STOCK" if need_cash_for_stock else "QQQ_SWEEP_MACRO_OFF",
                        }
                    )
                    qqq_sweep = None

        qqq_val_open = (
            qqq_sweep["shares"] * (float(qqq_df.loc[cur_dt, "Open"]) if (qqq_df is not None and cur_dt in qqq_df.index) else qqq_sweep["last_px"])
            if qqq_sweep is not None
            else 0.0
        )
        inv_val = sum(
            p["shares"] * (float(bounded[p["symbol"]].loc[cur_dt, "Open"]) if cur_dt in bounded[p["symbol"]].index else p["last_px"])
            for p in positions
        ) + qqq_val_open
        total_eq = cash + inv_val
        if cands and len(positions) < max_pos:
            sec_used: dict[str, int] = {}
            for p in positions:
                sec_used[p["sector"]] = sec_used.get(p["sector"], 0) + 1
            for _, sym, scode, atr_v, atr_pct in cands:
                if len(positions) >= max_pos:
                    break
                if sec_used.get(scode, 0) >= 2:
                    continue
                row = bounded[sym].loc[cur_dt]
                prev_c = float(bounded[sym].loc[prev_dt, "Close"]) if prev_dt in bounded[sym].index else float(row["Open"])
                if is_us and prev_dt in bounded[sym].index and float(row["Open"]) > prev_c * 1.07:
                    continue
                if not is_us and _is_limit_locked(row, prev_c, "UP"):
                    continue
                fill_op = float(row["Open"]) * (1.0 + slip)
                w = 0.33 if is_wave else min(0.25, max(0.10, 0.008 / max(atr_pct, 0.01)))
                budget = min(total_eq * w, cash)
                raw_sh = budget / (fill_op * (1.0 + buy_fee))
                sh = int(raw_sh) if (is_us or odd_lot) else int(raw_sh // 1000) * 1000
                if sh <= 0:
                    continue
                cost = sh * fill_op * (1.0 + buy_fee)
                if cost > cash:
                    continue
                cash -= cost
                init_stop_mult = 2.2 if is_wave else spec.stop_atr
                positions.append(
                    {
                        "symbol": sym,
                        "sector": scode,
                        "shares": sh,
                        "entry_date": cur_dt,
                        "entry_price": fill_op,
                        "entry_cost": cost,
                        "entry_atr": atr_v,
                        "trail_stop": fill_op - init_stop_mult * atr_v,
                        "cat_stop": fill_op - 3.0 * atr_v,
                        "max_close": fill_op,
                        "hold_days": 0,
                        "last_px": float(row["Close"]),
                        "pending_sell": False,
                        "pending_reason": "",
                    }
                )
                sec_used[scode] = sec_used.get(scode, 0) + 1

        # Park 65% of remaining idle cash into TQQQ when Clean-Trend macro gate is green (strictly <= 100% cash, zero margin!)
        if qqq_sweep is None and prev_qqq_ok and qqq_df is not None and cur_dt in qqq_df.index and cash > total_eq * 0.12:
            q_op = float(qqq_df.loc[cur_dt, "Open"])
            if q_op > 0:
                fill_q = q_op * (1.0 + slip)
                q_sh = int((cash * 0.65) // fill_q)
                if q_sh > 0:
                    q_cost = q_sh * fill_q
                    cash -= q_cost
                    qqq_sweep = {
                        "symbol": sweep_sym,
                        "shares": q_sh,
                        "entry_date": cur_dt,
                        "entry_price": fill_q,
                        "entry_cost": q_cost,
                        "hold_days": 0,
                        "last_px": float(qqq_df.loc[cur_dt, "Close"]),
                    }

        # 2. Close evaluation + intraday -3.0 ATR catastrophe protection
        surv2 = []
        for pos in positions:
            sym = pos["symbol"]
            df = bounded[sym]
            if cur_dt not in df.index:
                surv2.append(pos)
                continue
            row = df.loc[cur_dt]
            pos["hold_days"] += 1
            c = float(row["Close"])
            l = float(row["Low"])
            o = float(row["Open"])
            pos["last_px"] = c
            pos["max_close"] = max(pos["max_close"], c)
            ema10 = float(feats_map[sym].loc[cur_dt, "EMA_10"])
            ema20_raw = feats_map[sym].loc[cur_dt, "EMA_20"] if "EMA_20" in feats_map[sym].columns else np.nan
            ema20 = float(ema20_raw) if pd.notna(ema20_raw) else None
            cur_atr = float(feats_map[sym].loc[cur_dt, "ATR"]) if pd.notna(feats_map[sym].loc[cur_dt, "ATR"]) else pos["entry_atr"]
            brd_val = float(breadth.reindex([cur_dt]).ffill().iloc[0]) if not breadth.empty else 1.0
            prev_c = float(df.loc[prev_dt, "Close"]) if prev_dt in df.index else o
            if not _is_limit_locked(row, prev_c, "DOWN"):
                cat_ex = o if o <= pos["cat_stop"] else (pos["cat_stop"] if l <= pos["cat_stop"] else None)
                if cat_ex is not None:
                    fill_ex = cat_ex * (1.0 - slip)
                    rev = pos["shares"] * fill_ex * (1.0 - sell_fee)
                    net = rev - pos["entry_cost"]
                    ret_pct = (rev / pos["entry_cost"] - 1.0) * 100.0 if pos["entry_cost"] > 0 else 0.0
                    cash += rev
                    trades.append(
                        {
                            "symbol": sym,
                            "name": name_map.get(sym, sym),
                            "sector": sec_map.get(sym, {}).get("name", ""),
                            "entry_date": pos["entry_date"].strftime("%Y-%m-%d"),
                            "exit_date": cur_dt.strftime("%Y-%m-%d"),
                            "entry_price": round(pos["entry_price"], 2),
                            "exit_price": round(fill_ex, 2),
                            "shares": pos["shares"],
                            "hold_days": pos["hold_days"],
                            "net_pnl": round(net, 0),
                            "return_pct": round(ret_pct, 2),
                            "exit_reason": "CATASTROPHE_3ATR",
                        }
                    )
                    continue
            if is_wave:
                be_trig, t_mult, trail_atr_u = compute_wave_trail_params(
                    is_us=is_us,
                    entry_price=pos["entry_price"],
                    entry_atr=pos["entry_atr"],
                    cur_atr=cur_atr,
                    max_price=pos["max_close"],
                    breadth=brd_val,
                )
                if (c - pos["entry_price"]) >= be_trig * pos["entry_atr"]:
                    pos["trail_stop"] = max(pos["trail_stop"], pos["entry_price"] * (1.0 + buy_fee + sell_fee + 0.002))
                if (pos["max_close"] - pos["entry_price"]) >= 2.0 * pos["entry_atr"]:
                    pos["trail_stop"] = max(pos["trail_stop"], pos["max_close"] - t_mult * trail_atr_u)
                stop_lines_by_sym.setdefault(sym, []).append({"time": cur_dt.strftime("%Y-%m-%d"), "value": round(pos["trail_stop"], 2)})
                if not pos["pending_sell"]:
                    ema20_veto = should_veto_wave_stop_by_ema20(
                        is_us=is_us,
                        entry_price=pos["entry_price"],
                        entry_atr=pos["entry_atr"],
                        max_price=pos["max_close"],
                        close_price=c,
                        ema20=ema20,
                    )
                    if c < pos["trail_stop"] and not ema20_veto:
                        pos["pending_sell"], pos["pending_reason"] = True, "CHANDELIER_WAVE"
                    elif pos["hold_days"] >= compute_wave_max_hold_days(
                        is_us=is_us, entry_price=pos["entry_price"], close_price=c, ema20=ema20
                    ):
                        pos["pending_sell"], pos["pending_reason"] = True, "TIME_EXIT"
            else:
                if (c - pos["entry_price"]) >= spec.ratchet_trigger_atr * pos["entry_atr"]:
                    pos["trail_stop"] = max(pos["trail_stop"], pos["entry_price"] * (1.0 + buy_fee + sell_fee + 0.002))
                stop_lines_by_sym.setdefault(sym, []).append({"time": cur_dt.strftime("%Y-%m-%d"), "value": round(pos["trail_stop"], 2)})
                if not pos["pending_sell"]:
                    if c < pos["trail_stop"]:
                        pos["pending_sell"], pos["pending_reason"] = True, "STOP_RATCHET"
                    elif (c - pos["entry_price"]) >= 2.0 * pos["entry_atr"]:
                        pos["pending_sell"], pos["pending_reason"] = True, "TARGET_PROFIT"
                    elif pos["hold_days"] >= 2 and c >= ema10 and c >= pos["entry_price"] * 1.016:
                        pos["pending_sell"], pos["pending_reason"] = True, "EMA10_REVERT"
                    elif pos["hold_days"] >= spec.max_hold_days:
                        pos["pending_sell"], pos["pending_reason"] = True, "TIME_EXIT"
            surv2.append(pos)
        positions = surv2

        if qqq_sweep is not None:
            qqq_sweep["hold_days"] += 1
            if qqq_df is not None and cur_dt in qqq_df.index:
                qqq_sweep["last_px"] = float(qqq_df.loc[cur_dt, "Close"])
        eod_inv = sum(p["shares"] * p["last_px"] for p in positions) + (
            qqq_sweep["shares"] * qqq_sweep["last_px"] if qqq_sweep is not None else 0.0
        )
        eq = cash + eod_inv
        cur_breadth = float(breadth.reindex([cur_dt]).ffill().iloc[0]) if not breadth.empty else 1.0
        eq_rows.append(
            {
                "date": cur_dt,
                "time": cur_dt.strftime("%Y-%m-%d"),
                "equity": round(eq, 0),
                "cash": round(cash, 0),
                "exposure": round(eod_inv / eq, 4) if eq > 0 else 0.0,
                "breadth_pct": round(cur_breadth * 100.0, 1),
            }
        )

    if return_raw:
        return {
            "eq_rows": eq_rows,
            "trades": trades,
            "positions": positions,
            "stop_lines_by_sym": stop_lines_by_sym,
        }
    chart_bounded = bounded
    chart_names = name_map
    chart_secs = sec_map
    all_open_pos = list(positions)
    if qqq_df is not None and (qqq_sweep is not None or any(t["symbol"] == sweep_sym for t in trades)):
        chart_bounded = dict(bounded)
        chart_bounded[sweep_sym] = qqq_df
        chart_names = dict(name_map)
        chart_names[sweep_sym] = sweep_name
        chart_secs = dict(sec_map)
        chart_secs[sweep_sym] = {"code": "ETF", "name": "宏觀ETF停泊"}
        if qqq_sweep is not None:
            all_open_pos.append(qqq_sweep)
    return _assemble_replay_result(
        bounded=chart_bounded,
        name_map=chart_names,
        sec_map=chart_secs,
        eq_rows=eq_rows,
        trades=trades,
        positions=all_open_pos,
        stop_lines_by_sym=stop_lines_by_sym,
        start_date=start_date,
        initial_capital=initial_capital,
        odd_lot=odd_lot,
        mode=mode,
        market=market,
        build_charts=build_charts,
    )


def _assemble_replay_result(
    *,
    bounded: dict[str, pd.DataFrame],
    name_map: dict[str, str],
    sec_map: dict[str, dict[str, str]],
    eq_rows: list[dict],
    trades: list[dict],
    positions: list[dict],
    stop_lines_by_sym: dict[str, list[dict]],
    start_date: str,
    initial_capital: float,
    odd_lot: bool,
    mode: str,
    market: str,
    build_charts: bool,
) -> dict:
    is_us = market == "us"
    start_ts = pd.Timestamp(start_date)
    eq_df = pd.DataFrame(eq_rows).set_index("date") if eq_rows else pd.DataFrame()
    tr_df = pd.DataFrame(trades)
    if not eq_df.empty:
        metrics = _compute_metrics(eq_df["equity"], tr_df, initial_capital, eq_df["exposure"])
    else:
        metrics = {
            "final_equity": round(float(initial_capital), 2),
            "total_return_pct": 0.0,
            "cagr_pct": 0.0,
            "annual_vol_pct": 0.0,
            "sharpe": 0.0,
            "sortino": 0.0,
            "calmar": 0.0,
            "max_drawdown_pct": 0.0,
            "win_rate_pct": 0.0,
            "profit_factor": 0.0,
            "total_trades": 0,
            "avg_hold_days": 0.0,
            "avg_capital_utilization_pct": 0.0,
        }
    n_tr = len(tr_df)
    wins = int((tr_df["net_pnl"] > 0).sum()) if n_tr else 0
    metrics["wilson_lb_pct"] = round(wilson_lower_bound(wins, n_tr) * 100.0, 2)
    metrics["p_value"] = round(exact_binomial_pvalue(wins, n_tr), 6) if n_tr else 1.0
    metrics["avg_exposure_pct"] = round(float(eq_df["exposure"].mean()) * 100.0, 1) if not eq_df.empty else 0.0
    metrics["initial_capital"] = float(initial_capital)
    metrics["odd_lot"] = bool(odd_lot)
    metrics["mode"] = mode
    metrics["market"] = market
    metrics["currency"] = "USD" if is_us else "NTD"
    metrics["open_count"] = len(positions)
    metrics["start_date"] = eq_rows[0]["time"] if eq_rows else start_date
    metrics["end_date"] = eq_rows[-1]["time"] if eq_rows else start_date

    stock_charts = []
    if build_charts and (trades or positions):
        chart_start = start_ts - pd.Timedelta(days=30)
        by_sym: dict[str, list[dict]] = {}
        first_seen_order: list[str] = []
        for t in trades:
            s = t["symbol"]
            if s not in by_sym:
                by_sym[s] = []
                first_seen_order.append(s)
            by_sym[s].append(t)
        for p in positions:
            s = p["symbol"]
            if s not in by_sym:
                by_sym[s] = []
                first_seen_order.append(s)

        for s in first_seen_order:
            df_s = bounded[s].loc[bounded[s].index >= chart_start]
            candles = [
                {
                    "time": idx.strftime("%Y-%m-%d"),
                    "open": round(float(r["Open"]), 2),
                    "high": round(float(r["High"]), 2),
                    "low": round(float(r["Low"]), 2),
                    "close": round(float(r["Close"]), 2),
                    "volume": float(r["Volume"]),
                }
                for idx, r in df_s.iterrows()
            ]
            markers = []
            sym_trades = by_sym[s]
            for t in sym_trades:
                markers.append(
                    {
                        "time": t["entry_date"],
                        "position": "belowBar",
                        "color": "#ef5350",
                        "shape": "arrowUp",
                        "text": f"買 {t['entry_price']:.1f}",
                    }
                )
                markers.append(
                    {
                        "time": t["exit_date"],
                        "position": "aboveBar",
                        "color": "#26a69a" if t["net_pnl"] >= 0 else "#ffa726",
                        "shape": "arrowDown",
                        "text": f"賣 {t['exit_price']:.1f} ({t['return_pct']:+.1f}%)",
                    }
                )
            for p in positions:
                if p["symbol"] == s:
                    markers.append(
                        {
                            "time": p["entry_date"].strftime("%Y-%m-%d"),
                            "position": "belowBar",
                            "color": "#ef5350",
                            "shape": "arrowUp",
                            "text": f"持有買 {p['entry_price']:.1f}",
                        }
                    )
            markers.sort(key=lambda m: m["time"])
            net_sum = sum(float(t["net_pnl"]) for t in sym_trades)
            win_cnt = sum(1 for t in sym_trades if t["net_pnl"] > 0)
            stock_charts.append(
                {
                    "symbol": s,
                    "name": name_map.get(s, s),
                    "sector": sec_map.get(s, {}).get("name", ""),
                    "trade_count": len(sym_trades),
                    "win_count": win_cnt,
                    "net_pnl": round(net_sum, 0),
                    "candles": candles,
                    "markers": markers,
                    "stop_line": stop_lines_by_sym.get(s, []),
                    "trades": sym_trades,
                }
            )

    return {
        "metrics": metrics,
        "equity_curve": [{"time": r["time"], "equity": r["equity"], "exposure_pct": round(r["exposure"] * 100.0, 1), "breadth_pct": r["breadth_pct"]} for r in eq_rows],
        "trades": trades,
        "open_positions": [
            {
                "symbol": p["symbol"],
                "name": name_map.get(p["symbol"], p["symbol"]),
                "entry_date": p["entry_date"].strftime("%Y-%m-%d"),
                "entry_price": round(p["entry_price"], 2),
                "last_price": round(p["last_px"], 2),
                "shares": p["shares"],
            }
            for p in positions
        ],
        "stock_charts": stock_charts,
    }


def _run_protected_mom_core(
    bounded: dict[str, pd.DataFrame],
    breadth: pd.Series,
    spy_gate: pd.Series,
    name_map: dict[str, str],
    sec_map: dict[str, dict[str, str]],
    start_date: str,
    initial_capital: float,
    market: str = "us",
    stop_atr: float = 3.0,
) -> dict:
    """Strictly causal 25% Biweekly Protected Long Momentum sleeve (100% long-only, unlevered)."""
    is_us = market == "us"
    buy_fee = 0.0 if is_us else 0.001425 * CONSERVATIVE_COSTS["fee_discount"]
    sell_fee = 0.0 if is_us else buy_fee + CONSERVATIVE_COSTS["tax_rate"]
    slip = (5.0 if is_us else CONSERVATIVE_COSTS["slippage_bps"]) / 10_000.0

    start_ts = pd.Timestamp(start_date)
    warmup_ts = start_ts - pd.Timedelta(days=15)
    all_dates = [d for d in sorted(set().union(*(df.index for df in bounded.values()))) if d >= warmup_ts]

    cash = float(initial_capital)
    positions: dict[str, dict] = {}
    trades: list[dict] = []
    eq_rows: list[dict] = []
    stop_lines_by_sym: dict[str, list[dict]] = {}
    tradable_day = 0

    for i in range(1, len(all_dates)):
        prev_dt, cur_dt = all_dates[i - 1], all_dates[i]
        if cur_dt < start_ts:
            continue

        # 1. Execute queued close-triggered exits at cur_dt Open
        for sym in list(positions.keys()):
            pos = positions[sym]
            if pos.get("exit_next") and cur_dt in bounded[sym].index:
                row = bounded[sym].loc[cur_dt]
                fill_ex = float(row["Open"]) * (1.0 - slip)
                rev = pos["shares"] * fill_ex * (1.0 - sell_fee)
                net = rev - pos["entry_cost"]
                ret_pct = (rev / pos["entry_cost"] - 1.0) * 100.0 if pos["entry_cost"] > 0 else 0.0
                cash += rev
                trades.append(
                    {
                        "symbol": sym,
                        "name": name_map.get(sym, sym),
                        "sector": sec_map.get(sym, {}).get("name", ""),
                        "sleeve": "長線動能25%",
                        "entry_date": pos["entry_date"].strftime("%Y-%m-%d"),
                        "exit_date": cur_dt.strftime("%Y-%m-%d"),
                        "entry_price": round(pos["entry_price"], 2),
                        "exit_price": round(fill_ex, 2),
                        "shares": pos["shares"],
                        "hold_days": pos["hold_days"],
                        "net_pnl": round(net, 0),
                        "return_pct": round(ret_pct, 2),
                        "exit_reason": pos.get("exit_reason", "MOM_3ATR_TRAIL"),
                    }
                )
                del positions[sym]

        # 2. Biweekly rebalance every 10 trading days using strictly causal prev_dt signals
        if tradable_day % 10 == 0:
            pb = float(breadth.reindex([prev_dt]).ffill().iloc[0]) if not breadth.empty else 0.5
            spy_ok = bool(spy_gate.reindex([prev_dt]).ffill().iloc[0]) if not spy_gate.empty else True
            targets_info = rank_protected_momentum_candidates(bounded, prev_dt, breadth_val=pb, spy_ok=spy_ok, top_k=3)
            target_syms = [t["symbol"] for t in targets_info]
            atr_map = {t["symbol"]: t["atr"] for t in targets_info}

            for sym in list(positions.keys()):
                if sym not in target_syms and cur_dt in bounded[sym].index:
                    pos = positions.pop(sym)
                    fill_ex = float(bounded[sym].loc[cur_dt, "Open"]) * (1.0 - slip)
                    rev = pos["shares"] * fill_ex * (1.0 - sell_fee)
                    net = rev - pos["entry_cost"]
                    ret_pct = (rev / pos["entry_cost"] - 1.0) * 100.0 if pos["entry_cost"] > 0 else 0.0
                    cash += rev
                    trades.append(
                        {
                            "symbol": sym,
                            "name": name_map.get(sym, sym),
                            "sector": sec_map.get(sym, {}).get("name", ""),
                            "sleeve": "長線動能25%",
                            "entry_date": pos["entry_date"].strftime("%Y-%m-%d"),
                            "exit_date": cur_dt.strftime("%Y-%m-%d"),
                            "entry_price": round(pos["entry_price"], 2),
                            "exit_price": round(fill_ex, 2),
                            "shares": pos["shares"],
                            "hold_days": pos["hold_days"],
                            "net_pnl": round(net, 0),
                            "return_pct": round(ret_pct, 2),
                            "exit_reason": "MOM_BIWEEKLY_ROTATE",
                        }
                    )

            eq_open = cash + sum(
                p["shares"] * (float(bounded[s].loc[cur_dt, "Open"]) if cur_dt in bounded[s].index else p["last_px"])
                for s, p in positions.items()
            )
            for sym in target_syms:
                if len(positions) >= 3:
                    break
                if sym in positions or cur_dt not in bounded[sym].index:
                    continue
                fill_p = float(bounded[sym].loc[cur_dt, "Open"]) * (1.0 + slip)
                if fill_p <= 0:
                    continue
                atr_v = float(atr_map.get(sym) or fill_p * 0.03)
                sh = int(min(eq_open * 0.33, cash) // (fill_p * (1.0 + buy_fee)))
                if sh <= 0:
                    continue
                cost = sh * fill_p * (1.0 + buy_fee)
                if cost > cash:
                    continue
                cash -= cost
                positions[sym] = {
                    "symbol": sym,
                    "entry_date": cur_dt,
                    "entry_price": fill_p,
                    "entry_cost": cost,
                    "shares": sh,
                    "entry_atr": atr_v,
                    "trail_stop": fill_p - stop_atr * atr_v,
                    "max_close": fill_p,
                    "last_px": fill_p,
                    "hold_days": 0,
                    "exit_next": False,
                    "exit_reason": "MOM_3ATR_TRAIL",
                }

        # 3. End-of-day mark-to-market & 3.0 ATR trailing stop update
        eod_inv = 0.0
        for sym, pos in positions.items():
            if cur_dt not in bounded[sym].index:
                eod_inv += pos["shares"] * pos["last_px"]
                continue
            cp = float(bounded[sym].loc[cur_dt, "Close"])
            pos["hold_days"] += 1
            pos["last_px"] = cp
            pos["max_close"] = max(pos["max_close"], cp)
            pos["trail_stop"] = max(pos["trail_stop"], pos["max_close"] - stop_atr * pos["entry_atr"])
            stop_lines_by_sym.setdefault(sym, []).append({"time": cur_dt.strftime("%Y-%m-%d"), "value": round(pos["trail_stop"], 2)})
            if cp < pos["trail_stop"]:
                pos["exit_next"] = True
                pos["exit_reason"] = "MOM_3ATR_TRAIL"
            eod_inv += pos["shares"] * cp

        eq = cash + eod_inv
        cur_b = float(breadth.reindex([cur_dt]).ffill().iloc[0]) if not breadth.empty else 1.0
        eq_rows.append(
            {
                "date": cur_dt,
                "time": cur_dt.strftime("%Y-%m-%d"),
                "equity": eq,
                "cash": cash,
                "inv": eod_inv,
                "exposure": (eod_inv / eq) if eq > 0 else 0.0,
                "breadth_pct": round(cur_b * 100.0, 1),
            }
        )
        tradable_day += 1

    return {
        "eq_rows": eq_rows,
        "trades": trades,
        "positions": list(positions.values()),
        "stop_lines_by_sym": stop_lines_by_sym,
    }


def _run_tw_medquant_core(
    bounded: dict[str, pd.DataFrame],
    feats_map: dict[str, pd.DataFrame],
    breadth: pd.Series,
    name_map: dict[str, str],
    sec_map: dict[str, dict[str, str]],
    start_date: str,
    initial_capital: float,
    odd_lot: bool = True,
    max_slots: int = 3,
    trail_mult: float = 2.5,
    breadth_exit: float = 0.40,
    max_hold: int = 28,
    sleeve_label: str = "中線量化50%",
) -> dict:
    """Strictly causal TW MedQuant_B40Exit sleeve (100% 1x cash equities, T close -> T+1 open)."""
    buy_fee = 0.001425 * CONSERVATIVE_COSTS["fee_discount"]
    sell_fee = buy_fee + CONSERVATIVE_COSTS["tax_rate"]
    slip = CONSERVATIVE_COSTS["slippage_bps"] / 10_000.0

    start_ts = pd.Timestamp(start_date)
    warmup_ts = start_ts - pd.Timedelta(days=15)
    all_dates = [d for d in sorted(set().union(*(df.index for df in bounded.values()))) if d >= warmup_ts]

    cash = float(initial_capital)
    positions: list[dict] = []
    trades: list[dict] = []
    eq_rows: list[dict] = []
    stop_lines_by_sym: dict[str, list[dict]] = {}
    slot_frac = 0.99 / max_slots

    for i in range(1, len(all_dates)):
        prev_dt, cur_dt = all_dates[i - 1], all_dates[i]
        if cur_dt < start_ts:
            continue

        # 1a. Execute queued close-triggered exits at cur_dt Open (respect limit-down locks)
        surv = []
        for pos in positions:
            sym = pos["symbol"]
            df = bounded[sym]
            if cur_dt not in df.index:
                surv.append(pos)
                continue
            row = df.loc[cur_dt]
            prev_c = float(df.loc[prev_dt, "Close"]) if prev_dt in df.index else float(row["Open"])
            if pos.get("pending_sell") and not _is_limit_locked(row, prev_c, "DOWN"):
                fill_ex = float(row["Open"]) * (1.0 - slip)
                rev = pos["shares"] * fill_ex * (1.0 - sell_fee)
                net = rev - pos["entry_cost"]
                ret_pct = (rev / pos["entry_cost"] - 1.0) * 100.0 if pos["entry_cost"] > 0 else 0.0
                cash += rev
                trades.append(
                    {
                        "symbol": sym,
                        "name": name_map.get(sym, sym),
                        "sector": sec_map.get(sym, {}).get("name", ""),
                        "sleeve": sleeve_label,
                        "entry_date": pos["entry_date"].strftime("%Y-%m-%d"),
                        "exit_date": cur_dt.strftime("%Y-%m-%d"),
                        "entry_price": round(pos["entry_price"], 2),
                        "exit_price": round(fill_ex, 2),
                        "shares": pos["shares"],
                        "hold_days": pos["hold_days"],
                        "net_pnl": round(net, 0),
                        "return_pct": round(ret_pct, 2),
                        "exit_reason": pos["pending_reason"],
                    }
                )
                continue
            surv.append(pos)
        positions = surv

        # 1b. Entries at cur_dt Open from strictly causal prev_dt signals
        prev_b = float(breadth.reindex([prev_dt]).ffill().iloc[0]) if not breadth.empty else 0.5
        inv_val = sum(
            p["shares"] * (float(bounded[p["symbol"]].loc[cur_dt, "Open"]) if cur_dt in bounded[p["symbol"]].index else p["last_px"])
            for p in positions
        )
        total_eq = cash + inv_val
        if len(positions) < max_slots and prev_b >= 0.40:
            held = {p["symbol"] for p in positions}
            cands = []
            for sym, f in feats_map.items():
                if sym in held or prev_dt not in f.index or cur_dt not in bounded[sym].index:
                    continue
                fp = f.loc[prev_dt]
                if not passes_tw_medquant_entry(fp):
                    continue
                cands.append((score_tw_medquant_candidate(fp), sym, float(fp["ATR"])))
            cands.sort(key=lambda x: x[0], reverse=True)
            for _, sym, atr_v in cands[:8]:
                if len(positions) >= max_slots:
                    break
                row = bounded[sym].loc[cur_dt]
                prev_c = float(bounded[sym].loc[prev_dt, "Close"]) if prev_dt in bounded[sym].index else float(row["Open"])
                if _is_limit_locked(row, prev_c, "UP"):
                    continue
                fill_op = float(row["Open"]) * (1.0 + slip)
                if fill_op <= 0:
                    continue
                budget = min(total_eq * slot_frac, cash)
                raw_sh = budget / (fill_op * (1.0 + buy_fee))
                sh = int(raw_sh) if odd_lot else int(raw_sh // 1000) * 1000
                if sh <= 0:
                    continue
                cost = sh * fill_op * (1.0 + buy_fee)
                if cost > cash:
                    continue
                cash -= cost
                positions.append(
                    {
                        "symbol": sym,
                        "sleeve": sleeve_label,
                        "shares": sh,
                        "entry_date": cur_dt,
                        "entry_price": fill_op,
                        "entry_cost": cost,
                        "entry_atr": atr_v,
                        "trail_stop": fill_op - trail_mult * atr_v,
                        "cat_stop": fill_op - 3.0 * atr_v,
                        "max_close": fill_op,
                        "hold_days": 0,
                        "last_px": float(row["Close"]),
                        "pending_sell": False,
                        "pending_reason": "",
                    }
                )

        # 2. EOD evaluation + 1.0 ATR breakeven + 2.5 ATR trail + B40Exit + 28d time cap
        cur_b = float(breadth.reindex([cur_dt]).ffill().iloc[0]) if not breadth.empty else 0.5
        surv2 = []
        for pos in positions:
            sym = pos["symbol"]
            df = bounded[sym]
            if cur_dt not in df.index:
                surv2.append(pos)
                continue
            row = df.loc[cur_dt]
            pos["hold_days"] += 1
            c = float(row["Close"])
            l = float(row["Low"])
            o = float(row["Open"])
            pos["last_px"] = c
            pos["max_close"] = max(pos["max_close"], c)
            cur_atr_raw = feats_map[sym].loc[cur_dt, "ATR"] if cur_dt in feats_map[sym].index else np.nan
            cur_atr = float(cur_atr_raw) if pd.notna(cur_atr_raw) and float(cur_atr_raw) > 0 else pos["entry_atr"]
            prev_c = float(df.loc[prev_dt, "Close"]) if prev_dt in df.index else o

            if not _is_limit_locked(row, prev_c, "DOWN"):
                cat_ex = o if o <= pos["cat_stop"] else (pos["cat_stop"] if l <= pos["cat_stop"] else None)
                if cat_ex is not None:
                    fill_ex = cat_ex * (1.0 - slip)
                    rev = pos["shares"] * fill_ex * (1.0 - sell_fee)
                    net = rev - pos["entry_cost"]
                    ret_pct = (rev / pos["entry_cost"] - 1.0) * 100.0 if pos["entry_cost"] > 0 else 0.0
                    cash += rev
                    trades.append(
                        {
                            "symbol": sym,
                            "name": name_map.get(sym, sym),
                            "sector": sec_map.get(sym, {}).get("name", ""),
                            "sleeve": sleeve_label,
                            "entry_date": pos["entry_date"].strftime("%Y-%m-%d"),
                            "exit_date": cur_dt.strftime("%Y-%m-%d"),
                            "entry_price": round(pos["entry_price"], 2),
                            "exit_price": round(fill_ex, 2),
                            "shares": pos["shares"],
                            "hold_days": pos["hold_days"],
                            "net_pnl": round(net, 0),
                            "return_pct": round(ret_pct, 2),
                            "exit_reason": "CATASTROPHE_3ATR",
                        }
                    )
                    continue

            if (c - pos["entry_price"]) >= 1.0 * pos["entry_atr"]:
                pos["trail_stop"] = max(pos["trail_stop"], pos["entry_price"] * (1.0 + buy_fee + sell_fee + 0.002))
            pos["trail_stop"] = max(pos["trail_stop"], pos["max_close"] - trail_mult * cur_atr)
            stop_lines_by_sym.setdefault(sym, []).append({"time": cur_dt.strftime("%Y-%m-%d"), "value": round(pos["trail_stop"], 2)})
            if not pos["pending_sell"]:
                if cur_b < breadth_exit:
                    pos["pending_sell"], pos["pending_reason"] = True, "MED_BREADTH_40"
                elif c < pos["trail_stop"]:
                    pos["pending_sell"], pos["pending_reason"] = True, "MED_25ATR_TRAIL"
                elif pos["hold_days"] >= max_hold:
                    pos["pending_sell"], pos["pending_reason"] = True, "MED_TIME_EXIT"
            surv2.append(pos)
        positions = surv2

        eod_inv = sum(p["shares"] * p["last_px"] for p in positions)
        eq = cash + eod_inv
        eq_rows.append(
            {
                "date": cur_dt,
                "time": cur_dt.strftime("%Y-%m-%d"),
                "equity": eq,
                "cash": cash,
                "inv": eod_inv,
                "exposure": (eod_inv / eq) if eq > 0 else 0.0,
                "breadth_pct": round(cur_b * 100.0, 1),
            }
        )

    return {
        "eq_rows": eq_rows,
        "trades": trades,
        "positions": positions,
        "stop_lines_by_sym": stop_lines_by_sym,
    }


def _run_dual_engine_replay_sim(
    bounded: dict[str, pd.DataFrame],
    feats_map: dict[str, pd.DataFrame],
    breadth: pd.Series,
    spy_gate: pd.Series,
    name_map: dict[str, str],
    sec_map: dict[str, dict[str, str]],
    start_date: str = "2026-01-01",
    initial_capital: float = 100_000.0,
    odd_lot: bool = True,
    build_charts: bool = True,
    market: str = "us",
) -> dict:
    """Market-specific 1x long-only Dual Engine: TW=50% Wave+50% MedQuant_B40Exit, US=75% Wave+25% Protected MOM."""
    is_us = market == "us"
    wave_weight = 0.75 if is_us else 0.50
    alt_weight = 1.0 - wave_weight

    res_w = _run_replay_sim(
        bounded,
        feats_map,
        breadth,
        name_map,
        sec_map,
        start_date=start_date,
        initial_capital=float(initial_capital) * wave_weight,
        odd_lot=odd_lot,
        mode="wave_compound",
        build_charts=False,
        market=market,
        return_raw=True,
    )
    if is_us:
        res_m = _run_protected_mom_core(
            bounded,
            breadth,
            spy_gate,
            name_map,
            sec_map,
            start_date=start_date,
            initial_capital=float(initial_capital) * alt_weight,
            market=market,
        )
    else:
        res_m = _run_tw_medquant_core(
            bounded,
            feats_map,
            breadth,
            name_map,
            sec_map,
            start_date=start_date,
            initial_capital=float(initial_capital) * alt_weight,
            odd_lot=odd_lot,
        )
    m_by_date = {r["date"]: r for r in res_m["eq_rows"]}
    merged_eq: list[dict] = []
    for rw in res_w["eq_rows"]:
        dt = rw["date"]
        rm = m_by_date.get(dt)
        w_eq = float(rw["equity"])
        w_cash = float(rw["cash"])
        w_inv = w_eq - w_cash
        m_eq = float(rm["equity"]) if rm else float(initial_capital) * alt_weight
        m_cash = float(rm["cash"]) if rm else float(initial_capital) * alt_weight
        m_inv = float(rm["inv"]) if rm else 0.0
        tot_eq = w_eq + m_eq
        tot_inv = w_inv + m_inv
        merged_eq.append(
            {
                "date": dt,
                "time": rw["time"],
                "equity": round(tot_eq, 0),
                "cash": round(w_cash + m_cash, 0),
                "exposure": round(tot_inv / tot_eq, 4) if tot_eq > 0 else 0.0,
                "breadth_pct": rw["breadth_pct"],
            }
        )

    merged_trades = sorted([*res_w["trades"], *res_m["trades"]], key=lambda t: (t["exit_date"], t["entry_date"]))
    merged_pos = [*res_w["positions"], *res_m["positions"]]
    merged_stops = dict(res_w["stop_lines_by_sym"])
    for sym, pts in res_m["stop_lines_by_sym"].items():
        if sym not in merged_stops:
            merged_stops[sym] = pts
        else:
            seen = {p["time"]: p for p in merged_stops[sym]}
            for pt in pts:
                seen[pt["time"]] = pt
            merged_stops[sym] = sorted(seen.values(), key=lambda x: x["time"])

    return _assemble_replay_result(
        bounded=bounded,
        name_map=name_map,
        sec_map=sec_map,
        eq_rows=merged_eq,
        trades=merged_trades,
        positions=merged_pos,
        stop_lines_by_sym=merged_stops,
        start_date=start_date,
        initial_capital=initial_capital,
        odd_lot=odd_lot,
        mode="dual_engine",
        market=market,
        build_charts=build_charts,
    )


def _run_tw_breakout_b5_core(
    bounded: dict[str, pd.DataFrame],
    feats_map: dict[str, pd.DataFrame],
    breadth: pd.Series,
    name_map: dict[str, str],
    sec_map: dict[str, dict[str, str]],
    start_date: str,
    initial_capital: float,
    odd_lot: bool = True,
    max_slots: int = 3,
    breadth_min: float = 0.55,
    breadth_exit: float = 0.40,
    max_open_gap: float = 1.07,
    max_hold: int = 60,
    sox_early_b5: Optional[pd.Series] = None,
    sleeve_label: str = "突破起爆50%",
) -> dict:
    """Strictly causal TW B5_Brd55 Parabolic Breakout sleeve (exp-025 TW-2E3: 3-slot + US ^SOX lead-lag 45% early trigger)."""
    buy_fee = 0.001425 * CONSERVATIVE_COSTS["fee_discount"]
    sell_fee = buy_fee + CONSERVATIVE_COSTS["tax_rate"]
    slip = CONSERVATIVE_COSTS["slippage_bps"] / 10_000.0

    start_ts = pd.Timestamp(start_date)
    warmup_ts = start_ts - pd.Timedelta(days=15)
    all_dates = [d for d in sorted(set().union(*(df.index for df in bounded.values()))) if d >= warmup_ts]

    cash = float(initial_capital)
    positions: list[dict] = []
    trades: list[dict] = []
    eq_rows: list[dict] = []
    stop_lines_by_sym: dict[str, list[dict]] = {}
    slot_frac = 0.99 / max_slots

    for i in range(1, len(all_dates)):
        prev_dt, cur_dt = all_dates[i - 1], all_dates[i]
        if cur_dt < start_ts:
            continue

        # 1a. Queued close-triggered exits at cur_dt Open (skip limit-down lock)
        surv = []
        for pos in positions:
            sym = pos["symbol"]
            df = bounded[sym]
            if cur_dt not in df.index:
                surv.append(pos)
                continue
            row = df.loc[cur_dt]
            prev_c = float(df.loc[prev_dt, "Close"]) if prev_dt in df.index else float(row["Open"])
            if pos.get("pending_sell") and not _is_limit_locked(row, prev_c, "DOWN"):
                fill_ex = float(row["Open"]) * (1.0 - slip)
                rev = pos["shares"] * fill_ex * (1.0 - sell_fee)
                net = rev - pos["entry_cost"]
                ret_pct = (rev / pos["entry_cost"] - 1.0) * 100.0 if pos["entry_cost"] > 0 else 0.0
                cash += rev
                trades.append(
                    {
                        "symbol": sym,
                        "name": name_map.get(sym, sym),
                        "sector": sec_map.get(sym, {}).get("name", ""),
                        "sleeve": sleeve_label,
                        "entry_date": pos["entry_date"].strftime("%Y-%m-%d"),
                        "exit_date": cur_dt.strftime("%Y-%m-%d"),
                        "entry_price": round(pos["entry_price"], 2),
                        "exit_price": round(fill_ex, 2),
                        "shares": pos["shares"],
                        "hold_days": pos["hold_days"],
                        "net_pnl": round(net, 0),
                        "return_pct": round(ret_pct, 2),
                        "exit_reason": pos["pending_reason"],
                    }
                )
                continue
            surv.append(pos)
        positions = surv

        # 1b. Entries at cur_dt Open from strictly causal prev_dt B5 breakout signals (+ US ^SOX early 45% trigger)
        prev_b = float(breadth.reindex([prev_dt]).ffill().iloc[0]) if not breadth.empty else 0.5
        sox_boost = bool(sox_early_b5.loc[prev_dt]) if (sox_early_b5 is not None and prev_dt in sox_early_b5.index) else False
        eff_brd_min = 0.45 if sox_boost else breadth_min
        inv_val = sum(
            p["shares"] * (float(bounded[p["symbol"]].loc[cur_dt, "Open"]) if cur_dt in bounded[p["symbol"]].index else p["last_px"])
            for p in positions
        )
        total_eq = cash + inv_val
        if len(positions) < max_slots and prev_b >= eff_brd_min:
            held = {p["symbol"] for p in positions}
            cands = []
            for sym, f in feats_map.items():
                if sym in held or prev_dt not in f.index or cur_dt not in bounded[sym].index:
                    continue
                fp = f.loc[prev_dt]
                if not passes_tw_breakout_b5_entry(fp):
                    continue
                cands.append((score_tw_breakout_b5_candidate(fp), sym, float(fp["ATR"]), float(fp["Close"])))
            cands.sort(key=lambda x: x[0], reverse=True)
            for _, sym, atr_v, pc in cands[:8]:
                if len(positions) >= max_slots:
                    break
                row = bounded[sym].loc[cur_dt]
                prev_c = float(bounded[sym].loc[prev_dt, "Close"]) if prev_dt in bounded[sym].index else pc
                if _is_limit_locked(row, prev_c, "UP"):
                    continue
                if prev_c > 0 and float(row["Open"]) > prev_c * max_open_gap:
                    continue
                fill_op = float(row["Open"]) * (1.0 + slip)
                if fill_op <= 0:
                    continue
                budget = min(total_eq * slot_frac, cash)
                raw_sh = budget / (fill_op * (1.0 + buy_fee))
                sh = int(raw_sh) if odd_lot else int(raw_sh // 1000) * 1000
                if sh <= 0:
                    continue
                cost = sh * fill_op * (1.0 + buy_fee)
                if cost > cash:
                    continue
                cash -= cost
                positions.append(
                    {
                        "symbol": sym,
                        "sleeve": sleeve_label,
                        "shares": sh,
                        "entry_date": cur_dt,
                        "entry_price": fill_op,
                        "entry_cost": cost,
                        "entry_atr": atr_v,
                        "trail_stop": fill_op - 2.2 * atr_v,
                        "cat_stop": fill_op - 3.0 * atr_v,
                        "max_close": fill_op,
                        "hold_days": 0,
                        "last_px": float(row["Close"]),
                        "pending_sell": False,
                        "pending_reason": "",
                    }
                )

        # 2. EOD evaluation: 1.5 ATR BE + 3.0 ATR trail (at >=2.5 ATR) + EMA20 veto (at >=2.0 ATR) + B40Exit
        cur_b = float(breadth.reindex([cur_dt]).ffill().iloc[0]) if not breadth.empty else 0.5
        surv2 = []
        for pos in positions:
            sym = pos["symbol"]
            df = bounded[sym]
            if cur_dt not in df.index:
                surv2.append(pos)
                continue
            row = df.loc[cur_dt]
            pos["hold_days"] += 1
            c = float(row["Close"])
            l = float(row["Low"])
            o = float(row["Open"])
            pos["last_px"] = c
            pos["max_close"] = max(pos["max_close"], c)
            cur_atr_raw = feats_map[sym].loc[cur_dt, "ATR"] if cur_dt in feats_map[sym].index else np.nan
            cur_atr = float(cur_atr_raw) if pd.notna(cur_atr_raw) and float(cur_atr_raw) > 0 else pos["entry_atr"]
            ema20_raw = feats_map[sym].loc[cur_dt, "EMA_20"] if (cur_dt in feats_map[sym].index and "EMA_20" in feats_map[sym].columns) else np.nan
            ema20 = float(ema20_raw) if pd.notna(ema20_raw) else None
            prev_c = float(df.loc[prev_dt, "Close"]) if prev_dt in df.index else o

            if not _is_limit_locked(row, prev_c, "DOWN"):
                cat_ex = o if o <= pos["cat_stop"] else (pos["cat_stop"] if l <= pos["cat_stop"] else None)
                if cat_ex is not None:
                    fill_ex = cat_ex * (1.0 - slip)
                    rev = pos["shares"] * fill_ex * (1.0 - sell_fee)
                    net = rev - pos["entry_cost"]
                    ret_pct = (rev / pos["entry_cost"] - 1.0) * 100.0 if pos["entry_cost"] > 0 else 0.0
                    cash += rev
                    trades.append(
                        {
                            "symbol": sym,
                            "name": name_map.get(sym, sym),
                            "sector": sec_map.get(sym, {}).get("name", ""),
                            "sleeve": sleeve_label,
                            "entry_date": pos["entry_date"].strftime("%Y-%m-%d"),
                            "exit_date": cur_dt.strftime("%Y-%m-%d"),
                            "entry_price": round(pos["entry_price"], 2),
                            "exit_price": round(fill_ex, 2),
                            "shares": pos["shares"],
                            "hold_days": pos["hold_days"],
                            "net_pnl": round(net, 0),
                            "return_pct": round(ret_pct, 2),
                            "exit_reason": "CATASTROPHE_3ATR",
                        }
                    )
                    continue

            gain_atr = (pos["max_close"] - pos["entry_price"]) / pos["entry_atr"]
            if (c - pos["entry_price"]) >= 1.5 * pos["entry_atr"]:
                pos["trail_stop"] = max(pos["trail_stop"], pos["entry_price"] * (1.0 + buy_fee + sell_fee + 0.002))
            if gain_atr >= 2.5:
                pos["trail_stop"] = max(pos["trail_stop"], pos["max_close"] - 3.0 * cur_atr)
            stop_lines_by_sym.setdefault(sym, []).append({"time": cur_dt.strftime("%Y-%m-%d"), "value": round(pos["trail_stop"], 2)})
            veto = (ema20 is not None) and (gain_atr >= 2.0) and (c >= ema20)
            if not pos["pending_sell"]:
                if cur_b < breadth_exit:
                    pos["pending_sell"], pos["pending_reason"] = True, "BO_BREADTH_40"
                elif c < pos["trail_stop"] and not veto:
                    pos["pending_sell"], pos["pending_reason"] = True, "BO_3ATR_TRAIL"
                elif pos["hold_days"] >= max_hold:
                    pos["pending_sell"], pos["pending_reason"] = True, "TIME_EXIT"
            surv2.append(pos)
        positions = surv2

        eod_inv = sum(p["shares"] * p["last_px"] for p in positions)
        eq = cash + eod_inv
        eq_rows.append(
            {
                "date": cur_dt,
                "time": cur_dt.strftime("%Y-%m-%d"),
                "equity": eq,
                "cash": cash,
                "inv": eod_inv,
                "exposure": (eod_inv / eq) if eq > 0 else 0.0,
                "breadth_pct": round(cur_b * 100.0, 1),
            }
        )

    return {
        "eq_rows": eq_rows,
        "trades": trades,
        "positions": positions,
        "stop_lines_by_sym": stop_lines_by_sym,
    }


def _run_tri_engine_replay_sim(
    bounded: dict[str, pd.DataFrame],
    feats_map: dict[str, pd.DataFrame],
    breadth: pd.Series,
    name_map: dict[str, str],
    sec_map: dict[str, dict[str, str]],
    start_date: str = "2026-01-01",
    initial_capital: float = 100_000.0,
    odd_lot: bool = True,
    build_charts: bool = True,
) -> dict:
    """TW 100% 1x Cash Dual-Core Champion (exp-025 TW-2E3): 50% MedQuant_Bias45_ATR2.5(3S) + 50% B5_Brd55(3S) + US ^SOX Lead-Lag Early B5."""
    cap = float(initial_capital)
    sox_early_b5: Optional[pd.Series] = None
    try:
        all_tw_dates = sorted(set().union(*(df.index for df in bounded.values())))
        if all_tw_dates:
            sox_early_b5 = compute_tw_sox_early_b5_series(pd.DatetimeIndex(all_tw_dates))
    except Exception:
        sox_early_b5 = None
    res_m = _run_tw_medquant_core(
        bounded,
        feats_map,
        breadth,
        name_map,
        sec_map,
        start_date=start_date,
        initial_capital=cap * 0.50,
        odd_lot=odd_lot,
        max_slots=3,
        sleeve_label="中線量化50%",
    )
    res_b = _run_tw_breakout_b5_core(
        bounded,
        feats_map,
        breadth,
        name_map,
        sec_map,
        start_date=start_date,
        initial_capital=cap * 0.50,
        odd_lot=odd_lot,
        max_slots=3,
        sox_early_b5=sox_early_b5,
        sleeve_label="突破起爆50%",
    )
    b_by_date = {r["date"]: r for r in res_b["eq_rows"]}
    merged_eq: list[dict] = []
    for rm in res_m["eq_rows"]:
        dt = rm["date"]
        rb = b_by_date.get(dt)
        m_eq, m_cash, m_inv = float(rm["equity"]), float(rm["cash"]), float(rm["inv"])
        b_eq = float(rb["equity"]) if rb else cap * 0.50
        b_cash = float(rb["cash"]) if rb else cap * 0.50
        b_inv = float(rb["inv"]) if rb else 0.0
        tot_eq = m_eq + b_eq
        tot_inv = m_inv + b_inv
        merged_eq.append(
            {
                "date": dt,
                "time": rm["time"],
                "equity": round(tot_eq, 0),
                "cash": round(m_cash + b_cash, 0),
                "exposure": round(tot_inv / tot_eq, 4) if tot_eq > 0 else 0.0,
                "breadth_pct": rm["breadth_pct"],
            }
        )

    merged_trades = sorted(
        [*res_m["trades"], *res_b["trades"]],
        key=lambda t: (t["exit_date"], t["entry_date"]),
    )
    merged_pos = [*res_m["positions"], *res_b["positions"]]
    merged_stops = dict(res_m["stop_lines_by_sym"])
    for sym, pts in res_b["stop_lines_by_sym"].items():
        if sym not in merged_stops:
            merged_stops[sym] = pts
        else:
            seen = {p["time"]: p for p in merged_stops[sym]}
            for pt in pts:
                seen[pt["time"]] = pt
            merged_stops[sym] = sorted(seen.values(), key=lambda x: x["time"])

    return _assemble_replay_result(
        bounded=bounded,
        name_map=name_map,
        sec_map=sec_map,
        eq_rows=merged_eq,
        trades=merged_trades,
        positions=merged_pos,
        stop_lines_by_sym=merged_stops,
        start_date=start_date,
        initial_capital=initial_capital,
        odd_lot=odd_lot,
        mode="tri_engine",
        market="tw",
        build_charts=build_charts,
    )


def run_causal_2026_replay(
    initial_capital: float = 100_000.0,
    odd_lot: bool = True,
    start_date: str = "2026-01-01",
    top_n: int = 220,
    mode: Optional[str] = None,
    market: str = "tw",
) -> dict:
    """Run strictly causal YTD replay from 2026-01-01 with full per-stock entry/exit chart data."""
    mkt = "us" if str(market).lower() == "us" else "tw"
    valid_modes = ("dual_engine", "wave_compound", "defensive_short") if mkt == "us" else ("tri_engine", "dual_engine", "wave_compound", "defensive_short")
    if mode not in valid_modes:
        mode = "wave_compound" if mkt == "us" else "tri_engine"
    universe, bounded, sec_map = _load_replay_dataset(top_n=top_n, market=mkt)
    name_map = {u["symbol"]: u.get("name", u["symbol"]) for u in universe}

    breadth = compute_universe_breadth(bounded)
    sec_ranks = compute_causal_sector_ranks(bounded, sec_map)
    ret60_ranks = compute_causal_ret60_ranks(bounded)
    pit_masks = compute_pit_top100_mask(bounded, top_k=min(100, len(bounded)))

    feats_map = {
        s: compute_horizon_features(
            df,
            market_breadth=breadth,
            sector_rank=sec_ranks.get(s),
            ret60_rank=ret60_ranks.get(s),
            pit_top100=pit_masks.get(s),
            require_hot_sector_vol=True,
            require_trust_acc=(mkt == "tw"),
            atr_pct_min=0.018 if mkt == "us" else 0.022,
        )
        for s, df in bounded.items()
    }

    if mkt == "us":
        other_mode = "dual_engine" if mode == "wave_compound" else "wave_compound"
    else:
        other_mode = "dual_engine" if mode == "tri_engine" else "tri_engine"

    spy_gate = pd.Series(dtype=bool)
    if mkt == "us" and "dual_engine" in (mode, other_mode):
        try:
            spy_df = fetch_us_stock_history("SPY", years=7, cache_ttl_seconds=86400)
        except Exception:
            spy_df = None
        spy_gate = compute_spy_ema50_gate(spy_df, fallback_ohlcv_map=bounded)

    def _run_mode(m_name: str, odd_flag: bool, charts_flag: bool) -> dict:
        if m_name == "tri_engine" and mkt == "tw":
            return _run_tri_engine_replay_sim(
                bounded,
                feats_map,
                breadth,
                name_map,
                sec_map,
                start_date=start_date,
                initial_capital=initial_capital,
                odd_lot=odd_flag,
                build_charts=charts_flag,
            )
        if m_name == "dual_engine":
            return _run_dual_engine_replay_sim(
                bounded,
                feats_map,
                breadth,
                spy_gate,
                name_map,
                sec_map,
                start_date=start_date,
                initial_capital=initial_capital,
                odd_lot=odd_flag,
                build_charts=charts_flag,
                market=mkt,
            )
        return _run_replay_sim(
            bounded,
            feats_map,
            breadth,
            name_map,
            sec_map,
            start_date=start_date,
            initial_capital=initial_capital,
            odd_lot=odd_flag,
            mode=m_name,
            build_charts=charts_flag,
            market=mkt,
        )

    main_res = _run_mode(mode, odd_lot, True)
    alt_lot_res = _run_mode(mode, not odd_lot, False)
    alt_mode_res = _run_mode(other_mode, odd_lot, False)
    main_res["comparison_other_lot_mode"] = alt_lot_res["metrics"]
    main_res["comparison_other_strategy_mode"] = alt_mode_res["metrics"]
    return main_res
