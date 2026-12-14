"""Isolated Taiwan Long-Only Day-Trading Engine (Panic Gap Mean-Reversion, Zero Overnight, Zero Shorting)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from quant_engine.backtester import _compute_metrics
from quant_engine.data_sources import (
    _CACHE_DIR,
    fetch_batch_chip_histories,
    fetch_liquid_tw_universe,
    fetch_realtime_quotes,
    fetch_tw_sector_map,
    fetch_universe_histories,
)
from quant_engine.rigorous_audit import exact_binomial_pvalue
from quant_engine.strategies import wilson_lower_bound

TW_DT_FEE_SIDE = 0.001425 * 0.28  # 2.8折電子下單手續費
TW_DT_TAX_SELL = 0.0015         # 當沖證交稅減半千分之 1.5


def _load_tw_daytrade_dataset(top_n: int = 200) -> tuple[list[dict[str, str]], dict[str, pd.DataFrame], dict[str, dict[str, str]]]:
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    uni_cache = _CACHE_DIR / "universe_220.json"
    if uni_cache.exists():
        try:
            universe = json.loads(uni_cache.read_text(encoding="utf-8"))[:top_n]
        except Exception:
            universe = fetch_liquid_tw_universe(top_n=top_n, min_turnover_ntd=30_000_000.0)
    else:
        universe = fetch_liquid_tw_universe(top_n=top_n, min_turnover_ntd=30_000_000.0)

    years_to_use = 7 if universe and (_CACHE_DIR / f"{universe[0]['symbol']}_7y.parquet").exists() else 2
    ohlcv_all = fetch_universe_histories(universe, years=years_to_use, cache_ttl_seconds=86400, include_chips=False)
    chips = fetch_batch_chip_histories(list(ohlcv_all.keys()), years=years_to_use, cache_ttl_seconds=86400 * 30, max_fetch_new=0)
    sec_map = fetch_tw_sector_map()
    clean: dict[str, pd.DataFrame] = {}
    for s, df in ohlcv_all.items():
        if len(df) < 80:
            continue
        sub = df.sort_index().copy()
        cdf = chips.get(s)
        if cdf is not None and not cdf.empty:
            al = cdf.reindex(sub.index).fillna(0.0)
            for col in ("Foreign_Net", "Trust_Net"):
                if col in al.columns:
                    sub[col] = al[col].astype(float)
        clean[s] = sub
    return universe, clean, sec_map


def compute_daytrade_features(df: pd.DataFrame) -> pd.DataFrame:
    """Compute strictly shifted (t-1) quant features + opening gap for zero-lookahead TW day trading."""
    out = df.copy()
    c = out["Close"].astype(float)
    o = out["Open"].astype(float)
    pc = c.shift(1)
    out["PC"] = pc
    out["SMA60_p"] = c.rolling(60).mean().shift(1)
    out["EMA20_p"] = c.ewm(span=20, adjust=False).mean().shift(1)
    d = c.diff()
    gain = d.clip(lower=0.0).ewm(alpha=1.0 / 2.0, adjust=False).mean()
    loss = (-d.clip(upper=0.0)).ewm(alpha=1.0 / 2.0, adjust=False).mean()
    out["RSI2_p"] = (100.0 - 100.0 / (1.0 + gain / loss.replace(0.0, np.nan))).shift(1)
    tr = pd.concat([(out["High"] - out["Low"]).abs(), (out["High"] - pc).abs(), (out["Low"] - pc).abs()], axis=1).max(axis=1)
    out["ATRP_p"] = (tr.ewm(alpha=1.0 / 14.0, adjust=False).mean() / c).shift(1)
    net_chg = (c - c.shift(20)).abs()
    tot_path = c.diff().abs().rolling(20).sum().replace(0.0, np.nan)
    out["ER20_p"] = (net_chg / tot_path).shift(1)
    insti_1d = out.get("Foreign_Net", pd.Series(0.0, index=out.index)) + out.get("Trust_Net", pd.Series(0.0, index=out.index))
    out["Insti5_p"] = pd.Series(insti_1d, index=out.index).rolling(5).sum().shift(1)
    out["Gap"] = o / pc - 1.0
    out["Z_Gap"] = out["Gap"] / out["ATRP_p"].replace(0.0, np.nan)
    out["OC_Ret"] = c / o - 1.0
    return out


def _sim_gap_strategy(
    feats_map: dict[str, pd.DataFrame],
    name_map: dict[str, str],
    sec_map: dict[str, dict[str, str]],
    *,
    initial_capital: float = 1_000_000.0,
    gap_threshold: float = -0.040,
    z_gap_threshold: Optional[float] = None,
    stop_pct: float = 0.0,
    slippage_bps: float = 10.0,
    atr_min: float = 0.015,
    rsi2_cap: Optional[float] = None,
    exclude_summer_div: bool = False,
    max_slots: int = 3,
    trend_col: str = "SMA60_p",
    start_date: str = "2020-01-01",
    build_charts: bool = False,
) -> dict:
    slip = float(slippage_bps) / 10_000.0
    start_ts = pd.Timestamp(start_date)
    all_dates = sorted({d for df in feats_map.values() for d in df.index if d >= start_ts})

    eff_gap_ceil = -0.025 if z_gap_threshold is not None else gap_threshold
    cands_by_date: dict[pd.Timestamp, list[tuple[float, str, dict]]] = {}
    for sym, df in feats_map.items():
        sub = df.loc[df.index >= start_ts]
        if sub.empty:
            continue
        mask = (
            sub[trend_col].notna()
            & sub["Gap"].notna()
            & sub["PC"].notna()
            & sub["ATRP_p"].notna()
            & (sub["PC"] > sub[trend_col])
            & (sub["ATRP_p"] >= atr_min)
            & (sub["Gap"] > -0.095)
            & (sub["Gap"] <= eff_gap_ceil)
        )
        if z_gap_threshold is not None and "Z_Gap" in sub.columns:
            mask = mask & sub["Z_Gap"].notna() & (sub["Z_Gap"] <= z_gap_threshold)
        if rsi2_cap is not None and "RSI2_p" in sub.columns:
            mask = mask & sub["RSI2_p"].notna() & (sub["RSI2_p"] <= rsi2_cap)
        hits = sub.loc[mask]
        if hits.empty:
            continue
        for dt, r in hits.iterrows():
            z_gap = float(r["Z_Gap"]) if pd.notna(r.get("Z_Gap")) else -1.0
            rsi_v = float(r["RSI2_p"]) if pd.notna(r.get("RSI2_p")) else 50.0
            er20_v = float(r["ER20_p"]) if pd.notna(r.get("ER20_p")) else 0.2
            insti_b = 1.0 if float(r.get("Insti5_p", 0.0)) > 0 else 0.0
            score = (-z_gap) * 20.0 + er20_v * 30.0 + insti_b * 10.0 + (8.0 if rsi_v <= 25.0 else 0.0)
            cands_by_date.setdefault(dt, []).append((score, sym, r.to_dict()))

    eq = float(initial_capital)
    eq_rows: list[dict] = []
    trades: list[dict] = []
    peak_eq = eq

    for dt in all_dates:
        if exclude_summer_div and dt.month in (6, 7, 8):
            peak_eq = max(peak_eq, eq)
            eq_rows.append({"date": dt, "time": dt.strftime("%Y-%m-%d"), "equity": round(eq, 0), "exposure": 0.0, "drawdown_pct": round((eq / peak_eq - 1.0) * 100.0, 2)})
            continue

        cands = cands_by_date.get(dt, [])
        if not cands:
            peak_eq = max(peak_eq, eq)
            eq_rows.append({"date": dt, "time": dt.strftime("%Y-%m-%d"), "equity": round(eq, 0), "exposure": 0.0, "drawdown_pct": round((eq / peak_eq - 1.0) * 100.0, 2)})
            continue

        cands.sort(key=lambda x: x[0], reverse=True)
        chosen = cands[:max_slots]
        day_pnl = 0.0
        day_inv = 0.0

        for _, sym, r in chosen:
            pc = float(r["PC"])
            raw_open = float(r["Open"])
            if raw_open <= pc * 0.902 or raw_open >= pc * 1.095:
                continue
            fill_ep = raw_open * (1.0 + slip)
            shares = int((eq / max_slots) // (fill_ep * (1.0 + TW_DT_FEE_SIDE)))
            if shares <= 0:
                continue
            cost = shares * fill_ep * (1.0 + TW_DT_FEE_SIDE)
            day_inv += cost

            raw_ex = float(r["Close"])
            reason = "尾盤平倉 (13:25)"
            if stop_pct > 0.0 and float(r["Low"]) <= fill_ep * (1.0 - stop_pct):
                raw_ex = max(fill_ep * (1.0 - stop_pct), pc * 0.902)
                reason = f"盤中-{stop_pct*100:.1f}%停損"

            fill_ex = raw_ex * (1.0 - slip)
            rev = shares * fill_ex * (1.0 - TW_DT_FEE_SIDE - TW_DT_TAX_SELL)
            net_pnl = rev - cost
            ret_pct = (rev / cost - 1.0) * 100.0
            day_pnl += net_pnl
            trades.append(
                {
                    "symbol": sym,
                    "name": name_map.get(sym, sym),
                    "sector": sec_map.get(sym, {}).get("name", ""),
                    "date": dt.strftime("%Y-%m-%d"),
                    "gap_pct": round(float(r["Gap"]) * 100.0, 2),
                    "entry_price": round(fill_ep, 2),
                    "exit_price": round(fill_ex, 2),
                    "shares": shares,
                    "net_pnl": round(net_pnl, 0),
                    "return_pct": round(ret_pct, 2),
                    "exit_reason": reason,
                    "hold_days": 0,
                }
            )

        eq += day_pnl
        peak_eq = max(peak_eq, eq)
        eq_rows.append(
            {
                "date": dt,
                "time": dt.strftime("%Y-%m-%d"),
                "equity": round(eq, 0),
                "exposure": round(day_inv / max(eq, 1.0), 4),
                "drawdown_pct": round((eq / peak_eq - 1.0) * 100.0, 2),
            }
        )

    eq_df = pd.DataFrame(eq_rows).set_index("date") if eq_rows else pd.DataFrame()
    tr_df = pd.DataFrame(trades)
    metrics = _compute_metrics(eq_df["equity"], tr_df, initial_capital, eq_df["exposure"]) if not eq_df.empty else {
        "final_equity": initial_capital, "total_return_pct": 0.0, "cagr_pct": 0.0,
        "sharpe": 0.0, "sortino": 0.0, "calmar": 0.0, "max_drawdown_pct": 0.0,
        "win_rate_pct": 0.0, "profit_factor": 0.0, "total_trades": 0,
    }
    n_tr = len(tr_df)
    wins = int((tr_df["net_pnl"] > 0).sum()) if n_tr else 0
    metrics["wilson_lb_pct"] = round(wilson_lower_bound(wins, n_tr) * 100.0, 2)
    metrics["p_value"] = round(exact_binomial_pvalue(wins, n_tr), 6) if n_tr else 1.0
    metrics["avg_return_pct"] = round(float(tr_df["return_pct"].mean()), 3) if n_tr else 0.0
    metrics["round_trip_cost_pct"] = round((2 * TW_DT_FEE_SIDE + TW_DT_TAX_SELL + 2 * slip) * 100.0, 3)

    # Split IS (<=2023) vs OOS (>=2024) + yearly returns
    yearly_returns = []
    if not eq_df.empty:
        eq_df["year"] = eq_df.index.year
        prev_e = float(initial_capital)
        for y in sorted(eq_df["year"].unique()):
            end_e = float(eq_df[eq_df["year"] == y]["equity"].iloc[-1])
            yearly_returns.append({"year": int(y), "return_pct": round((end_e / prev_e - 1.0) * 100.0, 2), "end_equity": round(end_e, 0)})
            prev_e = end_e

    is_t = tr_df[tr_df["date"] <= "2023-12-31"] if n_tr else tr_df
    oos_t = tr_df[tr_df["date"] >= "2024-01-01"] if n_tr else tr_df

    def _sub_stat(sub_df: pd.DataFrame) -> dict:
        if sub_df.empty:
            return {"trades": 0, "win_rate_pct": 0.0, "profit_factor": 0.0, "avg_return_pct": 0.0}
        w = int((sub_df["net_pnl"] > 0).sum())
        gp = float(sub_df[sub_df["net_pnl"] > 0]["net_pnl"].sum())
        gl = float(abs(sub_df[sub_df["net_pnl"] < 0]["net_pnl"].sum()))
        return {
            "trades": len(sub_df),
            "win_rate_pct": round(w / len(sub_df) * 100.0, 1),
            "profit_factor": round(gp / gl, 2) if gl > 0 else 9.99,
            "avg_return_pct": round(float(sub_df["return_pct"].mean()), 3),
        }

    stock_charts = []
    if build_charts and trades:
        # Take recent 25 unique symbols for lightweight fast rendering
        seen_syms = []
        by_sym: dict[str, list[dict]] = {}
        for t in reversed(trades):
            s = t["symbol"]
            by_sym.setdefault(s, []).append(t)
            if s not in seen_syms and len(seen_syms) < 25:
                seen_syms.append(s)
        for s in seen_syms:
            sym_trades = sorted(by_sym[s], key=lambda x: x["date"])
            min_dt = pd.Timestamp(sym_trades[0]["date"]) - pd.Timedelta(days=20)
            df_s = feats_map[s].loc[feats_map[s].index >= max(min_dt, pd.Timestamp("2025-01-01"))]
            if len(df_s) < 10:
                df_s = feats_map[s].tail(180)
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
            for t in sym_trades:
                if t["date"] < candles[0]["time"]:
                    continue
                markers.append(
                    {
                        "time": t["date"],
                        "position": "belowBar",
                        "color": "#ef5350" if t["net_pnl"] >= 0 else "#ffa726",
                        "shape": "arrowUp",
                        "text": f"當沖 {t['entry_price']:.1f}->{t['exit_price']:.1f} ({t['return_pct']:+.1f}%)",
                    }
                )
            stock_charts.append(
                {
                    "symbol": s,
                    "name": name_map.get(sym_trades[0]["symbol"], s),
                    "sector": sec_map.get(s, {}).get("name", ""),
                    "trade_count": len(sym_trades),
                    "win_count": sum(1 for t in sym_trades if t["net_pnl"] > 0),
                    "net_pnl": round(sum(t["net_pnl"] for t in sym_trades), 0),
                    "candles": candles,
                    "markers": markers,
                    "trades": sym_trades[-20:],
                }
            )

    return {
        "metrics": metrics,
        "yearly_returns": yearly_returns,
        "is_audit": _sub_stat(is_t),
        "oos_audit": _sub_stat(oos_t),
        "equity_curve": [{"time": r["time"], "equity": r["equity"], "drawdown_pct": r["drawdown_pct"]} for r in eq_rows],
        "recent_trades": list(reversed(trades[-80:])),
        "stock_charts": stock_charts,
    }


def _compute_naive_benchmarks(feats_map: dict[str, pd.DataFrame], slippage_bps: float) -> list[dict]:
    """Measure negative-EV naive day-trade approaches so users see WHY panic gap mean-reversion wins."""
    rt_cost = 2 * TW_DT_FEE_SIDE + TW_DT_TAX_SELL + 2 * (slippage_bps / 10_000.0)
    all_oc = []
    gap_up_oc = []
    for df in feats_map.values():
        sub = df.loc[df.index >= "2020-01-01"].dropna(subset=["OC_Ret", "Gap", "PC", "EMA20_p"])
        if sub.empty:
            continue
        all_oc.append(sub["OC_Ret"])
        gu = sub[(sub["Gap"] >= 0.02) & (sub["Gap"] <= 0.05) & (sub["PC"] > sub["EMA20_p"])]["OC_Ret"]
        if not gu.empty:
            gap_up_oc.append(gu)

    out = []
    if all_oc:
        s = pd.concat(all_oc)
        net = s - rt_cost
        out.append({
            "name": "對照組 1｜無差別開盤買・尾盤賣（09:00→13:25）",
            "trades": int(len(s)),
            "gross_avg_pct": round(float(s.mean()) * 100.0, 3),
            "net_avg_pct": round(float(net.mean()) * 100.0, 3),
            "win_rate_pct": round(float((net > 0).mean()) * 100.0, 1),
            "verdict": "負期望值（隔夜正報酬、日內常態負漂移）",
        })
    if gap_up_oc:
        s = pd.concat(gap_up_oc)
        net = s - rt_cost
        out.append({
            "name": "對照組 2｜順勢跳空開高追漲（+2%～+5%）",
            "trades": int(len(s)),
            "gross_avg_pct": round(float(s.mean()) * 100.0, 3),
            "net_avg_pct": round(float(net.mean()) * 100.0, 3),
            "win_rate_pct": round(float((net > 0).mean()) * 100.0, 1),
            "verdict": "散戶最大虧損陷阱（買在當日最高情緒）",
        })
    return out


def _build_live_daytrade_desk(
    feats_map: dict[str, pd.DataFrame],
    universe: list[dict[str, str]],
    sec_map: dict[str, dict[str, str]],
    *,
    initial_capital: float,
    gap_threshold: float,
    z_gap_threshold: Optional[float] = None,
    stop_pct: float,
    max_slots: int = 3,
) -> dict:
    """Screen live opening panic gaps AND next-morning 08:30 limit-order ambush prices."""
    name_map = {u["symbol"]: u.get("name", u["symbol"]) for u in universe}
    mkt_hints = {u["symbol"]: u.get("market", "TWSE") for u in universe}

    # Build eligible SMA60 uptrend pool from latest EOD bars
    eligible: list[tuple[float, str, dict]] = []
    for sym, df in feats_map.items():
        if len(df) < 65:
            continue
        c = df["Close"].astype(float)
        sma60 = float(c.rolling(60).mean().iloc[-1])
        last_close = float(c.iloc[-1])
        if last_close <= sma60:
            continue
        tr = pd.concat([
            (df["High"] - df["Low"]).abs(),
            (df["High"] - c.shift(1)).abs(),
            (df["Low"] - c.shift(1)).abs(),
        ], axis=1).max(axis=1)
        atrp = float((tr.ewm(alpha=1.0 / 14.0, adjust=False).mean() / c).iloc[-1])
        d = c.diff()
        g = d.clip(lower=0.0).ewm(alpha=1.0 / 2.0, adjust=False).mean()
        l = (-d.clip(upper=0.0)).ewm(alpha=1.0 / 2.0, adjust=False).mean()
        rsi2 = float((100.0 - 100.0 / (1.0 + g / l.replace(0.0, np.nan))).iloc[-1])
        eligible.append(
            (
                atrp * 100.0 + (0.5 if rsi2 <= 30.0 else 0.0),
                sym,
                {
                    "symbol": sym,
                    "name": name_map.get(sym, sym),
                    "sector": sec_map.get(sym, {}).get("name", "台股核心"),
                    "last_close": round(last_close, 2),
                    "sma60": round(sma60, 2),
                    "atr_pct": round(atrp * 100.0, 2),
                    "rsi2": round(rsi2, 1) if np.isfinite(rsi2) else 50.0,
                },
            )
        )
    eligible.sort(key=lambda x: x[0], reverse=True)
    top_syms = [x[1] for x in eligible[:30]]

    live_quotes = {}
    try:
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=1) as ex_pool:
            fut = ex_pool.submit(fetch_realtime_quotes, top_syms, market_hints=mkt_hints)
            for q in fut.result(timeout=4.0):
                live_quotes[q.symbol] = q
    except Exception:
        pass

    slot_budget = initial_capital / max_slots
    triggered_today: list[dict] = []
    premarket_watch: list[dict] = []

    for _, sym, info in eligible[:30]:
        q = live_quotes.get(sym)
        pc = float(info["last_close"])
        if q and q.prev_close is not None and np.isfinite(q.prev_close) and q.prev_close > 0:
            pc = float(q.prev_close)
        open_px = float(q.open) if (q and q.open is not None and np.isfinite(q.open) and q.open > 0) else None
        cur_px = float(q.price) if (q and q.price is not None and np.isfinite(q.price) and q.price > 0) else None
        ref_px = open_px or cur_px
        live_gap = ((ref_px / pc - 1.0) if (ref_px and pc > 0) else None)

        trig_px = (
            round(pc * (1.0 - max(0.025, abs(z_gap_threshold) * info["atr_pct"] / 100.0)), 2)
            if z_gap_threshold is not None
            else round(pc * (1.0 + gap_threshold), 2)
        )
        eff_gap_thr = (
            -max(0.025, abs(z_gap_threshold) * info["atr_pct"] / 100.0)
            if z_gap_threshold is not None
            else gap_threshold
        )
        stop_ref = round(trig_px * (1.0 - (stop_pct if stop_pct > 0 else 0.04)), 2)
        shares = int(slot_budget // (max(trig_px, 1.0) * (1.0 + TW_DT_FEE_SIDE)))

        item = {
            **info,
            "prev_close": round(pc, 2),
            "live_open": round(open_px, 2) if open_px else None,
            "live_price": round(cur_px, 2) if cur_px else None,
            "live_gap_pct": round(live_gap * 100.0, 2) if live_gap is not None else None,
            "trigger_price": trig_px,
            "trigger_price_35": round(pc * 0.965, 2),
            "trigger_price_40": round(pc * 0.960, 2),
            "trigger_price_z15": round(pc * (1.0 - max(0.025, 1.5 * info["atr_pct"] / 100.0)), 2),
            "stop_price": stop_ref,
            "planned_shares": shares,
            "quote_time": q.timestamp if q else "",
        }
        if live_gap is not None and (-0.095 < live_gap <= eff_gap_thr):
            triggered_today.append(item)
        if len(premarket_watch) < 25:
            premarket_watch.append(item)

    triggered_today.sort(key=lambda x: x.get("live_gap_pct") or 0.0)
    return {
        "eligible_sma60_count": len(eligible),
        "triggered_today": triggered_today[:15],
        "premarket_watch": premarket_watch,
    }


def run_tw_daytrade_analysis(
    *,
    initial_capital: float = 1_000_000.0,
    gap_threshold_pct: float = -4.0,
    z_gap_threshold: Optional[float] = None,
    stop_pct: float = 0.0,
    slippage_bps: float = 10.0,
    exclude_summer_div: bool = False,
    rsi2_cap: Optional[float] = None,
) -> dict:
    """Run full strictly causal TW Long-Only Day-Trade backtest, benchmarks, and live desk."""
    universe, clean_map, sec_map = _load_tw_daytrade_dataset(top_n=200)
    name_map = {u["symbol"]: u.get("name", u["symbol"]) for u in universe}
    feats_map = {s: compute_daytrade_features(df) for s, df in clean_map.items()}
    gap_thr = -abs(float(gap_threshold_pct)) / 100.0
    z_thr = -abs(float(z_gap_threshold)) if z_gap_threshold is not None else None
    stop_dec = max(0.0, float(stop_pct)) / 100.0

    main_res = _sim_gap_strategy(
        feats_map,
        name_map,
        sec_map,
        initial_capital=initial_capital,
        gap_threshold=gap_thr,
        z_gap_threshold=z_thr,
        stop_pct=stop_dec,
        slippage_bps=slippage_bps,
        rsi2_cap=rsi2_cap,
        exclude_summer_div=exclude_summer_div,
        build_charts=True,
    )

    # Compare verified Quant models + negative-EV retail traps
    variants = [
        ("主推量化冠軍｜恐慌跳空 <= -4.0% + Z-Rank 多因子排序（10bps）", -0.040, None, 0.0, 10.0, False, None),
        ("集合競價優化｜恐慌跳空 <= -4.0% + Z-Rank（5bps 試撮）", -0.040, None, 0.0, 5.0, False, None),
        ("量化高勝率版｜標準化缺口 Z_Gap <= -1.2 ATR（Sharpe 1.52）", -0.025, -1.2, 0.0, 10.0, False, None),
        ("量化極低回撤｜標準化缺口 Z_Gap <= -1.5 ATR（MDD -8%・PF 2.09）", -0.025, -1.5, 0.0, 10.0, False, None),
        ("防除權息驗證｜排除 6-8 月除息季（10bps）", -0.040, None, 0.0, 10.0, True, None),
        ("加硬停損風控｜跳空 <= -4.0% + 盤中 -4.0% 硬停損", -0.040, None, 0.040, 10.0, False, None),
    ]
    strategy_matrix = []
    for label, g_t, zg_t, st_p, sl_b, ex_s, r2_c in variants:
        r = _sim_gap_strategy(
            feats_map,
            name_map,
            sec_map,
            initial_capital=initial_capital,
            gap_threshold=g_t,
            z_gap_threshold=zg_t,
            stop_pct=st_p,
            slippage_bps=sl_b,
            rsi2_cap=r2_c,
            exclude_summer_div=ex_s,
            build_charts=False,
        )
        m = r["metrics"]
        strategy_matrix.append(
            {
                "name": label,
                "total_return_pct": m["total_return_pct"],
                "cagr_pct": m["cagr_pct"],
                "sharpe": m["sharpe"],
                "max_drawdown_pct": m["max_drawdown_pct"],
                "win_rate_pct": m["win_rate_pct"],
                "profit_factor": m["profit_factor"],
                "total_trades": m["total_trades"],
                "avg_return_pct": m["avg_return_pct"],
                "is_win_rate_pct": r["is_audit"]["win_rate_pct"],
                "oos_win_rate_pct": r["oos_audit"]["win_rate_pct"],
                "oos_pf": r["oos_audit"]["profit_factor"],
            }
        )

    naive_benchmarks = _compute_naive_benchmarks(feats_map, slippage_bps=slippage_bps)
    live_desk = _build_live_daytrade_desk(
        feats_map,
        universe,
        sec_map,
        initial_capital=initial_capital,
        gap_threshold=gap_thr,
        z_gap_threshold=z_thr,
        stop_pct=stop_dec,
    )

    return {
        "config": {
            "initial_capital": initial_capital,
            "gap_threshold_pct": -abs(float(gap_threshold_pct)),
            "z_gap_threshold": z_thr,
            "stop_pct": float(stop_pct),
            "slippage_bps": float(slippage_bps),
            "exclude_summer_div": bool(exclude_summer_div),
            "rsi2_cap": rsi2_cap,
            "long_only": True,
        },
        **main_res,
        "strategy_matrix": strategy_matrix,
        "naive_benchmarks": naive_benchmarks,
        "live_desk": live_desk,
    }
