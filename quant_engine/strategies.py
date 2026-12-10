"""Multi-horizon (short/medium/long) high-win-rate mathematical strategies and universe screening."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Literal, Optional

import numpy as np
import pandas as pd

from quant_engine.backtester import _compute_metrics, _is_limit_locked
from quant_engine.indicators import compute_dfa_hurst
from quant_engine.portfolio_optimizer import compute_pit_top100_mask

HorizonType = Literal["short", "medium", "long"]


@dataclass(frozen=True)
class HorizonSpec:
    name: HorizonType
    label: str
    stop_atr: float
    ratchet_trigger_atr: float
    target_atr: Optional[float]
    max_hold_days: int
    exit_on_ema10_reversion: bool = False
    trail_atr: Optional[float] = None


HORIZON_SPECS: dict[HorizonType, HorizonSpec] = {
    "short": HorizonSpec(
        name="short",
        label="短線 OU 均值回歸 (3-10日)",
        stop_atr=2.1,
        ratchet_trigger_atr=1.0,
        target_atr=2.0,
        max_hold_days=10,
        exit_on_ema10_reversion=True,
        trail_atr=None,
    ),
    "medium": HorizonSpec(
        name="medium",
        label="中線多頭回踩續攻 (10-30日)",
        stop_atr=2.5,
        ratchet_trigger_atr=1.0,
        target_atr=3.2,
        max_hold_days=28,
        exit_on_ema10_reversion=False,
        trail_atr=2.5,
    ),
    "long": HorizonSpec(
        name="long",
        label="長線結構趨勢棘輪 (30-80日)",
        stop_atr=3.0,
        ratchet_trigger_atr=1.1,
        target_atr=None,
        max_hold_days=75,
        exit_on_ema10_reversion=False,
        trail_atr=2.8,
    ),
}


def wilson_lower_bound(wins: int, total: int, z: float = 1.645) -> float:
    """One-sided ~95% Wilson score lower bound for binomial win probability p."""
    if total <= 0:
        return 0.0
    p_hat = wins / total
    denom = 1.0 + (z * z) / total
    center = p_hat + (z * z) / (2.0 * total)
    margin = z * math.sqrt((p_hat * (1.0 - p_hat) + (z * z) / (4.0 * total)) / total)
    return max(0.0, (center - margin) / denom)


def compute_universe_breadth(ohlcv_map: dict[str, pd.DataFrame]) -> pd.Series:
    """Compute strictly causal fraction of universe stocks trading above their 60-day EMA."""
    above_map = {}
    for sym, df in ohlcv_map.items():
        if df.empty:
            continue
        close = df["Close"].astype(float)
        ema60 = close.ewm(span=60, adjust=False).mean()
        above_map[sym] = (close > ema60).astype(float)
    if not above_map:
        return pd.Series(dtype=float)
    panel = pd.DataFrame(above_map).sort_index()
    return panel.mean(axis=1).fillna(1.0)


def compute_causal_sector_ranks(
    ohlcv_map: dict[str, pd.DataFrame],
    sector_map: Optional[dict[str, dict[str, str]]] = None,
    min_sector_members: int = 3,
) -> dict[str, pd.Series]:
    """Compute strictly causal cross-sectional industry heat percentile (0..1) at each bar."""
    if not ohlcv_map:
        return {}
    sector_map = sector_map or {}
    ret20_map = {}
    ret60_map = {}
    for sym, df in ohlcv_map.items():
        if df.empty or "Close" not in df.columns:
            continue
        c = df["Close"].astype(float)
        ret20_map[sym] = c.pct_change(20)
        ret60_map[sym] = c.pct_change(60)
    if not ret20_map:
        return {}

    ret20_panel = pd.DataFrame(ret20_map).sort_index()
    ret60_panel = pd.DataFrame(ret60_map).sort_index()
    comp_panel = 0.5 * ret20_panel + 0.5 * ret60_panel
    stock_comp_rank = comp_panel.rank(axis=1, pct=True).fillna(0.5)

    sec_counts: dict[str, list[str]] = {}
    for sym in ret20_panel.columns:
        info = sector_map.get(sym)
        code = info.get("code", "") if isinstance(info, dict) else str(info or "")
        if code:
            sec_counts.setdefault(code, []).append(sym)

    valid_sec_scores = {}
    for code, members in sec_counts.items():
        if len(members) >= min_sector_members:
            valid_sec_scores[code] = comp_panel[members].mean(axis=1)

    if not valid_sec_scores:
        return {sym: stock_comp_rank[sym] for sym in ret20_panel.columns}

    sec_rank_panel = pd.DataFrame(valid_sec_scores).rank(axis=1, pct=True).fillna(0.5)
    out: dict[str, pd.Series] = {}
    for sym in ret20_panel.columns:
        info = sector_map.get(sym)
        code = info.get("code", "") if isinstance(info, dict) else str(info or "")
        if code in sec_rank_panel.columns:
            out[sym] = sec_rank_panel[code]
        else:
            out[sym] = stock_comp_rank[sym]
    return out


def compute_causal_ret60_ranks(ohlcv_map: dict[str, pd.DataFrame]) -> dict[str, pd.Series]:
    """Compute strictly causal 60-day return cross-sectional percentile ranks (0..1) per symbol."""
    ret60_map = {
        sym: df["Close"].astype(float).pct_change(60)
        for sym, df in ohlcv_map.items()
        if not df.empty and "Close" in df.columns
    }
    if not ret60_map:
        return {}
    panel = pd.DataFrame(ret60_map).sort_index().rank(axis=1, pct=True).fillna(0.5)
    return {sym: panel[sym] for sym in panel.columns}


def compute_horizon_features(
    df: pd.DataFrame,
    hurst_window: int = 60,
    market_breadth: Optional[pd.Series] = None,
    sector_rank: Optional[pd.Series] = None,
    ret60_rank: Optional[pd.Series] = None,
    pit_top100: Optional[pd.Series] = None,
    require_hot_sector_vol: bool = False,
    require_trust_acc: bool = False,
    atr_pct_min: float = 0.022,
) -> pd.DataFrame:
    """Compute strictly causal multi-scale trend, OU mean-reversion, and fractal features."""
    data = df.copy()
    close = data["Close"].astype(float)
    high = data["High"].astype(float)
    low = data["Low"].astype(float)
    open_p = data["Open"].astype(float)
    vol = data["Volume"].astype(float)

    prev_close = close.shift(1)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    data["ATR"] = tr.rolling(14).mean()
    data["ATR_Pct"] = (data["ATR"] / close.replace(0.0, np.nan)).fillna(0.0)

    if sector_rank is not None:
        data["Sector_Rank"] = sector_rank.reindex(data.index).ffill().fillna(0.5)
    else:
        data["Sector_Rank"] = 1.0

    if ret60_rank is not None:
        data["Ret60_Rank"] = ret60_rank.reindex(data.index).ffill().fillna(0.5)
    else:
        data["Ret60_Rank"] = 1.0

    if pit_top100 is not None:
        data["Pit_Top100"] = pit_top100.reindex(data.index).ffill().fillna(False)
    else:
        data["Pit_Top100"] = True

    trust_net = data["Trust_Net"].astype(float) if "Trust_Net" in data.columns else pd.Series(0.0, index=data.index)
    vol20 = vol.rolling(20).sum().replace(0.0, np.nan)
    data["Trust_20D_Ratio"] = (trust_net.rolling(20).sum() / vol20).fillna(0.0)

    data["Vol_Surge"] = (vol.rolling(10).mean() / (vol.rolling(60).mean() + 1e-8)).fillna(1.0)

    data["EMA_10"] = close.ewm(span=10, adjust=False).mean()
    data["EMA_20"] = close.ewm(span=20, adjust=False).mean()
    data["EMA_20_Slope"] = data["EMA_20"] - data["EMA_20"].shift(5)
    data["EMA_60"] = close.ewm(span=60, adjust=False).mean()
    data["SMA_120"] = close.rolling(120).mean()
    data["SMA_120_Slope"] = data["SMA_120"] - data["SMA_120"].shift(10)

    # 3-day Wilder RSI for short-term oversold pullback detection
    delta = close.diff()
    gain = delta.clip(lower=0.0).ewm(alpha=1.0 / 3.0, adjust=False).mean()
    loss = (-delta.clip(upper=0.0)).ewm(alpha=1.0 / 3.0, adjust=False).mean()
    rs = gain / (loss + 1e-8)
    data["RSI_3"] = 100.0 - (100.0 / (1.0 + rs))

    # 5-day Ornstein-Uhlenbeck standardized deviation
    mean_5 = close.rolling(5).mean()
    std_5 = close.rolling(5).std().replace(0.0, np.nan)
    data["Z_5"] = (close - mean_5) / std_5

    # Kaufman path Efficiency Ratio over 20 bars
    net_move = (close - close.shift(20)).abs()
    path_sum = close.diff().abs().rolling(20).sum().replace(0.0, np.nan)
    data["Efficiency_20"] = (net_move / path_sum).fillna(0.0)

    # Candle stabilization / buyer absorption
    bar_range = (high - low).replace(0.0, np.nan)
    close_pos = ((close - low) / bar_range).fillna(0.5)
    data["Stabilized"] = (close >= open_p) | (close_pos >= 0.55)

    data["Avg_Turnover_20D"] = (close * vol).rolling(20).mean().shift(1)

    log_close = np.log(close.clip(lower=1e-6))
    hurst_vals = np.full(len(data), np.nan)
    log_vals = log_close.to_numpy()
    for i in range(hurst_window, len(log_vals)):
        hurst_vals[i] = compute_dfa_hurst(log_vals[i - hurst_window : i + 1])
    data["Hurst"] = hurst_vals

    if market_breadth is not None:
        breadth_series = market_breadth.reindex(data.index).ffill().fillna(1.0)
        breadth_ok = breadth_series >= 0.40
        data["Market_Risk_Off"] = breadth_series < 0.35
    else:
        breadth_series = pd.Series(1.0, index=data.index)
        breadth_ok = pd.Series(True, index=data.index)
        data["Market_Risk_Off"] = False

    # Strictly causal entry signals evaluated at T close for T+1 open execution
    uptrend_mid = (close > data["EMA_20"]) & (data["EMA_20"] > data["EMA_60"]) & (data["EMA_20_Slope"] > 0)
    bear_leader_ok = (breadth_series >= 0.55) | (
        (data["Ret60_Rank"] >= 0.65) & (data["Vol_Surge"] >= 1.15)
    )
    trust_ok = (data["Trust_20D_Ratio"] > 0.0) if require_trust_acc else pd.Series(True, index=data.index)
    sector_vol_ok = (
        data["Pit_Top100"] & (data["Sector_Rank"] >= 0.65) & (data["ATR_Pct"] >= atr_pct_min) & bear_leader_ok & trust_ok
        if require_hot_sector_vol
        else pd.Series(True, index=data.index)
    )
    data["Sig_short"] = (
        breadth_ok
        & uptrend_mid
        & sector_vol_ok
        & (data["Efficiency_20"] >= 0.20)
        & ((data["Z_5"] <= -0.75) | (data["RSI_3"] <= 35.0))
        & data["Stabilized"]
        & data["ATR"].notna()
    )

    pullback_band = (low <= data["EMA_20"] * 1.018) & (close >= data["EMA_20"] * 0.98)
    data["Sig_medium"] = (
        breadth_ok
        & (data["EMA_20"] > data["EMA_60"])
        & (data["EMA_20_Slope"] > 0)
        & (data["SMA_120_Slope"] > 0)
        & (data["Hurst"] >= 0.48)
        & pullback_band
        & ((data["Z_5"] <= -0.35) | (data["RSI_3"] <= 45.0))
        & data["Stabilized"]
        & data["ATR"].notna()
    )

    data["Sig_long"] = (
        breadth_ok
        & (close > data["SMA_120"])
        & (data["EMA_20"] > data["EMA_60"])
        & (data["EMA_60"] > data["SMA_120"])
        & (data["EMA_20_Slope"] > 0)
        & (data["Hurst"] >= 0.52)
        & ((data["RSI_3"] <= 48.0) | (data["Z_5"] <= -0.25))
        & data["Stabilized"]
        & data["ATR"].notna()
    )
    return data


@dataclass
class HorizonBacktestResult:
    symbol: str
    horizon: HorizonType
    metrics: dict
    oos_metrics: dict
    wilson_lb_pct: float
    equity_curve: pd.DataFrame
    trades: pd.DataFrame
    markers: list[dict]
    stop_line: list[dict]
    open_position: Optional[dict]
    next_action: Optional[dict]


def run_horizon_backtest(
    symbol: str,
    df: pd.DataFrame,
    horizon: HorizonType,
    initial_capital: float = 1_000_000.0,
    fee_discount: float = 0.28,
    tax_rate: float = 0.003,
    slippage_bps: float = 5.0,
    precomputed: Optional[pd.DataFrame] = None,
) -> HorizonBacktestResult:
    """Backtest one horizon strategy on a single stock with T+1 open fills & +-10% limits."""
    spec = HORIZON_SPECS[horizon]
    feats = precomputed if precomputed is not None else compute_horizon_features(df)
    sig_col = f"Sig_{horizon}"

    buy_fee = 0.001425 * fee_discount
    sell_fee = buy_fee + tax_rate
    slip = slippage_bps / 10_000.0

    cash = initial_capital
    shares = 0
    entry_price = 0.0
    entry_cost = 0.0
    entry_date: Optional[pd.Timestamp] = None
    entry_atr = 0.0
    trail_stop = 0.0
    hold_days = 0

    pending_buy = False
    pending_sell_reason: Optional[str] = None

    dates = feats.index
    eq_rows = []
    trades = []
    markers = []
    stop_line = []

    for i, dt in enumerate(dates):
        row = feats.loc[dt]
        prev_close = float(feats.iloc[i - 1]["Close"]) if i > 0 else float(row["Open"])

        # 1. Execute queued exit at T Open
        if i > 0 and pending_sell_reason is not None and shares > 0:
            if not _is_limit_locked(row, prev_close, "DOWN"):
                fill_p = float(row["Open"]) * (1.0 - slip)
                revenue = shares * fill_p * (1.0 - sell_fee)
                net_pnl = revenue - entry_cost
                ret_pct = (revenue / entry_cost - 1.0) * 100.0 if entry_cost > 0 else 0.0
                cash += revenue
                trades.append(
                    {
                        "symbol": symbol,
                        "horizon": horizon,
                        "entry_date": entry_date.strftime("%Y-%m-%d") if entry_date else "",
                        "exit_date": dt.strftime("%Y-%m-%d"),
                        "entry_price": round(entry_price, 2),
                        "exit_price": round(fill_p, 2),
                        "shares": shares,
                        "hold_days": hold_days,
                        "net_pnl": round(net_pnl, 0),
                        "return_pct": round(ret_pct, 2),
                        "exit_reason": pending_sell_reason,
                    }
                )
                markers.append(
                    {
                        "time": dt.strftime("%Y-%m-%d"),
                        "position": "aboveBar",
                        "color": "#26a69a" if net_pnl >= 0 else "#ffa726",
                        "shape": "arrowDown",
                        "text": f"賣出 {fill_p:.1f} ({ret_pct:+.1f}%)",
                    }
                )
                shares = 0
                entry_price = 0.0
                entry_cost = 0.0
                entry_date = None
                trail_stop = 0.0
                hold_days = 0
                pending_sell_reason = None

        # 2. Execute queued entry at T Open
        if i > 0 and pending_buy and shares == 0:
            if not _is_limit_locked(row, prev_close, "UP"):
                fill_p = float(row["Open"]) * (1.0 + slip)
                prev_atr = float(feats.iloc[i - 1]["ATR"])
                if fill_p > 0 and not np.isnan(prev_atr) and prev_atr > 0:
                    buy_shares = int((cash * 0.95) // (fill_p * (1.0 + buy_fee)))
                    if buy_shares > 0:
                        cost = buy_shares * fill_p * (1.0 + buy_fee)
                        if cost <= cash:
                            cash -= cost
                            shares = buy_shares
                            entry_price = fill_p
                            entry_cost = cost
                            entry_date = dt
                            entry_atr = prev_atr
                            trail_stop = fill_p - spec.stop_atr * prev_atr
                            hold_days = 0
                            markers.append(
                                {
                                    "time": dt.strftime("%Y-%m-%d"),
                                    "position": "belowBar",
                                    "color": "#ef5350",
                                    "shape": "arrowUp",
                                    "text": f"買進 {fill_p:.1f}",
                                }
                            )
            pending_buy = False

        # 3. Close evaluation (strictly causal)
        close_p = float(row["Close"])
        atr_val = float(row["ATR"]) if pd.notna(row["ATR"]) else entry_atr
        if shares > 0:
            hold_days += 1
            # Breakeven ratchet once unrealized gain covers fees + buffer
            if (close_p - entry_price) >= spec.ratchet_trigger_atr * entry_atr:
                breakeven_floor = entry_price * (1.0 + buy_fee + sell_fee + 0.002)
                if breakeven_floor > trail_stop:
                    trail_stop = breakeven_floor

            if spec.trail_atr is not None and atr_val > 0:
                chandelier = close_p - spec.trail_atr * atr_val
                if chandelier > trail_stop:
                    trail_stop = chandelier

            stop_line.append({"time": dt.strftime("%Y-%m-%d"), "value": round(trail_stop, 2)})

            if pending_sell_reason is None:
                if close_p < trail_stop:
                    pending_sell_reason = "STOP_RATCHET"
                elif horizon in ("medium", "long") and bool(row.get("Market_Risk_Off", False)):
                    pending_sell_reason = "MACRO_RISK_OFF"
                elif spec.target_atr is not None and (close_p - entry_price) >= spec.target_atr * entry_atr:
                    pending_sell_reason = "TARGET_PROFIT"
                elif spec.exit_on_ema10_reversion and hold_days >= 2 and close_p >= float(row["EMA_10"]) and (close_p >= entry_price * 1.016):
                    pending_sell_reason = "EMA10_REVERT"
                elif hold_days >= spec.max_hold_days:
                    pending_sell_reason = "TIME_EXIT"
        else:
            pending_buy = bool(row[sig_col])

        pos_val = shares * close_p
        total_eq = cash + pos_val
        eq_rows.append(
            {
                "date": dt,
                "equity": round(total_eq, 2),
                "exposure": (pos_val / total_eq) if total_eq > 0 else 0.0,
            }
        )

    eq_df = pd.DataFrame(eq_rows).set_index("date")
    trades_df = pd.DataFrame(trades)
    metrics = _compute_metrics(eq_df["equity"], trades_df, initial_capital, eq_df["exposure"])

    # Out-of-sample split: last 35% of timeline
    oos_metrics: dict = {"win_rate_pct": 0.0, "total_trades": 0, "cagr_pct": 0.0}
    if len(dates) >= 60:
        split_dt = dates[int(len(dates) * 0.65)]
        oos_eq = eq_df.loc[eq_df.index >= split_dt]
        if not trades_df.empty:
            oos_trades = trades_df[pd.to_datetime(trades_df["exit_date"]) >= split_dt]
        else:
            oos_trades = trades_df
        if len(oos_eq) >= 10:
            oos_start_eq = float(oos_eq["equity"].iloc[0])
            oos_metrics = _compute_metrics(oos_eq["equity"], oos_trades, oos_start_eq, oos_eq["exposure"])

    wins = int((trades_df["net_pnl"] > 0).sum()) if not trades_df.empty else 0
    total_t = len(trades_df)
    lb = wilson_lower_bound(wins, total_t) * 100.0

    open_pos = None
    if shares > 0 and entry_date is not None:
        last_c = float(feats.iloc[-1]["Close"])
        open_pos = {
            "symbol": symbol,
            "horizon": horizon,
            "shares": shares,
            "entry_date": entry_date.strftime("%Y-%m-%d"),
            "entry_price": round(entry_price, 2),
            "last_close": round(last_c, 2),
            "trail_stop": round(trail_stop, 2),
            "hold_days": hold_days,
            "unrealized_pct": round((last_c / entry_price - 1.0) * 100.0, 2),
        }

    next_action = None
    if pending_sell_reason is not None:
        next_action = {"symbol": symbol, "action": "SELL", "horizon": horizon, "reason": pending_sell_reason}
    elif pending_buy:
        last_row = feats.iloc[-1]
        next_action = {
            "symbol": symbol,
            "action": "BUY",
            "horizon": horizon,
            "ref_close": round(float(last_row["Close"]), 2),
            "est_stop": round(float(last_row["Close"]) - spec.stop_atr * float(last_row["ATR"]), 2),
        }

    return HorizonBacktestResult(
        symbol=symbol,
        horizon=horizon,
        metrics=metrics,
        oos_metrics=oos_metrics,
        wilson_lb_pct=round(lb, 2),
        equity_curve=eq_df,
        trades=trades_df,
        markers=markers,
        stop_line=stop_line,
        open_position=open_pos,
        next_action=next_action,
    )


def select_best_horizon(
    symbol: str,
    df: pd.DataFrame,
    precomputed: Optional[pd.DataFrame] = None,
    fee_discount: float = 0.28,
    tax_rate: float = 0.003,
    slippage_bps: float = 5.0,
) -> tuple[HorizonType, dict[HorizonType, HorizonBacktestResult]]:
    """Evaluate short, medium, and long horizons and return the mathematically strongest one."""
    feats = precomputed if precomputed is not None else compute_horizon_features(df)
    results: dict[HorizonType, HorizonBacktestResult] = {
        h: run_horizon_backtest(
            symbol,
            df,
            h,
            fee_discount=fee_discount,
            tax_rate=tax_rate,
            slippage_bps=slippage_bps,
            precomputed=feats,
        )
        for h in ("short", "medium", "long")
    }

    def rank_key(res: HorizonBacktestResult) -> tuple[int, float, float, float]:
        m = res.metrics
        oos = res.oos_metrics
        qualified = int(m.get("win_rate_pct", 0.0) >= 50.0 and m.get("total_trades", 0) >= 4 and m.get("profit_factor", 0.0) >= 1.05)
        return (
            qualified,
            res.wilson_lb_pct,
            float(oos.get("win_rate_pct", 0.0)),
            float(m.get("profit_factor", 0.0)),
        )

    best_h = max(results.keys(), key=lambda h: rank_key(results[h]))
    return best_h, results


def run_rolling_walkforward_portfolio(
    per_stock_all_horizons: dict[str, dict[HorizonType, HorizonBacktestResult]],
    warmup_days: int = 252,
    rebalance_days: int = 63,
    top_k_stocks: int = 20,
    max_slots: int = 5,
    min_past_trades: int = 4,
    min_past_win_rate: float = 55.0,
    min_past_pf: float = 1.25,
    allowed_horizons: tuple[HorizonType, ...] = ("short", "medium", "long"),
) -> tuple[dict, list[dict]]:
    """Simulate a strictly causal rolling OOS portfolio: select stocks only from past closed trades."""
    if not per_stock_all_horizons:
        return {}, []

    sample_curves = {
        sym: res_map["short"].equity_curve["equity"]
        for sym, res_map in per_stock_all_horizons.items()
        if not res_map["short"].equity_curve.empty
    }
    if not sample_curves:
        return {}, []

    all_dates = sorted(set().union(*(s.index for s in sample_curves.values())))
    if len(all_dates) <= warmup_days + 20:
        return {}, []

    # Precompute daily returns & active exposure masks per (sym, horizon)
    ret_map: dict[tuple[str, HorizonType], pd.Series] = {}
    exp_map: dict[tuple[str, HorizonType], pd.Series] = {}
    for sym, h_map in per_stock_all_horizons.items():
        for h, res in h_map.items():
            eq = res.equity_curve["equity"]
            exp = res.equity_curve["exposure"]
            ret_map[(sym, h)] = eq.pct_change().fillna(0.0)
            exp_map[(sym, h)] = exp

    oos_returns: list[pd.Series] = []
    oos_exposures: list[pd.Series] = []
    oos_trades: list[pd.DataFrame] = []

    idx = warmup_days
    while idx < len(all_dates) - 5:
        end_idx = min(idx + rebalance_days, len(all_dates))
        win_start = all_dates[idx]
        win_dates = all_dates[idx:end_idx]

        # Score every (sym, horizon) strictly using closed trades exiting BEFORE win_start
        candidates: list[tuple[int, float, float, str, HorizonType]] = []
        for sym, h_map in per_stock_all_horizons.items():
            best_tuple = None
            for h, res in h_map.items():
                if h not in allowed_horizons:
                    continue
                tr = res.trades
                if tr.empty:
                    continue
                past_tr = tr[pd.to_datetime(tr["exit_date"]) < win_start]
                n_past = len(past_tr)
                if n_past == 0:
                    continue
                wins_past = int((past_tr["net_pnl"] > 0).sum())
                wr_past = wins_past / n_past * 100.0
                g_win = float(past_tr.loc[past_tr["net_pnl"] > 0, "net_pnl"].sum())
                g_loss = abs(float(past_tr.loc[past_tr["net_pnl"] <= 0, "net_pnl"].sum()))
                pf_past = (g_win / g_loss) if g_loss > 1e-8 else (999.0 if g_win > 0 else 0.0)
                lb_past = wilson_lower_bound(wins_past, n_past) * 100.0
                qualified = int(wr_past >= min_past_win_rate and n_past >= min_past_trades and pf_past >= min_past_pf)
                score_key = (qualified, lb_past, pf_past, sym, h)
                if best_tuple is None or score_key[:3] > best_tuple[:3]:
                    best_tuple = score_key
            if best_tuple is not None:
                candidates.append(best_tuple)

        candidates.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
        chosen_pairs = [(c[3], c[4]) for c in candidates[:top_k_stocks] if c[0] == 1]
        if not chosen_pairs:
            chosen_pairs = [(c[3], c[4]) for c in candidates[: min(5, len(candidates))]]

        if chosen_pairs:
            win_ret_df = pd.DataFrame({f"{s}_{h}": ret_map[(s, h)].reindex(win_dates).fillna(0.0) for s, h in chosen_pairs}, index=win_dates)
            win_exp_df = pd.DataFrame({f"{s}_{h}": exp_map[(s, h)].reindex(win_dates).fillna(0.0) for s, h in chosen_pairs}, index=win_dates)
            active_mask = (win_exp_df > 0.05).astype(float)
            active_on_day = ((active_mask > 0) | (active_mask.shift(1).fillna(0.0) > 0)).astype(float)
            n_active = active_on_day.sum(axis=1).clip(lower=1.0)
            slot_w = 1.0 / max_slots
            slot_scale = np.minimum(slot_w, 1.0 / n_active)
            win_port_ret = (win_ret_df.div(0.95) * active_on_day).mul(slot_scale, axis=0).sum(axis=1)
            win_port_exp = (active_mask.sum(axis=1) * slot_w).clip(upper=1.0)
            oos_returns.append(win_port_ret)
            oos_exposures.append(win_port_exp)

            win_end_dt = win_dates[-1]
            for s, h in chosen_pairs:
                tr = per_stock_all_horizons[s][h].trades
                if not tr.empty:
                    exit_dts = pd.to_datetime(tr["exit_date"])
                    sub_tr = tr[(exit_dts >= win_start) & (exit_dts <= win_end_dt)]
                    if not sub_tr.empty:
                        oos_trades.append(sub_tr)
        else:
            oos_returns.append(pd.Series(0.0, index=win_dates))
            oos_exposures.append(pd.Series(0.0, index=win_dates))

        idx = end_idx

    if not oos_returns:
        return {}, []

    full_ret = pd.concat(oos_returns)
    full_exp = pd.concat(oos_exposures)
    wf_eq = 1_000_000.0 * (1.0 + full_ret).cumprod()
    wf_trades = pd.concat(oos_trades, ignore_index=True) if oos_trades else pd.DataFrame()
    wf_metrics = _compute_metrics(wf_eq, wf_trades, 1_000_000.0, full_exp)
    wf_curve = [{"time": dt.strftime("%Y-%m-%d"), "equity": round(float(v), 2)} for dt, v in wf_eq.items()]
    return wf_metrics, wf_curve


def screen_high_winrate_stocks(
    ohlcv_map: dict[str, pd.DataFrame],
    name_map: Optional[dict[str, str]] = None,
    min_win_rate_pct: float = 50.0,
    min_trades: int = 4,
    horizon_filter: Optional[HorizonType] = None,
    sector_map: Optional[dict[str, dict[str, str]]] = None,
    hot_sector_filter: bool = False,
    atr_pct_min: float = 0.022,
    fee_discount: float = 0.28,
    tax_rate: float = 0.003,
    slippage_bps: float = 5.0,
) -> dict:
    """Screen a large universe across short/medium/long horizons and build a combined portfolio."""
    name_map = name_map or {}
    sector_map = sector_map or {}
    market_breadth = compute_universe_breadth(ohlcv_map)
    sector_ranks = compute_causal_sector_ranks(ohlcv_map, sector_map) if (hot_sector_filter or sector_map) else {}
    ret60_ranks = compute_causal_ret60_ranks(ohlcv_map) if hot_sector_filter else {}
    pit_masks = compute_pit_top100_mask(ohlcv_map, top_k=min(100, len(ohlcv_map))) if hot_sector_filter else {}
    has_chips = (
        sum(1 for df in ohlcv_map.values() if "Trust_Net" in df.columns and df["Trust_Net"].tail(20).abs().sum() > 0)
        >= max(5, len(ohlcv_map) // 5)
    )
    horizon_buckets: dict[HorizonType, list[HorizonBacktestResult]] = {"short": [], "medium": [], "long": []}
    per_stock_all_horizons: dict[str, dict[HorizonType, HorizonBacktestResult]] = {}
    qualified_rows = []
    all_rows = []

    for sym, df in ohlcv_map.items():
        if len(df) < 130:
            continue
        feats = compute_horizon_features(
            df,
            market_breadth=market_breadth,
            sector_rank=sector_ranks.get(sym),
            ret60_rank=ret60_ranks.get(sym),
            pit_top100=pit_masks.get(sym),
            require_hot_sector_vol=hot_sector_filter,
            require_trust_acc=bool(hot_sector_filter and has_chips),
            atr_pct_min=atr_pct_min,
        )
        best_h, per_h = select_best_horizon(
            sym,
            df,
            precomputed=feats,
            fee_discount=fee_discount,
            tax_rate=tax_rate,
            slippage_bps=slippage_bps,
        )
        per_stock_all_horizons[sym] = per_h
        for h, res in per_h.items():
            horizon_buckets[h].append(res)

        chosen = per_h[horizon_filter] if horizon_filter else per_h[best_h]
        m = chosen.metrics
        oos = chosen.oos_metrics
        sec_info = sector_map.get(sym, {})
        sec_name = sec_info.get("name", "") if isinstance(sec_info, dict) else str(sec_info or "")
        last_sec_rk = round(float(feats["Sector_Rank"].iloc[-1]) * 100.0, 1) if "Sector_Rank" in feats else 50.0
        last_atr_pct = round(float(feats["ATR_Pct"].iloc[-1]) * 100.0, 2) if "ATR_Pct" in feats else 0.0
        last_trust_pct = round(float(feats["Trust_20D_Ratio"].iloc[-1]) * 100.0, 3) if "Trust_20D_Ratio" in feats else 0.0
        row = {
            "symbol": sym,
            "name": name_map.get(sym, sym),
            "sector_name": sec_name,
            "sector_rank_pct": last_sec_rk,
            "atr_pct": last_atr_pct,
            "trust_20d_ratio_pct": last_trust_pct,
            "best_horizon": chosen.horizon,
            "horizon_label": HORIZON_SPECS[chosen.horizon].label,
            "win_rate_pct": m.get("win_rate_pct", 0.0),
            "oos_win_rate_pct": oos.get("win_rate_pct", 0.0),
            "wilson_lb_pct": chosen.wilson_lb_pct,
            "total_trades": m.get("total_trades", 0),
            "profit_factor": m.get("profit_factor", 0.0),
            "cagr_pct": m.get("cagr_pct", 0.0),
            "max_drawdown_pct": m.get("max_drawdown_pct", 0.0),
            "avg_hold_days": m.get("avg_hold_days", 0.0),
            "next_action": chosen.next_action,
            "open_position": chosen.open_position,
        }
        all_rows.append(row)
        if (
            row["win_rate_pct"] >= min_win_rate_pct
            and row["total_trades"] >= min_trades
            and row["profit_factor"] >= 1.05
        ):
            qualified_rows.append(row)

    qualified_rows.sort(
        key=lambda r: (r["oos_win_rate_pct"] >= 50.0, r["wilson_lb_pct"], r["win_rate_pct"], r["profit_factor"]),
        reverse=True,
    )
    all_rows.sort(key=lambda r: (r["wilson_lb_pct"], r["win_rate_pct"]), reverse=True)

    # Aggregate Short vs Medium vs Long comparison across the entire scanned universe
    horizon_summary = []
    for h in ("short", "medium", "long"):
        bucket = horizon_buckets[h]
        all_trades = pd.concat([r.trades for r in bucket if not r.trades.empty], ignore_index=True) if bucket else pd.DataFrame()
        n_tr = len(all_trades)
        wins = int((all_trades["net_pnl"] > 0).sum()) if n_tr > 0 else 0
        agg_wr = (wins / n_tr * 100.0) if n_tr > 0 else 0.0
        gross_win = float(all_trades.loc[all_trades["net_pnl"] > 0, "net_pnl"].sum()) if n_tr > 0 else 0.0
        gross_loss = abs(float(all_trades.loc[all_trades["net_pnl"] <= 0, "net_pnl"].sum())) if n_tr > 0 else 0.0
        agg_pf = (gross_win / gross_loss) if gross_loss > 1e-8 else (999.0 if gross_win > 0 else 0.0)
        mean_oos_wr = float(np.mean([r.oos_metrics.get("win_rate_pct", 0.0) for r in bucket if r.oos_metrics.get("total_trades", 0) > 0])) if bucket else 0.0
        if np.isnan(mean_oos_wr):
            mean_oos_wr = 0.0
        pct_stocks_above_50 = (
            sum(1 for r in bucket if r.metrics.get("win_rate_pct", 0.0) >= 50.0 and r.metrics.get("total_trades", 0) >= min_trades)
            / max(len(bucket), 1)
            * 100.0
        )
        horizon_summary.append(
            {
                "horizon": h,
                "label": HORIZON_SPECS[h].label,
                "total_trades": n_tr,
                "aggregate_win_rate_pct": round(agg_wr, 2),
                "wilson_lb_pct": round(wilson_lower_bound(wins, n_tr) * 100.0, 2),
                "mean_oos_win_rate_pct": round(mean_oos_wr, 2),
                "aggregate_profit_factor": round(agg_pf, 2),
                "stocks_above_50_pct": round(pct_stocks_above_50, 1),
                "avg_hold_days": round(float(all_trades["hold_days"].mean()), 1) if n_tr > 0 else 0.0,
            }
        )

    horizon_summary.sort(key=lambda x: (x["aggregate_win_rate_pct"] >= 50.0, x["wilson_lb_pct"], x["aggregate_profit_factor"]), reverse=True)
    best_overall_horizon = horizon_summary[0]["horizon"] if horizon_summary else "short"

    # Active slot-allocated portfolio across top qualified high-win-rate stocks (up to 15 candidates, 5 active slots max)
    top_picks = qualified_rows[:15] if qualified_rows else all_rows[:5]
    top_syms = [r["symbol"] for r in top_picks]
    portfolio_curve = []
    portfolio_metrics: dict = {}

    if top_syms:
        chosen_h_map = {r["symbol"]: r["best_horizon"] for r in top_picks}
        per_stock_res = {
            s: run_horizon_backtest(s, ohlcv_map[s], chosen_h_map[s])
            for s in top_syms
            if s in ohlcv_map
        }
        eq_df = pd.DataFrame({s: r.equity_curve["equity"] for s, r in per_stock_res.items()}).ffill().dropna()
        exp_df = pd.DataFrame({s: r.equity_curve["exposure"] for s, r in per_stock_res.items()}).reindex(eq_df.index).fillna(0.0)
        if not eq_df.empty:
            daily_ret = eq_df.pct_change().fillna(0.0)
            active_mask = (exp_df > 0.05).astype(float)
            # Detect days with active return (including exit day where exp drops to 0)
            active_on_day = ((active_mask > 0) | (active_mask.shift(1).fillna(0.0) > 0)).astype(float)
            n_active = active_on_day.sum(axis=1).clip(lower=1.0)
            # Allocate 20% equity per active stock (up to 5 slots), scaling cleanly when >5 are active
            slot_scale = np.minimum(0.20, 1.0 / n_active)
            # Normalize single-stock equity return (~95% cash deployment) to 100% slot deployment
            port_ret = (daily_ret.div(0.95) * active_on_day).mul(slot_scale, axis=0).sum(axis=1)
            combined_eq = 1_000_000.0 * (1.0 + port_ret).cumprod()
            combined_exp = (active_mask.sum(axis=1) * 0.20).clip(upper=1.0)
            combined_trades = pd.concat([r.trades for r in per_stock_res.values() if not r.trades.empty], ignore_index=True)
            portfolio_metrics = _compute_metrics(combined_eq, combined_trades, 1_000_000.0, combined_exp)
            portfolio_curve = [
                {"time": dt.strftime("%Y-%m-%d"), "equity": round(float(val), 2)}
                for dt, val in combined_eq.items()
            ]

    wf_metrics, wf_curve = run_rolling_walkforward_portfolio(per_stock_all_horizons)

    return {
        "scanned_count": len(ohlcv_map),
        "qualified_count": len(qualified_rows),
        "best_overall_horizon": best_overall_horizon,
        "horizon_summary": horizon_summary,
        "qualified_stocks": qualified_rows if qualified_rows else all_rows[:15],
        "portfolio_metrics": portfolio_metrics,
        "portfolio_equity_curve": portfolio_curve,
        "walkforward_metrics": wf_metrics,
        "walkforward_equity_curve": wf_curve,
    }
