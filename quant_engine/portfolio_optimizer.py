"""Causal Point-in-Time universe filter, Ledoit-Wolf shrinkage risk metrics, and Forward OOS lock."""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
FORWARD_LOCK_PATH = ROOT_DIR / "llm-wiki" / "raw" / "forward_oos_lock.json"


def ledoit_wolf_shrinkage_cov(returns_mat: np.ndarray) -> np.ndarray:
    """Analytical Ledoit-Wolf (2004) shrinkage covariance matrix toward scaled identity target."""
    if returns_mat.ndim != 2:
        return np.eye(1) * 0.0004
    t_obs, n_assets = returns_mat.shape
    if t_obs < 10 or n_assets == 0:
        return np.eye(max(n_assets, 1)) * 0.0004
    x = returns_mat - returns_mat.mean(axis=0, keepdims=True)
    sample_cov = (x.T @ x) / t_obs
    mu = float(np.trace(sample_cov)) / n_assets
    target = mu * np.eye(n_assets)

    delta = sample_cov - target
    delta_sq = float(np.sum(delta * delta))
    if delta_sq <= 1e-16:
        return target

    x2 = x * x
    phi_mat = (x2.T @ x2) / t_obs - (sample_cov * sample_cov)
    phi = float(np.sum(phi_mat))
    shrink = max(0.0, min(1.0, (phi / t_obs) / delta_sq))
    return shrink * target + (1.0 - shrink) * sample_cov


def compute_pit_top100_mask(
    ohlcv_map: dict[str, pd.DataFrame],
    top_k: int = 100,
) -> dict[str, pd.Series]:
    """Compute strictly causal Point-in-Time rolling 20-day turnover rank <= top_k per bar."""
    if not ohlcv_map:
        return {}
    turnover_map = {}
    for sym, df in ohlcv_map.items():
        if df.empty or "Close" not in df.columns or "Volume" not in df.columns:
            continue
        c = df["Close"].astype(float)
        v = df["Volume"].astype(float)
        turnover_map[sym] = (c * v).rolling(20).mean()
    if not turnover_map:
        return {}

    turn_panel = pd.DataFrame(turnover_map).sort_index()
    rank_desc = turn_panel.rank(axis=1, ascending=False, method="min")
    mask_panel = rank_desc <= float(top_k)
    return {sym: mask_panel[sym].fillna(False) for sym in mask_panel.columns}


def compute_lw_portfolio_risk_metrics(
    ohlcv_map: dict[str, pd.DataFrame],
    symbols: list[str],
    weights: list[float],
    window: int = 60,
) -> dict:
    """Estimate portfolio annualized volatility & diversification ratio using Ledoit-Wolf shrinkage."""
    valid_pairs = [(s, float(w)) for s, w in zip(symbols, weights) if s in ohlcv_map and not ohlcv_map[s].empty and w > 0]
    if not valid_pairs:
        return {"ann_vol_pct": 0.0, "diversification_ratio": 1.0, "assets": 0}
    syms = [p[0] for p in valid_pairs]
    w_vec = np.array([p[1] for p in valid_pairs], dtype=float)
    ret_df = pd.DataFrame({s: ohlcv_map[s]["Close"].astype(float).pct_change() for s in syms}).dropna().tail(window)
    if len(ret_df) < 15:
        return {"ann_vol_pct": 0.0, "diversification_ratio": 1.0, "assets": len(syms)}

    cov = ledoit_wolf_shrinkage_cov(ret_df.to_numpy())
    port_var = float(w_vec.T @ cov @ w_vec)
    port_vol = float(np.sqrt(max(port_var, 0.0)) * np.sqrt(252.0))
    indiv_vols = np.sqrt(np.maximum(np.diag(cov), 1e-10)) * np.sqrt(252.0)
    weighted_sum_vol = float(np.sum(w_vec * indiv_vols))
    div_ratio = round(weighted_sum_vol / port_vol, 2) if port_vol > 1e-8 else 1.0
    return {
        "ann_vol_pct": round(port_vol * 100.0, 2),
        "diversification_ratio": div_ratio,
        "assets": len(syms),
    }


def compute_lw_position_multiplier(
    ohlcv_map: dict[str, pd.DataFrame],
    held_symbols: list[str],
    candidate_symbol: str,
    window: int = 60,
    target_ann_vol: float = 0.42,
    min_mult: float = 0.72,
    max_mult: float = 1.25,
) -> tuple[float, float, float]:
    """Return (weight_multiplier, ann_vol_pct, avg_shrunk_corr) via Ledoit-Wolf shrinkage covariance."""
    if candidate_symbol not in ohlcv_map or ohlcv_map[candidate_symbol].empty:
        return 1.0, 0.0, 0.0
    ordered = [s for s in held_symbols if s != candidate_symbol and s in ohlcv_map and not ohlcv_map[s].empty]
    active = ordered + [candidate_symbol]
    ret_df = (
        pd.DataFrame({s: ohlcv_map[s]["Close"].astype(float).pct_change() for s in active})
        .dropna()
        .tail(window)
    )
    if len(ret_df) < 20:
        return 1.0, 0.0, 0.0

    cov = ledoit_wolf_shrinkage_cov(ret_df.to_numpy())
    vols = np.sqrt(np.maximum(np.diag(cov), 1e-10)) * np.sqrt(252.0)
    c_idx = len(active) - 1
    sig_c = float(vols[c_idx])
    avg_corr = 0.0
    if c_idx > 0:
        corrs = [
            float(cov[c_idx, j] / max(np.sqrt(cov[c_idx, c_idx] * cov[j, j]), 1e-10))
            for j in range(c_idx)
        ]
        avg_corr = float(np.mean(corrs))
    mult = float(np.clip((target_ann_vol / max(sig_c, 0.15)) / (1.0 + 0.30 * max(avg_corr, 0.0)), min_mult, max_mult))
    return round(mult, 3), round(sig_c * 100.0, 1), round(avg_corr, 2)


def record_forward_oos_snapshot(
    spec_config: dict,
    snapshot: Optional[dict] = None,
) -> dict:
    """Create or append to the immutable blind forward-OOS hash lock (2026-12-09+)."""
    FORWARD_LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    cfg_hash = hashlib.sha256(json.dumps(spec_config, sort_keys=True).encode()).hexdigest()[:12]

    if FORWARD_LOCK_PATH.exists():
        data = json.loads(FORWARD_LOCK_PATH.read_text(encoding="utf-8"))
    else:
        data = {
            "lock_version": "trial_15_pit_trust20_inv_atr",
            "locked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "config_hash": cfg_hash,
            "spec_config": spec_config,
            "daily_records": [],
        }

    if snapshot is not None:
        recs = data.setdefault("daily_records", [])
        dt_str = snapshot.get("date")
        if recs and recs[-1].get("date") == dt_str:
            recs[-1] = snapshot
        else:
            recs.append(snapshot)

    FORWARD_LOCK_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data
