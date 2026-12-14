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

    # Quantitative volume-flow, trend-strength, squeeze & risk-adjusted momentum indicators (strictly causal)
    obv_sign = np.sign(close.diff()).fillna(0.0)
    obv = (obv_sign * vol).cumsum()
    vol_ma20 = vol.rolling(20).mean().replace(0.0, np.nan)
    data["OBV_Slope_20"] = ((obv - obv.shift(20)) / (20.0 * vol_ma20)).fillna(0.0)

    hl_span = (high - low).replace(0.0, np.nan)
    mf_mult = ((close - low) - (high - close)) / hl_span
    mf_vol = mf_mult.fillna(0.0) * vol
    vol_sum20 = vol.rolling(20).sum().replace(0.0, np.nan)
    data["CMF_20"] = (mf_vol.rolling(20).sum() / vol_sum20).fillna(0.0)

    tp = (high + low + close) / 3.0
    rmf = tp * vol
    tp_diff = tp.diff()
    pos_mf = pd.Series(np.where(tp_diff > 0, rmf, 0.0), index=data.index)
    neg_mf = pd.Series(np.where(tp_diff < 0, rmf, 0.0), index=data.index)
    mfr = pos_mf.rolling(14).sum() / neg_mf.rolling(14).sum().replace(0.0, np.nan)
    data["MFI_14"] = (100.0 - 100.0 / (1.0 + mfr)).fillna(50.0)

    up_move = high.diff()
    dn_move = -low.diff()
    plus_dm = pd.Series(np.where((up_move > dn_move) & (up_move > 0), up_move, 0.0), index=data.index)
    minus_dm = pd.Series(np.where((dn_move > up_move) & (dn_move > 0), dn_move, 0.0), index=data.index)
    tr_adx = pd.concat(
        [(high - low).abs(), (high - close.shift(1)).abs(), (low - close.shift(1)).abs()],
        axis=1,
    ).max(axis=1)
    atr14 = tr_adx.ewm(alpha=1.0 / 14.0, adjust=False).mean().replace(0.0, np.nan)
    plus_di = 100.0 * plus_dm.ewm(alpha=1.0 / 14.0, adjust=False).mean() / atr14
    minus_di = 100.0 * minus_dm.ewm(alpha=1.0 / 14.0, adjust=False).mean() / atr14
    dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan)
    data["ADX_14"] = dx.ewm(alpha=1.0 / 14.0, adjust=False).mean().fillna(20.0)
    data["DI_Spread"] = (plus_di - minus_di).fillna(0.0)

    hi_252 = high.rolling(252, min_periods=60).max().replace(0.0, np.nan)
    data["Dist_52W_High"] = (close / hi_252 - 1.0).fillna(-0.2)

    sma20 = close.rolling(20).mean()
    std20 = close.rolling(20).std()
    bb_width = (4.0 * std20) / sma20.replace(0.0, np.nan)
    kc_width = (3.0 * atr14) / sma20.replace(0.0, np.nan)
    data["BB_KC_Ratio"] = (bb_width / kc_width.replace(0.0, np.nan)).fillna(1.2)

    ret60_raw = close.pct_change(60)
    ret20_raw = close.pct_change(20)
    vol20_scaled = close.pct_change().rolling(20).std() * math.sqrt(60.0)
    data["Ret60"] = ret60_raw.fillna(0.0)
    data["Ret20"] = ret20_raw.fillna(0.0)
    data["Sharpe_Mom_60"] = (ret60_raw / vol20_scaled.replace(0.0, np.nan)).fillna(0.0)
    data["SMA_200"] = close.rolling(200).mean()
    # Strictly causal B5 breakout & anti-exhaustion features (T close -> T+1 open)
    data["High_60_Prev"] = high.shift(1).rolling(60, min_periods=40).max()
    data["Vol_Ratio_20"] = (vol / vol.shift(1).rolling(20, min_periods=10).mean().replace(0.0, np.nan)).fillna(1.0)
    data["Bias_60"] = (close / data["EMA_60"].replace(0.0, np.nan) - 1.0).fillna(0.0)
    vol_5 = vol.rolling(5, min_periods=3).sum().replace(0.0, np.nan)
    if "Trust_Net" in data.columns:
        tr5_r = (data["Trust_Net"].astype(float).rolling(5, min_periods=1).sum() / vol_5).fillna(0.0)
    else:
        tr5_r = pd.Series(0.0, index=data.index)
    if "Foreign_Net" in data.columns:
        fr5_r = (data["Foreign_Net"].astype(float).rolling(5, min_periods=1).sum() / vol_5).fillna(0.0)
    else:
        fr5_r = pd.Series(0.0, index=data.index)
    data["Trust_5D_Ratio"] = tr5_r
    data["Insti_5D_Ratio"] = tr5_r + fr5_r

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
    med_pre = (
        breadth_ok
        & (data["EMA_20"] > data["EMA_60"])
        & (data["EMA_20_Slope"] > 0)
        & (data["SMA_120_Slope"] > 0)
        & pullback_band
        & ((data["Z_5"] <= -0.35) | (data["RSI_3"] <= 45.0))
        & data["Stabilized"]
        & data["ATR"].notna()
    )
    long_pre = (
        breadth_ok
        & (close > data["SMA_120"])
        & (data["EMA_20"] > data["EMA_60"])
        & (data["EMA_60"] > data["SMA_120"])
        & (data["EMA_20_Slope"] > 0)
        & ((data["RSI_3"] <= 48.0) | (data["Z_5"] <= -0.25))
        & data["Stabilized"]
        & data["ATR"].notna()
    )

    # Evaluate causal DFA Hurst only on candidate bars + final bar (identical signals, ~6x faster)
    log_close = np.log(close.clip(lower=1e-6))
    hurst_vals = np.full(len(data), np.nan)
    log_vals = log_close.to_numpy()
    need_hurst = (med_pre | long_pre).to_numpy(dtype=bool, copy=True)
    if len(need_hurst) > hurst_window:
        need_hurst[-1] = True
    for i in np.flatnonzero(need_hurst):
        if i >= hurst_window:
            hurst_vals[i] = compute_dfa_hurst(log_vals[i - hurst_window : i + 1])
    data["Hurst"] = hurst_vals

    data["Sig_medium"] = med_pre & (data["Hurst"] >= 0.48)
    data["Sig_long"] = long_pre & (data["Hurst"] >= 0.52)
    return data


def compute_causal_vpvr_poc(
    df: pd.DataFrame,
    end_idx: int,
    window: int = 90,
    n_bins: int = 20,
) -> Optional[float]:
    """Compute strictly causal rolling Volume Profile POC price at bar index `end_idx`."""
    if df.empty or end_idx < 19 or end_idx >= len(df):
        return None
    start_idx = max(0, end_idx - window + 1)
    sub = df.iloc[start_idx : end_idx + 1]
    h = sub["High"].to_numpy(dtype=float)
    l = sub["Low"].to_numpy(dtype=float)
    c = sub["Close"].to_numpy(dtype=float)
    v = sub["Volume"].to_numpy(dtype=float)
    lo_w = float(np.nanmin(l))
    hi_w = float(np.nanmax(h))
    if not (math.isfinite(lo_w) and math.isfinite(hi_w)) or hi_w <= lo_w + 1e-8:
        last_c = float(c[-1])
        return last_c if math.isfinite(last_c) else None

    tp = (h + l + c) / 3.0
    valid = np.isfinite(tp) & np.isfinite(v) & (v > 0)
    if not np.any(valid):
        return None
    hist, edges = np.histogram(tp[valid], bins=n_bins, range=(lo_w, hi_w), weights=v[valid])
    max_b = int(np.argmax(hist))
    return float(0.5 * (edges[max_b] + edges[max_b + 1]))


def compute_vpvr_poc_dist_series(
    df: pd.DataFrame,
    atr_series: Optional[pd.Series] = None,
    eval_mask: Optional[pd.Series] = None,
    window: int = 90,
    n_bins: int = 20,
) -> pd.Series:
    """Compute `(Close - POC_90) / ATR` strictly causally, evaluating only bars where `eval_mask` is True."""
    out = pd.Series(np.nan, index=df.index, dtype=float)
    if df.empty:
        return out
    if atr_series is None:
        close = df["Close"].astype(float)
        prev_c = close.shift(1)
        tr = pd.concat(
            [df["High"].astype(float) - df["Low"].astype(float), (df["High"].astype(float) - prev_c).abs(), (df["Low"].astype(float) - prev_c).abs()],
            axis=1,
        ).max(axis=1)
        atr_series = tr.rolling(14).mean()
    else:
        atr_series = atr_series.reindex(df.index)

    if eval_mask is not None:
        mask_arr = eval_mask.reindex(df.index).fillna(False).to_numpy(dtype=bool)
        indices = np.flatnonzero(mask_arr)
    else:
        indices = np.arange(19, len(df))

    closes = df["Close"].to_numpy(dtype=float)
    atrs = atr_series.to_numpy(dtype=float)
    for idx in indices:
        if idx < 19 or not math.isfinite(atrs[idx]) or atrs[idx] <= 0:
            continue
        poc = compute_causal_vpvr_poc(df, int(idx), window=window, n_bins=n_bins)
        if poc is not None:
            out.iloc[idx] = (closes[idx] - poc) / atrs[idx]
    return out


def passes_wave_entry_gate(row: pd.Series, *, is_us: bool, is_wave: bool) -> bool:
    """Extra market-specific entry gate for wave_compound (TW Ret60>=0.80 reverted after 2026 fresh-start drop)."""
    return True


def score_wave_candidate(
    row: pd.Series,
    *,
    is_us: bool = False,
    is_wave: bool = True,
    vpvr_bonus: bool = True,
    poc_dist_atr: Optional[float] = None,
) -> float:
    """Shared cross-sectional candidate ranking score across live paper trading, replay, and AI optimizer."""
    ret60_rk = float(row.get("Ret60_Rank", 0.5))
    sec_rk = float(row.get("Sector_Rank", 0.5))
    z5 = float(row["Z_5"]) if pd.notna(row.get("Z_5")) else 0.0
    er20 = float(row["Efficiency_20"]) if pd.notna(row.get("Efficiency_20")) else 0.0
    trust20 = float(row.get("Trust_20D_Ratio", 0.0))
    score = (
        ret60_rk * (40.0 if is_wave else 10.0)
        + sec_rk * (30.0 if is_wave else 35.0)
        + (-z5) * 10.0
        + er20 * 15.0
        + (0.0 if is_us else float(np.clip(trust20 * 200.0, -5.0, 10.0)))
    )
    if is_us and is_wave:
        if vpvr_bonus and poc_dist_atr is not None and math.isfinite(poc_dist_atr) and 0.0 <= poc_dist_atr <= 1.8:
            score += 15.0
        atr_pct_raw = float(row["ATR_Pct"]) if pd.notna(row.get("ATR_Pct")) else 0.0
        score += float(np.clip(atr_pct_raw * 100.0, 0.0, 6.0)) * 4.0
    return float(score)


def compute_wave_trail_params(
    *,
    is_us: bool,
    entry_price: float,
    entry_atr: float,
    cur_atr: float,
    max_price: float,
    breadth: float,
) -> tuple[float, float, float]:
    """Return `(be_mult, trail_mult, trail_atr_unit)` for US (EntATR + NoSqz>=15%) vs TW (CurATR)."""
    be_mult = 0.9 if is_us else 1.2
    max_ret = ((max_price - entry_price) / entry_price) if entry_price > 0 else 0.0
    trail_mult = 3.2 if (breadth >= 0.55 or (is_us and max_ret >= 0.15)) else 2.2
    trail_atr_unit = entry_atr if is_us else (cur_atr if cur_atr > 0 else entry_atr)
    return be_mult, trail_mult, trail_atr_unit


def should_veto_wave_stop_by_ema20(
    *,
    is_us: bool,
    entry_price: float,
    entry_atr: float,
    max_price: float,
    close_price: float,
    ema20: Optional[float],
) -> bool:
    """TW wave_compound moat: once peak gain >= +1.5 ATR, keep riding while Close >= EMA_20."""
    if is_us or ema20 is None or not math.isfinite(float(ema20)):
        return False
    return (max_price - entry_price) >= 1.5 * entry_atr and close_price >= float(ema20)


def compute_spy_ema50_gate(
    spy_df: Optional[pd.DataFrame],
    fallback_ohlcv_map: Optional[dict[str, pd.DataFrame]] = None,
) -> pd.Series:
    """Return causal boolean Series (Date -> SPY Close >= EMA50), falling back to equal-weight index if offline."""
    if spy_df is not None and not spy_df.empty and "Close" in spy_df.columns:
        close = spy_df["Close"].astype(float).sort_index()
        ema50 = close.ewm(span=50, adjust=False).mean()
        return close >= ema50
    if fallback_ohlcv_map:
        closes = [df["Close"].astype(float) for df in fallback_ohlcv_map.values() if not df.empty and "Close" in df.columns]
        if closes:
            panel = pd.concat(closes, axis=1).sort_index()
            eq_idx = (1.0 + panel.pct_change().mean(axis=1).fillna(0.0)).cumprod() * 100.0
            ema50 = eq_idx.ewm(span=50, adjust=False).mean()
            return eq_idx >= ema50
    return pd.Series(dtype=bool)


def rank_protected_momentum_candidates(
    ohlcv_map: dict[str, pd.DataFrame],
    eval_dt: pd.Timestamp,
    *,
    breadth_val: float,
    spy_ok: bool,
    top_k: int = 3,
) -> list[dict]:
    """Screen causal Biweekly Protected Long Momentum (Close>SMA200, SPY>=EMA50 & Breadth>=50%, 0.6*Ret60+0.4*Ret20 + 0.6*Dist_52W_High)."""
    if (not spy_ok) or float(breadth_val) < 0.50:
        return []
    ranked: list[dict] = []
    for sym, df in ohlcv_map.items():
        if df.empty:
            continue
        sub = df.loc[:eval_dt]
        if len(sub) < 200:
            continue
        closes = sub["Close"].astype(float)
        c_now = float(closes.iloc[-1])
        sma200 = float(closes.iloc[-200:].mean())
        if not (math.isfinite(c_now) and math.isfinite(sma200) and c_now > sma200 and c_now > 0):
            continue
        c_60 = float(closes.iloc[-61])
        c_20 = float(closes.iloc[-21])
        if c_60 <= 0 or c_20 <= 0:
            continue
        ret60 = c_now / c_60 - 1.0
        ret20 = c_now / c_20 - 1.0
        highs = sub["High"].astype(float)
        lows = sub["Low"].astype(float)
        hi_252 = float(highs.iloc[-min(252, len(highs)) :].max())
        dist_52w = (c_now / hi_252 - 1.0) if (math.isfinite(hi_252) and hi_252 > 0) else -0.2
        prev_c = closes.shift(1)
        tr = pd.concat([(highs - lows).abs(), (highs - prev_c).abs(), (lows - prev_c).abs()], axis=1).max(axis=1)
        atr = float(tr.ewm(alpha=1.0 / 14.0, adjust=False).mean().iloc[-1])
        if not (math.isfinite(atr) and atr > 0):
            atr = c_now * 0.03
        score = (ret60 * 0.6 + ret20 * 0.4) + float(np.clip(dist_52w, -0.30, 0.0)) * 0.6
        ranked.append(
            {
                "symbol": sym,
                "score": float(score),
                "ret60_pct": round(ret60 * 100.0, 2),
                "ret20_pct": round(ret20 * 100.0, 2),
                "dist_52w_high_pct": round(dist_52w * 100.0, 1),
                "close": round(c_now, 2),
                "atr": round(atr, 2),
            }
        )
    ranked.sort(key=lambda x: x["score"], reverse=True)
    return ranked[:top_k]


def compute_wave_max_hold_days(
    *,
    is_us: bool,
    entry_price: float,
    close_price: float,
    ema20: Optional[float],
) -> int:
    """US winner-only time-exit extension (exp-023 US-A: +899.5% -> +1011.0% / PF 3.65 / MDD unchanged -23.4%):
    US leaders with >= +15% gain holding above EMA20 keep riding up to 120 trading days instead of forced 60d exit.
    """
    if is_us and entry_price > 0 and (close_price / entry_price - 1.0) >= 0.15 and ema20 is not None and close_price >= ema20:
        return 120
    return 60


def passes_tw_medquant_entry(row: pd.Series) -> bool:
    """Strictly causal TW MedQuant entry gate with Anti-Exhaustion Bias60<=45% + ATR%>=2.5% convexity guard (exp-023 TW-B)."""
    atr_v = row.get("ATR")
    close_v = row.get("Close")
    ema20 = row.get("EMA_20")
    ema60 = row.get("EMA_60")
    if any(pd.isna(v) for v in (atr_v, close_v, ema20, ema60)):
        return False
    if float(atr_v) <= 0 or float(close_v) <= 0:
        return False
    if (float(atr_v) / float(close_v)) < 0.025:
        return False
    if not bool(row.get("Pit_Top100", True)):
        return False
    bias60 = float(row.get("Bias_60", (float(close_v) / max(float(ema60), 1e-6) - 1.0)))
    return (
        float(close_v) > float(ema20)
        and float(ema20) > float(ema60)
        and float(row.get("ADX_14", 0.0)) >= 20.0
        and float(row.get("CMF_20", 0.0)) > 0.0
        and float(row.get("Dist_52W_High", -1.0)) >= -0.15
        and float(row.get("RSI_3", 100.0)) <= 45.0
        and bias60 <= 0.45
    )


def score_tw_medquant_candidate(row: pd.Series) -> float:
    """Rank TW MedQuant pullback-momentum setups strictly causally at T close."""
    sm60 = float(row.get("Sharpe_Mom_60", 0.0)) if pd.notna(row.get("Sharpe_Mom_60")) else 0.0
    cmf = float(row.get("CMF_20", 0.0)) if pd.notna(row.get("CMF_20")) else 0.0
    adx = float(row.get("ADX_14", 20.0)) if pd.notna(row.get("ADX_14")) else 20.0
    d52 = float(row.get("Dist_52W_High", -0.15)) if pd.notna(row.get("Dist_52W_High")) else -0.15
    return sm60 * 30.0 + cmf * 40.0 + adx * 0.5 + d52 * 20.0


def passes_tw_breakout_b5_entry(row: pd.Series) -> bool:
    """Strictly causal TW B5_Brd55 Parabolic Breakout gate (exp-021: +1335.8% / PF 3.74 / MDD -24.9% standalone)."""
    atr_v = row.get("ATR")
    close_v = row.get("Close")
    ema20 = row.get("EMA_20")
    ema60 = row.get("EMA_60")
    h60 = row.get("High_60_Prev")
    if any(pd.isna(v) for v in (atr_v, close_v, ema20, ema60, h60)):
        return False
    if float(atr_v) <= 0 or float(close_v) <= 0:
        return False
    if not bool(row.get("Pit_Top100", True)):
        return False
    tr5 = float(row.get("Trust_5D_Ratio", 0.0)) if pd.notna(row.get("Trust_5D_Ratio")) else 0.0
    in5 = float(row.get("Insti_5D_Ratio", 0.0)) if pd.notna(row.get("Insti_5D_Ratio")) else 0.0
    cmf = float(row.get("CMF_20", 0.0)) if pd.notna(row.get("CMF_20")) else 0.0
    flow_ok = (tr5 > 0.0) or (in5 > 0.0) or (cmf > 0.0)
    bias60 = float(row.get("Bias_60", (float(close_v) / max(float(ema60), 1e-6) - 1.0)))
    return (
        float(close_v) > float(h60)
        and float(close_v) > float(ema20)
        and float(ema20) > float(ema60)
        and float(row.get("Dist_52W_High", -1.0)) >= -0.03
        and float(row.get("Vol_Ratio_20", 0.0)) >= 1.4
        and float(row.get("ADX_14", 0.0)) >= 18.0
        and float(row.get("Sector_Rank", 0.5)) >= 0.65
        and flow_ok
        and bias60 <= 0.28
    )


def score_tw_breakout_b5_candidate(row: pd.Series) -> float:
    """Rank TW B5 Parabolic Breakout setups strictly causally at T close."""
    sm60 = float(row.get("Sharpe_Mom_60", 0.0)) if pd.notna(row.get("Sharpe_Mom_60")) else 0.0
    vol_r = float(row.get("Vol_Ratio_20", 1.0)) if pd.notna(row.get("Vol_Ratio_20")) else 1.0
    sec_rk = float(row.get("Sector_Rank", 0.5)) if pd.notna(row.get("Sector_Rank")) else 0.5
    d52 = float(row.get("Dist_52W_High", -0.05)) if pd.notna(row.get("Dist_52W_High")) else -0.05
    er20 = float(row.get("Efficiency_20", 0.0)) if pd.notna(row.get("Efficiency_20")) else 0.0
    bb_kc = float(row.get("BB_KC_Ratio", 1.2)) if pd.notna(row.get("BB_KC_Ratio")) else 1.2
    return sm60 * 25.0 + vol_r * 10.0 + sec_rk * 25.0 + d52 * 40.0 + er20 * 15.0 + (10.0 if bb_kc < 1.15 else 0.0)


def compute_stock_entry_diagnostic(
    h_feats: pd.DataFrame,
    *,
    chosen_res: "HorizonBacktestResult",
    is_us: bool,
    ref_price: Optional[float] = None,
    market_breadth_pct: Optional[float] = None,
) -> dict:
    """Compute 6-item structural pass rate, condition-matched buy-now forward win rates (5/10/20d), and stop/target blueprint."""
    if h_feats.empty:
        return {}
    lr = h_feats.iloc[-1]
    close_v = float(lr.get("Close", 0.0))
    px = float(ref_price) if (ref_price is not None and math.isfinite(ref_price) and ref_price > 0) else close_v
    ema20_v = float(lr.get("EMA_20", 0.0)) if pd.notna(lr.get("EMA_20")) else 0.0
    ema60_v = float(lr.get("EMA_60", 0.0)) if pd.notna(lr.get("EMA_60")) else 0.0
    ema20_slope = float(lr.get("EMA_20_Slope", 0.0)) if pd.notna(lr.get("EMA_20_Slope")) else 0.0
    adx_v = float(lr.get("ADX_14", 20.0)) if pd.notna(lr.get("ADX_14")) else 20.0
    cmf_v = float(lr.get("CMF_20", 0.0)) if pd.notna(lr.get("CMF_20")) else 0.0
    d52_v = float(lr.get("Dist_52W_High", -0.2)) if pd.notna(lr.get("Dist_52W_High")) else -0.2
    z5_v = float(lr.get("Z_5", 0.0)) if pd.notna(lr.get("Z_5")) else 0.0
    rsi3_v = float(lr.get("RSI_3", 50.0)) if pd.notna(lr.get("RSI_3")) else 50.0
    er20_v = float(lr.get("Efficiency_20", 0.0)) if pd.notna(lr.get("Efficiency_20")) else 0.0
    stab_ok = bool(lr.get("Stabilized", False))
    atr_raw = lr.get("ATR")
    atr_v = float(atr_raw) if (pd.notna(atr_raw) and float(atr_raw) > 0) else max(px * 0.025, 0.01)

    uptrend_ok = close_v > ema20_v and ema20_v > ema60_v and ema20_slope > 0
    adx_ok = adx_v >= 20.0
    cmf_ok = cmf_v > 0.0
    high_ok = d52_v >= -0.15
    pullback_ok = (z5_v <= -0.75) or (rsi3_v <= 45.0)
    quality_ok = (er20_v >= 0.20) and stab_ok

    checks = [
        {
            "label": "多頭均線排列",
            "passed": uptrend_ok,
            "value": f"收 {close_v:.2f} / 20E {ema20_v:.2f} / 60E {ema60_v:.2f}",
            "threshold": "收盤 > EMA20 > EMA60 且斜率 > 0",
        },
        {
            "label": "趨勢動能強度",
            "passed": adx_ok,
            "value": f"ADX {adx_v:.1f}",
            "threshold": "ADX ≥ 20",
        },
        {
            "label": "主力資金流入",
            "passed": cmf_ok,
            "value": f"CMF {cmf_v:+.3f}",
            "threshold": "CMF > 0",
        },
        {
            "label": "高檔無套牢區",
            "passed": high_ok,
            "value": f"距52W高 {d52_v * 100.0:+.1f}%",
            "threshold": "≥ -15%",
        },
        {
            "label": "短線拉回買點",
            "passed": pullback_ok,
            "value": f"RSI3 {rsi3_v:.1f} / Z5 {z5_v:+.2f}",
            "threshold": "RSI3 ≤ 45 或 Z5 ≤ -0.75",
        },
        {
            "label": "止穩與路徑效率",
            "passed": quality_ok,
            "value": f"ER20 {er20_v:.2f} / {'已止穩' if stab_ok else '未止穩'}",
            "threshold": "ER20 ≥ 0.20 且 K棒止穩",
        },
    ]
    passed_cnt = sum(1 for c in checks if c["passed"])
    pass_rate_pct = round(passed_cnt / len(checks) * 100.0, 1)

    # Condition-matched historical forward win rate (strictly causal on this stock's past bars)
    closes_arr = h_feats["Close"].to_numpy(dtype=float)
    ema20_arr = h_feats["EMA_20"].to_numpy(dtype=float)
    ema60_arr = h_feats["EMA_60"].to_numpy(dtype=float)
    rsi3_arr = h_feats["RSI_3"].to_numpy(dtype=float)

    if close_v > ema20_v and ema20_v > ema60_v:
        if rsi3_v <= 45.0:
            state_label = "多頭排列・短線拉回黃金區 (RSI3 ≤ 45)"
            mask = (closes_arr > ema20_arr) & (ema20_arr > ema60_arr) & (rsi3_arr <= 45.0)
        elif rsi3_v <= 75.0:
            state_label = "多頭排列・趨勢中段整理區 (RSI3 45–75)"
            mask = (closes_arr > ema20_arr) & (ema20_arr > ema60_arr) & (rsi3_arr > 45.0) & (rsi3_arr <= 75.0)
        else:
            state_label = "多頭排列・短線過熱追高區 (RSI3 > 75)"
            mask = (closes_arr > ema20_arr) & (ema20_arr > ema60_arr) & (rsi3_arr > 75.0)
    elif close_v >= ema60_v:
        state_label = "季線之上・均線震盪整理區"
        mask = (closes_arr >= ema60_arr) & ~((closes_arr > ema20_arr) & (ema20_arr > ema60_arr))
    else:
        state_label = "空頭結構・股價位於季線(60EMA)之下"
        mask = closes_arr < ema60_arr

    rt_cost = 0.0010 if is_us else 0.0048
    n_bars = len(closes_arr)
    sample_idxs: list[int] = []
    last_pick = -10
    for idx in range(60, max(60, n_bars - 21)):
        if mask[idx] and (idx - last_pick) >= 5:
            sample_idxs.append(idx)
            last_pick = idx

    def _fwd_stats(horizon_d: int) -> tuple[float, float, int]:
        rets = []
        for idx in sample_idxs:
            if idx + horizon_d < n_bars and closes_arr[idx] > 0:
                r = (closes_arr[idx + horizon_d] / closes_arr[idx] - 1.0) - rt_cost
                if math.isfinite(r):
                    rets.append(r)
        if not rets:
            return 0.0, 0.0, 0
        wins = sum(1 for r in rets if r > 0)
        return round(wins / len(rets) * 100.0, 1), round(float(np.mean(rets)) * 100.0, 2), wins

    wr5, avg5, _ = _fwd_stats(5)
    wr10, avg10, wins10 = _fwd_stats(10)
    wr20, avg20, _ = _fwd_stats(20)
    lb10 = round(wilson_lower_bound(wins10, len(sample_idxs)) * 100.0, 1) if sample_idxs else 0.0

    # Buy-now risk/reward price blueprint
    be_mult = 0.9 if is_us else 1.2
    stop_p = round(max(px - 2.2 * atr_v, 0.01), 2)
    cat_p = round(max(px - 3.0 * atr_v, 0.01), 2)
    be_p = round(px + be_mult * atr_v, 2)
    tgt_p = round(px + 2.0 * atr_v, 2)
    stop_pct = round((stop_p / px - 1.0) * 100.0, 2) if px > 0 else 0.0
    cat_pct = round((cat_p / px - 1.0) * 100.0, 2) if px > 0 else 0.0
    be_pct = round((be_p / px - 1.0) * 100.0, 2) if px > 0 else 0.0
    tgt_pct = round((tgt_p / px - 1.0) * 100.0, 2) if px > 0 else 0.0

    breadth_blocked = (market_breadth_pct is not None) and (market_breadth_pct < 40.0)
    bo_breadth_ok = (market_breadth_pct is None) or (market_breadth_pct >= 55.0)
    h60_raw = lr.get("High_60_Prev")
    h60_v = float(h60_raw) if pd.notna(h60_raw) else float("nan")
    vol_r_v = float(lr.get("Vol_Ratio_20", 1.0)) if pd.notna(lr.get("Vol_Ratio_20")) else 1.0
    bias60_v = float(lr.get("Bias_60", (close_v / max(ema60_v, 1e-6) - 1.0)))
    tr5_v = float(lr.get("Trust_5D_Ratio", 0.0)) if pd.notna(lr.get("Trust_5D_Ratio")) else 0.0
    in5_v = float(lr.get("Insti_5D_Ratio", 0.0)) if pd.notna(lr.get("Insti_5D_Ratio")) else 0.0
    bo_flow_ok = (cmf_v > 0.0) if is_us else ((tr5_v > 0.0) or (in5_v > 0.0) or (cmf_v > 0.0))
    bo_price_ok = math.isfinite(h60_v) and close_v > h60_v and close_v > ema20_v > ema60_v
    bo_high_ok = d52_v >= -0.03
    bo_vol_ok = vol_r_v >= 1.4
    bo_adx_ok = adx_v >= 18.0
    bo_bias_ok = bias60_v <= 0.28
    bo_checks = [
        {
            "label": "創 60 日新高多頭",
            "passed": bo_price_ok,
            "value": f"收 {close_v:.2f} / 60高 {h60_v:.2f}" if math.isfinite(h60_v) else f"收 {close_v:.2f}",
            "threshold": "收盤 > 前60日高且 >20E>60E",
        },
        {
            "label": "貼近 52 週新高",
            "passed": bo_high_ok,
            "value": f"距52W高 {d52_v * 100.0:+.1f}%",
            "threshold": "≥ -3%（無套牢）",
        },
        {
            "label": "突破放量倍增",
            "passed": bo_vol_ok,
            "value": f"量比 {vol_r_v:.2f}x",
            "threshold": "≥ 1.4x (20日均量)",
        },
        {
            "label": "趨勢動能起揚",
            "passed": bo_adx_ok,
            "value": f"ADX {adx_v:.1f}",
            "threshold": "ADX ≥ 18",
        },
        {
            "label": "機構5日/資金拐點",
            "passed": bo_flow_ok,
            "value": f"CMF {cmf_v:+.2f}" if is_us else f"投信5D {tr5_v*100:+.2f}% / CMF {cmf_v:+.2f}",
            "threshold": "CMF > 0" if is_us else "投信5D/法人5D/CMF > 0",
        },
        {
            "label": "未過度乖離防追高",
            "passed": bo_bias_ok,
            "value": f"季線乖離 {bias60_v * 100.0:+.1f}%",
            "threshold": "Bias60 ≤ +28%",
        },
    ]
    bo_passed = sum(1 for c in bo_checks if c["passed"])
    bo_rate = round(bo_passed / len(bo_checks) * 100.0, 1)
    bo_triggered = (bo_passed == len(bo_checks)) and bo_breadth_ok

    if breadth_blocked:
        verdict = "大盤紅燈封鎖・暫緩追買"
        verdict_tone = "down"
        verdict_reason = (
            f"大盤廣度僅 {market_breadth_pct:.1f}%（低於 40% 安全門檻），即使個股回踩達標 {passed_cnt}/6 或突破達標 {bo_passed}/6，仍建議等廣度回溫再進場。"
        )
    elif (not is_us) and bo_triggered:
        verdict = "B5 強勢起爆突破・符合買點"
        verdict_tone = "up"
        verdict_reason = f"突破引擎 B5 全數達標 ({bo_passed}/6) 且大盤廣度充足，若以現價 {px:.2f} 追擊起爆請嚴守收盤停損 {stop_p:.2f}（{stop_pct:+.1f}%）。"
    elif passed_cnt >= 5 and uptrend_ok and pullback_ok:
        verdict = "回踩結構達標・符合策略買點"
        verdict_tone = "up"
        verdict_reason = f"回踩結構達標 {passed_cnt}/6 且落於拉回區，若以現價 {px:.2f} 進場請嚴守收盤停損 {stop_p:.2f}（{stop_pct:+.1f}%）。"
    elif (not is_us) and bo_passed >= 5 and bo_price_ok:
        verdict = "接近 B5 突破起爆・列入優先觀察"
        verdict_tone = "warn"
        verdict_reason = f"強勢突破結構已達 {bo_passed}/6（{bo_rate:.0f}%），差 1 項即可觸發 B5 突破引擎，留意量能與廣度 ≥ 55%。"
    elif passed_cnt >= 4 and uptrend_ok and (not pullback_ok):
        verdict = "多頭強勢・建議等拉回或突破放量"
        verdict_tone = "warn"
        verdict_reason = (
            f"趨勢結構強（回踩 {passed_cnt}/6 · 突破 {bo_passed}/6），目前 RSI3={rsi3_v:.0f} 偏高；等拉回靠近 20EMA ({ema20_v:.2f}) 或放量創 60 日高再出手。"
        )
    else:
        verdict = "結構未成形・觀望為主"
        verdict_tone = "down"
        verdict_reason = f"目前回踩達標 {passed_cnt}/6、突破達標 {bo_passed}/6，尚未具備高勝率多頭優勢，建議先觀望。"

    return {
        "passed_checks": passed_cnt,
        "total_checks": len(checks),
        "pass_rate_pct": pass_rate_pct,
        "checks": checks,
        "breakout_diagnostic": {
            "passed_checks": bo_passed,
            "total_checks": len(bo_checks),
            "pass_rate_pct": bo_rate,
            "triggered": bo_triggered,
            "breadth_ok": bo_breadth_ok,
            "checks": bo_checks,
        },
        "market_breadth_pct": market_breadth_pct,
        "breadth_gate_blocked": breadth_blocked,
        "verdict": verdict,
        "verdict_tone": verdict_tone,
        "verdict_reason": verdict_reason,
        "buy_now_forward": {
            "state_label": state_label,
            "sample_count": len(sample_idxs),
            "fwd_5d_win_rate_pct": wr5,
            "fwd_5d_avg_return_pct": avg5,
            "fwd_10d_win_rate_pct": wr10,
            "fwd_10d_avg_return_pct": avg10,
            "fwd_10d_wilson_lb_pct": lb10,
            "fwd_20d_win_rate_pct": wr20,
            "fwd_20d_avg_return_pct": avg20,
            "round_trip_cost_pct": round(rt_cost * 100.0, 2),
        },
        "buy_now_plan": {
            "reference_price": round(px, 2),
            "atr": round(atr_v, 2),
            "atr_pct": round((atr_v / px) * 100.0, 2) if px > 0 else 0.0,
            "stop_loss_price": stop_p,
            "stop_loss_pct": stop_pct,
            "catastrophe_stop_price": cat_p,
            "catastrophe_stop_pct": cat_pct,
            "breakeven_trigger_price": be_p,
            "breakeven_trigger_pct": be_pct,
            "target_2atr_price": tgt_p,
            "target_2atr_pct": tgt_pct,
            "suggested_position_pct": 33.0 if is_us else 11.0,
            "strategy_win_rate_pct": round(float(chosen_res.metrics.get("win_rate_pct", 0.0)), 1),
            "strategy_oos_win_rate_pct": round(float(chosen_res.oos_metrics.get("win_rate_pct", 0.0)), 1),
            "strategy_wilson_lb_pct": round(float(chosen_res.wilson_lb_pct), 1),
            "strategy_trades": int(chosen_res.metrics.get("total_trades", 0)),
            "strategy_profit_factor": round(float(chosen_res.metrics.get("profit_factor", 0.0)), 2),
        },
    }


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
    n_bars = len(dates)
    opens = feats["Open"].to_numpy(dtype=float)
    highs = feats["High"].to_numpy(dtype=float)
    lows = feats["Low"].to_numpy(dtype=float)
    closes = feats["Close"].to_numpy(dtype=float)
    atrs = feats["ATR"].to_numpy(dtype=float)
    ema10s = feats["EMA_10"].to_numpy(dtype=float)
    sigs = feats[sig_col].to_numpy(dtype=bool)
    risk_offs = feats["Market_Risk_Off"].to_numpy(dtype=bool) if "Market_Risk_Off" in feats.columns else np.zeros(n_bars, dtype=bool)
    date_strs = [dt.strftime("%Y-%m-%d") for dt in dates]

    eq_arr = np.empty(n_bars, dtype=float)
    exp_arr = np.empty(n_bars, dtype=float)
    trades = []
    markers = []
    stop_line = []
    check_risk_off = horizon in ("medium", "long")
    ratchet_trigger = spec.ratchet_trigger_atr
    trail_atr_mult = spec.trail_atr
    target_atr_mult = spec.target_atr
    exit_ema10 = spec.exit_on_ema10_reversion
    max_hold = spec.max_hold_days
    stop_atr_mult = spec.stop_atr

    for i in range(n_bars):
        o = opens[i]
        h = highs[i]
        l = lows[i]
        close_p = closes[i]
        prev_close = closes[i - 1] if i > 0 else o
        t_str = date_strs[i]

        # 1. Execute queued exit at T Open
        if i > 0 and pending_sell_reason is not None and shares > 0:
            locked_dn = (
                prev_close > 0.0
                and not math.isnan(prev_close)
                and math.isclose(o, h, rel_tol=1e-4)
                and math.isclose(h, l, rel_tol=1e-4)
                and ((o - prev_close) / prev_close <= -0.095)
            )
            if not locked_dn:
                fill_p = o * (1.0 - slip)
                revenue = shares * fill_p * (1.0 - sell_fee)
                net_pnl = revenue - entry_cost
                ret_pct = (revenue / entry_cost - 1.0) * 100.0 if entry_cost > 0 else 0.0
                cash += revenue
                trades.append(
                    {
                        "symbol": symbol,
                        "horizon": horizon,
                        "entry_date": entry_date.strftime("%Y-%m-%d") if entry_date else "",
                        "exit_date": t_str,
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
                        "time": t_str,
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
            locked_up = (
                prev_close > 0.0
                and not math.isnan(prev_close)
                and math.isclose(o, h, rel_tol=1e-4)
                and math.isclose(h, l, rel_tol=1e-4)
                and ((o - prev_close) / prev_close >= 0.095)
            )
            if not locked_up:
                fill_p = o * (1.0 + slip)
                prev_atr = atrs[i - 1]
                if fill_p > 0.0 and not math.isnan(prev_atr) and prev_atr > 0.0:
                    buy_shares = int((cash * 0.95) // (fill_p * (1.0 + buy_fee)))
                    if buy_shares > 0:
                        cost = buy_shares * fill_p * (1.0 + buy_fee)
                        if cost <= cash:
                            cash -= cost
                            shares = buy_shares
                            entry_price = fill_p
                            entry_cost = cost
                            entry_date = dates[i]
                            entry_atr = prev_atr
                            trail_stop = fill_p - stop_atr_mult * prev_atr
                            hold_days = 0
                            markers.append(
                                {
                                    "time": t_str,
                                    "position": "belowBar",
                                    "color": "#ef5350",
                                    "shape": "arrowUp",
                                    "text": f"買進 {fill_p:.1f}",
                                }
                            )
            pending_buy = False

        # 3. Close evaluation (strictly causal)
        raw_atr = atrs[i]
        atr_val = raw_atr if not math.isnan(raw_atr) else entry_atr
        if shares > 0:
            hold_days += 1
            if (close_p - entry_price) >= ratchet_trigger * entry_atr:
                breakeven_floor = entry_price * (1.0 + buy_fee + sell_fee + 0.002)
                if breakeven_floor > trail_stop:
                    trail_stop = breakeven_floor

            if trail_atr_mult is not None and atr_val > 0.0:
                chandelier = close_p - trail_atr_mult * atr_val
                if chandelier > trail_stop:
                    trail_stop = chandelier

            stop_line.append({"time": t_str, "value": round(trail_stop, 2)})

            if pending_sell_reason is None:
                if close_p < trail_stop:
                    pending_sell_reason = "STOP_RATCHET"
                elif check_risk_off and risk_offs[i]:
                    pending_sell_reason = "MACRO_RISK_OFF"
                elif target_atr_mult is not None and (close_p - entry_price) >= target_atr_mult * entry_atr:
                    pending_sell_reason = "TARGET_PROFIT"
                elif exit_ema10 and hold_days >= 2 and close_p >= ema10s[i] and (close_p >= entry_price * 1.016):
                    pending_sell_reason = "EMA10_REVERT"
                elif hold_days >= max_hold:
                    pending_sell_reason = "TIME_EXIT"
        else:
            pending_buy = bool(sigs[i])

        pos_val = shares * close_p
        total_eq = cash + pos_val
        eq_arr[i] = round(total_eq, 2)
        exp_arr[i] = (pos_val / total_eq) if total_eq > 0.0 else 0.0

    eq_df = pd.DataFrame({"equity": eq_arr, "exposure": exp_arr}, index=dates)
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


def compute_return_priority_score(
    *,
    cagr_pct: float,
    total_return_pct: float,
    profit_factor: float,
    oos_win_rate_pct: float,
    sharpe: float,
    last_feat: Optional[pd.Series] = None,
) -> float:
    """Blend backtest-validated expectancy with current causal trend/flow strength (long-only)."""
    capped_pf = min(max(float(profit_factor), 0.0), 6.0)
    base = (
        float(np.clip(cagr_pct, -20.0, 80.0)) * 0.45
        + float(np.clip(total_return_pct, -30.0, 250.0)) * 0.08
        + capped_pf * 5.0
        + (float(oos_win_rate_pct) - 50.0) * 0.25
        + float(np.clip(sharpe, -2.0, 4.0)) * 4.0
    )
    if last_feat is None:
        return round(base, 2)

    ret60_pct = float(last_feat.get("Ret60", 0.0)) * 100.0
    sm60 = float(last_feat.get("Sharpe_Mom_60", 0.0))
    cmf = float(last_feat.get("CMF_20", 0.0))
    adx = float(last_feat.get("ADX_14", 20.0))
    h52_pct = float(last_feat.get("Dist_52W_High", -0.2)) * 100.0
    close_p = float(last_feat.get("Close", 0.0))
    ema20 = float(last_feat.get("EMA_20", close_p)) if pd.notna(last_feat.get("EMA_20")) else close_p

    # Discount stale historical backtest CAGR when the stock is currently in a broken downtrend / post-split cliff
    broken_trend = ret60_pct < -15.0 or h52_pct < -35.0
    base_eff = base * (0.35 if broken_trend else 1.0)

    trend_adj = (
        float(np.clip(ret60_pct, -20.0, 60.0)) * 0.35
        + float(np.clip(sm60, -1.5, 4.0)) * 3.0
        + float(np.clip(cmf, -0.4, 0.4)) * 15.0
        + (3.0 if adx >= 18.0 else 0.0)
        + float(np.clip(h52_pct, -30.0, 0.0)) * 0.25
    )
    downtrend_penalty = 20.0 if broken_trend else (10.0 if (ret60_pct < -5.0 or (ema20 > 0 and close_p < ema20)) else 0.0)
    return round(base_eff + trend_adj - downtrend_penalty, 2)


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
    feats_map: Optional[dict[str, pd.DataFrame]] = None,
    sort_by: Literal["return_priority", "win_rate"] = "win_rate",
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

        # Score every (sym, horizon) strictly using closed trades & indicators strictly BEFORE win_start
        candidates: list[tuple[int, float, float, str, HorizonType]] = []
        for sym, h_map in per_stock_all_horizons.items():
            live_ok = True
            live_bonus = 0.0
            if sort_by == "return_priority" and feats_map and sym in feats_map:
                prior_f = feats_map[sym].loc[feats_map[sym].index < win_start]
                if not prior_f.empty:
                    r_now = prior_f.iloc[-1]
                    c_now = float(r_now["Close"])
                    ema20 = float(r_now["EMA_20"]) if pd.notna(r_now["EMA_20"]) else c_now
                    ret60_pct = float(r_now.get("Ret60", 0.0)) * 100.0
                    h52 = float(r_now.get("Dist_52W_High", -0.2))
                    adx = float(r_now.get("ADX_14", 20.0))
                    cmf = float(r_now.get("CMF_20", 0.0))
                    sm60 = float(r_now.get("Sharpe_Mom_60", 0.0))
                    live_ok = (c_now > ema20 * 0.96) and (ret60_pct > -5.0) and (h52 >= -0.25)
                    live_bonus = (
                        float(np.clip(ret60_pct, -10.0, 50.0)) * 0.35
                        + float(np.clip(sm60, 0.0, 4.0)) * 4.0
                        + float(np.clip(cmf, -0.3, 0.3)) * 15.0
                        + (3.0 if adx >= 18.0 else 0.0)
                    )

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
                pf_past = min((g_win / g_loss) if g_loss > 1e-8 else (8.0 if g_win > 0 else 0.0), 8.0)
                lb_past = wilson_lower_bound(wins_past, n_past) * 100.0
                qualified = int(wr_past >= min_past_win_rate and n_past >= min_past_trades and pf_past >= min_past_pf)
                if sort_by == "return_priority":
                    mean_ret_past = float(past_tr["return_pct"].mean()) if "return_pct" in past_tr else 0.0
                    total_past_ret = float((past_tr["net_pnl"].sum() / 1_000_000.0) * 100.0)
                    prio_past = total_past_ret * 0.6 + mean_ret_past * 2.5 + pf_past * 4.0 + (wr_past - 50.0) * 0.2 + live_bonus * 0.3
                    score_key = (qualified, prio_past, pf_past, sym, h)
                else:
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
    sort_by: Literal["return_priority", "win_rate"] = "return_priority",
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
    feats_cache: dict[str, pd.DataFrame] = {}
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
        feats_cache[sym] = feats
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
        last_row = feats.iloc[-1]
        last_sec_rk = round(float(last_row.get("Sector_Rank", 0.5)) * 100.0, 1)
        last_atr_pct = round(float(last_row.get("ATR_Pct", 0.0)) * 100.0, 2)
        last_trust_pct = round(float(last_row.get("Trust_20D_Ratio", 0.0)) * 100.0, 3)
        cagr_v = float(m.get("cagr_pct", 0.0))
        tot_ret_v = float(m.get("total_return_pct", 0.0))
        pf_v = float(m.get("profit_factor", 0.0))
        oos_wr_v = float(oos.get("win_rate_pct", 0.0))
        sharpe_v = float(m.get("sharpe", 0.0))
        prio_score = compute_return_priority_score(
            cagr_pct=cagr_v,
            total_return_pct=tot_ret_v,
            profit_factor=pf_v,
            oos_win_rate_pct=oos_wr_v,
            sharpe=sharpe_v,
            last_feat=last_row,
        )
        row = {
            "symbol": sym,
            "name": name_map.get(sym, sym),
            "sector_name": sec_name,
            "sector_rank_pct": last_sec_rk,
            "atr_pct": last_atr_pct,
            "trust_20d_ratio_pct": last_trust_pct,
            "ret60_pct": round(float(last_row.get("Ret60", 0.0)) * 100.0, 1),
            "adx_14": round(float(last_row.get("ADX_14", 20.0)), 1),
            "cmf_20": round(float(last_row.get("CMF_20", 0.0)), 3),
            "obv_slope_20": round(float(last_row.get("OBV_Slope_20", 0.0)), 3),
            "mfi_14": round(float(last_row.get("MFI_14", 50.0)), 1),
            "dist_52w_high_pct": round(float(last_row.get("Dist_52W_High", -0.2)) * 100.0, 1),
            "bb_kc_ratio": round(float(last_row.get("BB_KC_Ratio", 1.2)), 2),
            "sharpe_mom_60": round(float(last_row.get("Sharpe_Mom_60", 0.0)), 2),
            "best_horizon": chosen.horizon,
            "horizon_label": HORIZON_SPECS[chosen.horizon].label,
            "win_rate_pct": m.get("win_rate_pct", 0.0),
            "oos_win_rate_pct": oos_wr_v,
            "wilson_lb_pct": chosen.wilson_lb_pct,
            "total_trades": m.get("total_trades", 0),
            "profit_factor": pf_v,
            "cagr_pct": cagr_v,
            "total_return_pct": tot_ret_v,
            "sharpe": sharpe_v,
            "return_priority_score": prio_score,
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

    if sort_by == "return_priority":
        qualified_rows.sort(
            key=lambda r: (r["return_priority_score"], r["cagr_pct"], r["profit_factor"], r["wilson_lb_pct"]),
            reverse=True,
        )
        all_rows.sort(key=lambda r: (r["return_priority_score"], r["cagr_pct"]), reverse=True)
    else:
        qualified_rows.sort(
            key=lambda r: (
                r["oos_win_rate_pct"] >= 50.0,
                r["wilson_lb_pct"],
                r["total_trades"] >= 8,
                r["win_rate_pct"],
                r["profit_factor"],
            ),
            reverse=True,
        )
        all_rows.sort(
            key=lambda r: (r["wilson_lb_pct"], r["total_trades"] >= 8, r["win_rate_pct"]),
            reverse=True,
        )

    latest_breadth_val = float(market_breadth.iloc[-1]) if not market_breadth.empty else 0.5
    latest_breadth_pct = round(latest_breadth_val * 100.0, 1)
    breadth_gate_blocked = latest_breadth_val < 0.40
    close_dates = [f.index[-1] for f in feats_cache.values() if not f.empty]
    analysis_close_date = max(close_dates).strftime("%Y-%m-%d") if close_dates else None

    # Near-miss watchlist: top stocks closest to triggering tomorrow BUY once breadth >= 40%
    near_miss_pool = []
    row_by_sym = {r["symbol"]: r for r in all_rows}
    for sym, feats in feats_cache.items():
        if feats.empty or sym not in row_by_sym:
            continue
        r_info = row_by_sym[sym]
        if r_info.get("next_action") and r_info["next_action"].get("action") == "BUY":
            continue
        lr = feats.iloc[-1]
        close_v = float(lr.get("Close", 0.0))
        ema20_v = float(lr.get("EMA_20", 0.0)) if pd.notna(lr.get("EMA_20")) else 0.0
        ema60_v = float(lr.get("EMA_60", 0.0)) if pd.notna(lr.get("EMA_60")) else 0.0
        ema20_slope = float(lr.get("EMA_20_Slope", 0.0)) if pd.notna(lr.get("EMA_20_Slope")) else 0.0
        adx_v = float(lr.get("ADX_14", 0.0)) if pd.notna(lr.get("ADX_14")) else 0.0
        cmf_v = float(lr.get("CMF_20", 0.0)) if pd.notna(lr.get("CMF_20")) else 0.0
        d52_v = float(lr.get("Dist_52W_High", -1.0)) if pd.notna(lr.get("Dist_52W_High")) else -1.0
        z5_v = float(lr.get("Z_5", 0.0)) if pd.notna(lr.get("Z_5")) else 0.0
        rsi3_v = float(lr.get("RSI_3", 50.0)) if pd.notna(lr.get("RSI_3")) else 50.0
        er20_v = float(lr.get("Efficiency_20", 0.0)) if pd.notna(lr.get("Efficiency_20")) else 0.0
        stab_ok = bool(lr.get("Stabilized", False))

        uptrend_ok = close_v > ema20_v and ema20_v > ema60_v and ema20_slope > 0
        trend_str_ok = adx_v >= 20.0
        flow_ok = cmf_v > 0.0
        near_high_ok = d52_v >= -0.15
        pullback_ok = (z5_v <= -0.75) or (rsi3_v <= 45.0)
        quality_ok = (er20_v >= 0.20) and stab_ok

        stock_checks = [
            (uptrend_ok, "差多頭排列(收盤>EMA20>EMA60)"),
            (trend_str_ok, f"差趨勢強度(ADX {adx_v:.0f}<20)"),
            (flow_ok, f"差資金流入(CMF {cmf_v:+.2f}<=0)"),
            (near_high_ok, f"差距52W高({d52_v*100:.0f}%<-15%)"),
            (pullback_ok, f"差短線拉回(RSI3 {rsi3_v:.0f}>45)"),
            (quality_ok, "差K棒止穩/路徑效率"),
        ]
        passed_cnt = sum(1 for ok, _ in stock_checks if ok)
        missing = [msg for ok, msg in stock_checks if not ok]
        if breadth_gate_blocked:
            missing.insert(0, f"大盤廣度 {latest_breadth_pct:.1f}% < 40% 紅燈鎖")
        if passed_cnt < 3:
            continue
        near_miss_pool.append(
            {
                "symbol": sym,
                "name": r_info["name"],
                "sector_name": r_info.get("sector_name", ""),
                "best_horizon": r_info["best_horizon"],
                "close": round(close_v, 2),
                "passed_checks": passed_cnt,
                "total_checks": 6,
                "missing_reasons": missing[:3],
                "win_rate_pct": r_info["win_rate_pct"],
                "wilson_lb_pct": r_info["wilson_lb_pct"],
                "total_trades": r_info["total_trades"],
                "adx_14": round(adx_v, 1),
                "cmf_20": round(cmf_v, 3),
                "dist_52w_high_pct": round(d52_v * 100.0, 1),
                "rsi_3": round(rsi3_v, 1),
            }
        )
    near_miss_pool.sort(
        key=lambda x: (x["passed_checks"], x["wilson_lb_pct"], x["adx_14"], x["cmf_20"]),
        reverse=True,
    )
    near_miss_candidates = near_miss_pool[:8]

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

    wf_metrics, wf_curve = run_rolling_walkforward_portfolio(
        per_stock_all_horizons,
        feats_map=feats_cache,
        sort_by=sort_by,
    )

    return {
        "scanned_count": len(ohlcv_map),
        "qualified_count": len(qualified_rows),
        "sort_by": sort_by,
        "market_breadth_pct": latest_breadth_pct,
        "breadth_gate_blocked": breadth_gate_blocked,
        "analysis_close_date": analysis_close_date,
        "near_miss_candidates": near_miss_candidates,
        "best_overall_horizon": best_overall_horizon,
        "horizon_summary": horizon_summary,
        "qualified_stocks": qualified_rows if qualified_rows else all_rows[:15],
        "portfolio_metrics": portfolio_metrics,
        "portfolio_equity_curve": portfolio_curve,
        "walkforward_metrics": wf_metrics,
        "walkforward_equity_curve": wf_curve,
    }
