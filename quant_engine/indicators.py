"""Causal quantitative indicators, DFA-1 Hurst exponent, and cross-sectional alpha scoring."""

from __future__ import annotations

import numpy as np
import pandas as pd


def compute_dfa_hurst(log_prices: np.ndarray) -> float:
    """Estimate Hurst exponent via 1st-order Detrended Fluctuation Analysis (DFA-1).

    Uses cumulative demeaned log-returns (detrended log-price profile) across scales
    n in {4, 6, 8, 12, 16, 24}. Returns 0.5 if series is too short or degenerate.
    """
    n_pts = len(log_prices)
    if n_pts < 40:
        return 0.5

    log_ret = np.diff(log_prices)
    if np.allclose(log_ret, 0.0) or np.std(log_ret) < 1e-10:
        return 0.5

    profile = np.cumsum(log_ret - np.mean(log_ret))
    scales = [s for s in (4, 6, 8, 12, 16, 24) if s <= len(profile) // 2]
    if len(scales) < 3:
        return 0.5

    fluctuations = []
    valid_scales = []
    for box in scales:
        n_boxes = len(profile) // box
        if n_boxes < 2:
            continue
        trimmed = profile[: n_boxes * box].reshape(n_boxes, box)
        x = np.arange(box, dtype=np.float64)
        x_mean = x.mean()
        x_var = np.sum((x - x_mean) ** 2)
        # Vectorized OLS linear detrend per box
        y_mean = trimmed.mean(axis=1, keepdims=True)
        slope = np.sum((trimmed - y_mean) * (x - x_mean), axis=1, keepdims=True) / x_var
        trend = y_mean + slope * (x - x_mean)
        rms = float(np.sqrt(np.mean((trimmed - trend) ** 2)))
        if rms > 1e-12:
            fluctuations.append(rms)
            valid_scales.append(box)

    if len(valid_scales) < 3:
        return 0.5

    hurst = float(np.polyfit(np.log(valid_scales), np.log(fluctuations), 1)[0])
    return float(np.clip(hurst, 0.05, 0.99))


def compute_stock_features(
    df: pd.DataFrame,
    mom_period: int = 20,
    hurst_window: int = 60,
    atr_period: int = 14,
) -> pd.DataFrame:
    """Compute strictly causal technical, fractal, and chip features on an OHLCV DataFrame."""
    data = df.copy()
    close = data["Close"].astype(float)
    high = data["High"].astype(float)
    low = data["Low"].astype(float)
    vol = data["Volume"].astype(float)

    prev_close = close.shift(1)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    data["ATR"] = tr.rolling(atr_period).mean()
    data["ATR_Short"] = tr.rolling(5).mean()
    data["VCP_Ratio"] = data["ATR_Short"] / (data["ATR"] + 1e-8)

    log_close = np.log(close.clip(lower=1e-6))
    log_ret = log_close.diff()
    period_ret = log_close - log_close.shift(mom_period)
    period_vol = log_ret.rolling(mom_period).std() * np.sqrt(mom_period)
    data["Risk_Adj_Mom"] = period_ret / (period_vol + 1e-6)

    data["SMA_20"] = close.rolling(20).mean()
    data["SMA_60"] = close.rolling(60).mean()
    data["Above_SMA60"] = (close > data["SMA_60"]).astype(float)

    data["Highest_High"] = high.rolling(mom_period).max().shift(1)
    data["Vol_SMA20"] = vol.rolling(20).mean().shift(1)
    data["Vol_Ratio"] = vol / (data["Vol_SMA20"] + 1.0)
    data["Turnover_NTD"] = close * vol
    data["Avg_Turnover_20D"] = data["Turnover_NTD"].rolling(20).mean().shift(1)

    trust_net = data["Trust_Net"].astype(float) if "Trust_Net" in data.columns else pd.Series(0.0, index=data.index)
    foreign_net = data["Foreign_Net"].astype(float) if "Foreign_Net" in data.columns else pd.Series(0.0, index=data.index)
    avg_vol = vol.rolling(20).mean().clip(lower=1.0)
    data["Chip_Flow_5D"] = (trust_net.rolling(5).sum() + 0.5 * foreign_net.rolling(5).sum()) / avg_vol

    hurst_vals = np.full(len(data), np.nan)
    log_vals = log_close.to_numpy()
    for i in range(hurst_window, len(log_vals)):
        hurst_vals[i] = compute_dfa_hurst(log_vals[i - hurst_window : i + 1])
    data["Hurst"] = hurst_vals

    # Causal breakout + trend + chip raw score before cross-sectional Z-scoring
    data["Breakout_Flag"] = (close >= data["Highest_High"]).astype(float)
    data["Raw_Score"] = (
        0.45 * data["Risk_Adj_Mom"].clip(-3.0, 5.0)
        + 0.25 * ((data["Hurst"] - 0.5) * 4.0).clip(-1.0, 2.0)
        + 0.15 * (1.0 - data["VCP_Ratio"]).clip(-1.0, 1.0)
        + 0.15 * (data["Chip_Flow_5D"] * 10.0).clip(-2.0, 3.0)
    )
    return data


def compute_composite_score(feature_map: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Build cross-sectional daily Z-score matrix (index=Date, columns=symbols) without look-ahead."""
    raw_panel = pd.DataFrame({sym: df["Raw_Score"] for sym, df in feature_map.items()}).sort_index()
    row_mean = raw_panel.mean(axis=1)
    row_std = raw_panel.std(axis=1).replace(0.0, np.nan)
    z_panel = raw_panel.sub(row_mean, axis=0).div(row_std, axis=0)
    return z_panel.fillna(raw_panel)
