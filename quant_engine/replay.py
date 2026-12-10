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
from quant_engine.portfolio_optimizer import compute_pit_top100_mask
from quant_engine.rigorous_audit import CONSERVATIVE_COSTS, exact_binomial_pvalue
from quant_engine.strategies import (
    HORIZON_SPECS,
    compute_causal_ret60_ranks,
    compute_causal_sector_ranks,
    compute_horizon_features,
    compute_universe_breadth,
    wilson_lower_bound,
)
from quant_engine.us_market import (
    fetch_us_sector_map,
    fetch_us_universe,
    fetch_us_universe_histories,
)


def _load_replay_dataset(top_n: int = 220, market: str = "tw") -> tuple[list[dict[str, str]], dict[str, pd.DataFrame], dict[str, dict[str, str]]]:
    if market == "us":
        uni = fetch_us_universe(top_n=min(top_n, 180))
        ohlcv_all = fetch_us_universe_histories(uni, years=7, cache_ttl_seconds=86400)
        sec_map = fetch_us_sector_map()
        bounded = {s: df.loc[df.index >= "2025-01-01"].copy() for s, df in ohlcv_all.items() if len(df.loc[df.index >= "2025-01-01"]) >= 150}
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

        # 1b. Entries at cur_dt Open from prev_dt causal signal
        inv_val = sum(
            p["shares"] * (float(bounded[p["symbol"]].loc[cur_dt, "Open"]) if cur_dt in bounded[p["symbol"]].index else p["last_px"])
            for p in positions
        )
        total_eq = cash + inv_val
        if len(positions) < max_pos:
            held = {p["symbol"] for p in positions}
            sec_used: dict[str, int] = {}
            for p in positions:
                sec_used[p["sector"]] = sec_used.get(p["sector"], 0) + 1
            cands = []
            for sym, f in feats_map.items():
                if sym in held or prev_dt not in f.index or cur_dt not in bounded[sym].index:
                    continue
                fp = f.loc[prev_dt]
                if not bool(fp["Sig_short"]):
                    continue
                atr_v, atr_pct = float(fp["ATR"]), float(fp["ATR_Pct"])
                if pd.isna(atr_v) or atr_v <= 0:
                    continue
                trust20 = float(fp.get("Trust_20D_Ratio", 0.0))
                sc = (
                    float(fp["Ret60_Rank"]) * (40.0 if is_wave else 10.0)
                    + float(fp["Sector_Rank"]) * (30.0 if is_wave else 35.0)
                    + (-float(fp["Z_5"])) * 10.0
                    + float(fp["Efficiency_20"]) * 15.0
                    + float(np.clip(trust20 * 200.0, -5.0, 10.0))
                )
                cands.append((sc, sym, sec_map.get(sym, {}).get("code", f"S_{sym}"), atr_v, atr_pct))

            cands.sort(key=lambda x: x[0], reverse=True)
            for _, sym, scode, atr_v, atr_pct in cands:
                if len(positions) >= max_pos:
                    break
                if sec_used.get(scode, 0) >= 2:
                    continue
                row = bounded[sym].loc[cur_dt]
                prev_c = float(bounded[sym].loc[prev_dt, "Close"]) if prev_dt in bounded[sym].index else float(row["Open"])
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
                if (c - pos["entry_price"]) >= 1.2 * pos["entry_atr"]:
                    pos["trail_stop"] = max(pos["trail_stop"], pos["entry_price"] * (1.0 + buy_fee + sell_fee + 0.002))
                t_mult = 3.2 if brd_val >= 0.55 else 2.2
                if (pos["max_close"] - pos["entry_price"]) >= 2.0 * pos["entry_atr"]:
                    pos["trail_stop"] = max(pos["trail_stop"], pos["max_close"] - t_mult * cur_atr)
                stop_lines_by_sym.setdefault(sym, []).append({"time": cur_dt.strftime("%Y-%m-%d"), "value": round(pos["trail_stop"], 2)})
                if not pos["pending_sell"]:
                    if c < pos["trail_stop"]:
                        pos["pending_sell"], pos["pending_reason"] = True, "CHANDELIER_WAVE"
                    elif pos["hold_days"] >= 60:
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

        eod_inv = sum(p["shares"] * p["last_px"] for p in positions)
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

    eq_df = pd.DataFrame(eq_rows).set_index("date") if eq_rows else pd.DataFrame()
    tr_df = pd.DataFrame(trades)
    metrics = _compute_metrics(eq_df["equity"], tr_df, initial_capital, eq_df["exposure"]) if not eq_df.empty else {}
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
    if build_charts and trades:
        chart_start = (start_ts - pd.Timedelta(days=30))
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


def run_causal_2026_replay(
    initial_capital: float = 100_000.0,
    odd_lot: bool = True,
    start_date: str = "2026-01-01",
    top_n: int = 220,
    mode: str = "wave_compound",
    market: str = "tw",
) -> dict:
    """Run strictly causal YTD replay from 2026-01-01 with full per-stock entry/exit chart data."""
    mkt = "us" if str(market).lower() == "us" else "tw"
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
            atr_pct_min=0.015 if mkt == "us" else 0.022,
        )
        for s, df in bounded.items()
    }

    main_res = _run_replay_sim(
        bounded,
        feats_map,
        breadth,
        name_map,
        sec_map,
        start_date=start_date,
        initial_capital=initial_capital,
        odd_lot=odd_lot,
        mode=mode,
        build_charts=True,
        market=mkt,
    )
    alt_lot_res = _run_replay_sim(
        bounded,
        feats_map,
        breadth,
        name_map,
        sec_map,
        start_date=start_date,
        initial_capital=initial_capital,
        odd_lot=not odd_lot,
        mode=mode,
        build_charts=False,
        market=mkt,
    )
    other_mode = "defensive_short" if mode == "wave_compound" else "wave_compound"
    alt_mode_res = _run_replay_sim(
        bounded,
        feats_map,
        breadth,
        name_map,
        sec_map,
        start_date=start_date,
        initial_capital=initial_capital,
        odd_lot=odd_lot,
        mode=other_mode,
        build_charts=False,
        market=mkt,
    )
    main_res["comparison_other_lot_mode"] = alt_lot_res["metrics"]
    main_res["comparison_other_strategy_mode"] = alt_mode_res["metrics"]
    return main_res
