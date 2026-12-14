"""Strict In-Sample / Sealed Out-of-Sample audit engine with conservative costs, bad-weather stress tests, and trial registry."""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from quant_engine.backtester import _compute_metrics
from quant_engine.data_sources import fetch_liquid_tw_universe, fetch_universe_histories
from quant_engine.portfolio_optimizer import compute_lw_position_multiplier, compute_pit_top100_mask
from quant_engine.strategies import (
    HORIZON_SPECS,
    HorizonSpec,
    HorizonType,
    compute_causal_ret60_ranks,
    compute_causal_sector_ranks,
    compute_horizon_features,
    compute_universe_breadth,
    run_horizon_backtest,
    run_rolling_walkforward_portfolio,
    wilson_lower_bound,
)
from quant_engine.us_market import fetch_us_sector_map

ROOT_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT_DIR / "llm-wiki" / "raw"
TRIAL_REGISTRY_PATH = RAW_DIR / "trial_registry.json"
SEALED_LOCK_PATH = RAW_DIR / "sealed_oos_lock.json"
US_SEALED_LOCK_PATH = RAW_DIR / "us_sealed_oos_lock.json"

# Conservative retail Taiwan equity friction:
# 0.1425% * 0.60 buy + (0.1425% * 0.60 + 0.30%) sell + 15 bps slippage/spread per side = ~0.771% round-trip
CONSERVATIVE_COSTS = {
    "fee_discount": 0.60,
    "tax_rate": 0.003,
    "slippage_bps": 15.0,
}

# Economic justification for every rule (auditable & non-noise)
RULE_JUSTIFICATIONS = {
    "drift_filter": "EMA_20 > EMA_60 & SMA_120 slope > 0: 對應台股投信與外資數週至數月的連續建倉漂移，順主趨勢做回檔避免逆勢接刀。",
    "ou_pullback": "Z_5 <= -0.75 | RSI_3 <= 35: 短線散戶獲利了結或隔日沖賣壓造成的短期負偏離，在主趨勢向上時具備均值回歸條件勝率。",
    "stabilized_bar": "Close >= Open 或收盤位置 >= 55%: 確認當日收盤前已有實質買盤吸收賣壓，避免在無承接的連續長黑中進場。",
    "efficiency_ratio": "ER_20 >= 0.20 (短線): 排除高低震盪無方向性的盤整絞肉盤，減少被 0.77% 保守摩擦成本來回磨損。",
    "breakeven_ratchet": "浮盈達觸發倍數 ATR 後將停損鎖在進場成本+雙邊稅費滑價之上: 防止已獲利部位在震盪中回吐成虧損單。",
    "market_breadth_gate": "全市場站上 60 日均線家數比例 >= 40%: 避免在 2022 系統性空頭與外資全面提款期間逆勢接刀，將資金保留至廣度修復。",
    "conservative_costs": "手續費 6 折 + 0.3% 證交稅 + 單邊 15 bps 買賣價差/滑價（雙邊總成本約 0.77%），確保策略不是靠低估成本製造假象。",
}


def exact_binomial_pvalue(wins: int, total: int, p0: float = 0.50) -> float:
    """One-sided exact binomial test p-value for H0: p <= p0 vs H1: p > p0."""
    if total <= 0 or wins <= 0:
        return 1.0
    if wins > total:
        return 0.0
    # Use normal approximation with continuity correction for large N to avoid float overflow
    if total > 500:
        mean = total * p0
        std = math.sqrt(total * p0 * (1.0 - p0))
        z = (wins - 0.5 - mean) / max(std, 1e-9)
        return 0.5 * math.erfc(z / math.sqrt(2.0))
    prob = sum(math.comb(total, k) * (p0 ** k) * ((1.0 - p0) ** (total - k)) for k in range(wins, total + 1))
    return min(1.0, max(0.0, prob))


def _one_sided_t_pvalue(t_stat: float, df: int) -> float:
    """Wallace approximation for one-sided Student-t tail P(T >= t_stat)."""
    if df <= 0:
        return 1.0
    if t_stat <= 0.0:
        z_abs = math.sqrt(df * math.log(1.0 + (t_stat * t_stat) / df)) * (1.0 - 1.0 / (4.0 * df + 1.0))
        return min(1.0, 1.0 - 0.5 * math.erfc(z_abs / math.sqrt(2.0)))
    z_abs = math.sqrt(df * math.log(1.0 + (t_stat * t_stat) / df)) * (1.0 - 1.0 / (4.0 * df + 1.0))
    return max(0.0, min(1.0, 0.5 * math.erfc(z_abs / math.sqrt(2.0))))


def compute_trade_statistical_audit(
    returns_pct: list[float] | np.ndarray,
    total_trials: int = 1,
    seed: int = 42,
    n_boot: int = 2000,
) -> dict:
    """Compute Expectancy t-stat, Wallace p-value, Bootstrap 95% CI, Binomial p-value, Wilson LB, and FDR p-value."""
    arr = np.asarray(list(returns_pct), dtype=float)
    arr = arr[np.isfinite(arr)]
    n = int(len(arr))
    if n == 0:
        return {
            "total_trades": 0,
            "wins": 0,
            "win_rate_pct": 0.0,
            "wilson_lb_pct": 0.0,
            "binomial_p_value": 1.0,
            "mean_return_pct": 0.0,
            "std_return_pct": 0.0,
            "t_stat": 0.0,
            "t_p_value": 1.0,
            "fdr_p_value": 1.0,
            "total_trials": max(int(total_trials), 1),
            "boot_ci_low_pct": 0.0,
            "boot_ci_high_pct": 0.0,
            "significant_at_5pct": False,
        }

    wins = int((arr > 0.0).sum())
    wr = wins / n * 100.0
    wilson_lb = wilson_lower_bound(wins, n) * 100.0
    binom_p = exact_binomial_pvalue(wins, n, 0.50)

    mean_r = float(arr.mean())
    std_r = float(arr.std(ddof=1)) if n > 1 else 0.0
    t_stat = (mean_r / (std_r / math.sqrt(n))) if (n > 1 and std_r > 1e-9) else 0.0
    t_p = _one_sided_t_pvalue(t_stat, max(n - 1, 1)) if n > 1 else 1.0

    # Deterministic Bootstrap 95% CI for mean trade return
    if n >= 2:
        rng = np.random.default_rng(seed)
        idx = rng.integers(0, n, size=(n_boot, n))
        boot_means = arr[idx].mean(axis=1)
        ci_low, ci_high = np.percentile(boot_means, [2.5, 97.5])
    else:
        ci_low, ci_high = mean_r, mean_r

    # Multiple-testing adjustment across total recorded experiments (worst-case rank=1 Bonferroni / BH bound)
    m_trials = max(int(total_trials), 1)
    best_raw_p = min(t_p, binom_p)
    fdr_p = min(1.0, best_raw_p * m_trials)

    return {
        "total_trades": n,
        "wins": wins,
        "win_rate_pct": round(wr, 2),
        "wilson_lb_pct": round(wilson_lb, 2),
        "binomial_p_value": round(binom_p, 6),
        "mean_return_pct": round(mean_r, 3),
        "std_return_pct": round(std_r, 3),
        "t_stat": round(t_stat, 3),
        "t_p_value": round(t_p, 6),
        "fdr_p_value": round(fdr_p, 6),
        "total_trials": m_trials,
        "boot_ci_low_pct": round(float(ci_low), 3),
        "boot_ci_high_pct": round(float(ci_high), 3),
        "significant_at_5pct": bool(t_p < 0.05 and float(ci_low) > 0.0),
    }


def register_trial(trial_name: str, phase: str, config_dict: dict, summary: dict) -> int:
    """Append an experiment trial to the immutable trial counter registry and return cumulative count."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    if TRIAL_REGISTRY_PATH.exists():
        registry = json.loads(TRIAL_REGISTRY_PATH.read_text(encoding="utf-8"))
    else:
        # Seed with the 3 prior experiments already logged in llm-wiki/raw/
        registry = {
            "total_trials": 3,
            "trials": [
                {"trial_no": 1, "name": "run_001_baseline", "phase": "exploratory_3y", "timestamp": "2026-12-08T23:14:30"},
                {"trial_no": 2, "name": "run_002_optimized", "phase": "exploratory_3y", "timestamp": "2026-12-08T23:15:41"},
                {"trial_no": 3, "name": "run_003_walkforward", "phase": "exploratory_3y", "timestamp": "2026-12-08T23:20:26"},
            ],
        }

    next_no = int(registry["total_trials"]) + 1
    registry["total_trials"] = next_no
    registry["trials"].append(
        {
            "trial_no": next_no,
            "name": trial_name,
            "phase": phase,
            "timestamp": datetime.now().isoformat(),
            "config_hash": hashlib.sha256(json.dumps(config_dict, sort_keys=True).encode()).hexdigest()[:12],
            "summary": summary,
        }
    )
    TRIAL_REGISTRY_PATH.write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8")
    return next_no


def _evaluate_window_metrics(
    per_stock_all: dict[str, dict[HorizonType, object]],
    start_date: str,
    end_date: str,
) -> dict:
    """Compute horizon & portfolio stats strictly inside [start_date, end_date]."""
    start_ts = pd.Timestamp(start_date)
    end_ts = pd.Timestamp(end_date)

    horizon_stats = []
    for h in ("short", "medium", "long"):
        trades_list = []
        for sym, h_map in per_stock_all.items():
            res = h_map[h]
            tr = res.trades
            if not tr.empty:
                ex = pd.to_datetime(tr["exit_date"])
                en = pd.to_datetime(tr["entry_date"])
                sub = tr[(en >= start_ts) & (ex <= end_ts)]
                if not sub.empty:
                    trades_list.append(sub)

        all_tr = pd.concat(trades_list, ignore_index=True) if trades_list else pd.DataFrame()
        n = len(all_tr)
        wins = int((all_tr["net_pnl"] > 0).sum()) if n > 0 else 0
        wr = (wins / n * 100.0) if n > 0 else 0.0
        g_win = float(all_tr.loc[all_tr["net_pnl"] > 0, "net_pnl"].sum()) if n > 0 else 0.0
        g_loss = abs(float(all_tr.loc[all_tr["net_pnl"] <= 0, "net_pnl"].sum())) if n > 0 else 0.0
        pf = (g_win / g_loss) if g_loss > 1e-8 else (999.0 if g_win > 0 else 0.0)
        pval = exact_binomial_pvalue(wins, n, 0.50)
        horizon_stats.append(
            {
                "horizon": h,
                "label": HORIZON_SPECS[h].label,
                "total_trades": n,
                "sample_adequate": n >= 100,
                "win_rate_pct": round(wr, 2),
                "wilson_lb_pct": round(wilson_lower_bound(wins, n) * 100.0, 2),
                "binomial_p_value": round(pval, 6),
                "profit_factor": round(pf, 2),
                "avg_hold_days": round(float(all_tr["hold_days"].mean()), 1) if n > 0 else 0.0,
            }
        )
    return {"window": f"{start_date} ~ {end_date}", "horizons": horizon_stats}


def _slice_results_for_period(
    ohlcv_map: dict[str, pd.DataFrame],
    eval_start: str,
    eval_end: str,
    warmup_lookback_days: int = 200,
) -> tuple[dict[str, dict[HorizonType, object]], dict]:
    """Run causal backtests with warmup before eval_start, keeping equity/trades strictly in [eval_start, eval_end]."""
    start_ts = pd.Timestamp(eval_start)
    end_ts = pd.Timestamp(eval_end)
    bounded_map = {
        sym: df.loc[df.index <= end_ts].copy()
        for sym, df in ohlcv_map.items()
        if len(df.loc[df.index <= end_ts]) >= 160 and df.loc[df.index <= end_ts].index[-1] >= start_ts
    }
    market_breadth = compute_universe_breadth(bounded_map)
    per_stock_all: dict[str, dict[HorizonType, object]] = {}

    for sym, bounded in bounded_map.items():
        feats = compute_horizon_features(bounded, market_breadth=market_breadth)
        # Slice features starting ~warmup before eval_start so indicators are warm, then filter trades strictly >= eval_start
        h_map = {}
        for h in ("short", "medium", "long"):
            res = run_horizon_backtest(
                sym,
                bounded,
                h,
                fee_discount=CONSERVATIVE_COSTS["fee_discount"],
                tax_rate=CONSERVATIVE_COSTS["tax_rate"],
                slippage_bps=CONSERVATIVE_COSTS["slippage_bps"],
                precomputed=feats,
            )
            # Restrict equity & trades strictly to [eval_start, eval_end] for evaluation
            if not res.trades.empty:
                en = pd.to_datetime(res.trades["entry_date"])
                res.trades = res.trades[en >= start_ts].reset_index(drop=True)
            eq_sub = res.equity_curve.loc[res.equity_curve.index >= start_ts].copy()
            if not eq_sub.empty:
                base_eq = float(eq_sub["equity"].iloc[0])
                if base_eq > 0:
                    eq_sub["equity"] = (eq_sub["equity"] / base_eq) * 1_000_000.0
                res.equity_curve = eq_sub
                res.metrics = _compute_metrics(eq_sub["equity"], res.trades, 1_000_000.0, eq_sub["exposure"])
            h_map[h] = res
        per_stock_all[sym] = h_map

    wf_metrics, wf_curve = run_rolling_walkforward_portfolio(
        per_stock_all,
        warmup_days=min(252, warmup_lookback_days),
        rebalance_days=63,
        top_k_stocks=20,
        max_slots=5,
        min_past_trades=3,
        min_past_win_rate=55.0,
        min_past_pf=1.15,
        allowed_horizons=("short",),
    )
    return per_stock_all, {"walkforward_metrics": wf_metrics, "walkforward_curve": wf_curve}


def run_in_sample_audit(
    ohlcv_map: dict[str, pd.DataFrame],
    is_start: str = "2019-01-01",
    is_end: str = "2023-12-31",
    trial_name: str = "is_2019_2023_conservative",
) -> dict:
    """Run Phase A audit strictly inside In-Sample [2019-2023], never touching >= 2024 data."""
    per_stock_is, wf_bundle = _slice_results_for_period(ohlcv_map, is_start, is_end)

    full_is = _evaluate_window_metrics(per_stock_is, is_start, is_end)
    covid_2020 = _evaluate_window_metrics(per_stock_is, "2020-01-01", "2020-06-30")
    bear_2022 = _evaluate_window_metrics(per_stock_is, "2022-01-01", "2022-10-31")

    # Compute 2022 bear market portfolio drawdown/return from IS walk-forward curve
    wf_curve = wf_bundle["walkforward_curve"]
    bear_2022_port = {}
    if wf_curve:
        wf_df = pd.DataFrame(wf_curve)
        wf_df["dt"] = pd.to_datetime(wf_df["time"])
        sub22 = wf_df[(wf_df["dt"] >= "2022-01-01") & (wf_df["dt"] <= "2022-10-31")]
        if len(sub22) >= 10:
            eq22 = sub22.set_index("dt")["equity"]
            roll_m = eq22.cummax()
            mdd22 = float(((eq22 - roll_m) / roll_m).min() * 100.0)
            ret22 = float((eq22.iloc[-1] / eq22.iloc[0] - 1.0) * 100.0)
            bear_2022_port = {"return_pct": round(ret22, 2), "max_drawdown_pct": round(mdd22, 2)}

    config_snapshot = {
        "costs": CONSERVATIVE_COSTS,
        "specs": {k: vars(v) for k, v in HORIZON_SPECS.items()},
        "is_period": f"{is_start} ~ {is_end}",
    }
    report = {
        "trial_name": trial_name,
        "phase": "IN_SAMPLE_ONLY",
        "universe_count": len(per_stock_is),
        "conservative_costs": CONSERVATIVE_COSTS,
        "rule_justifications": RULE_JUSTIFICATIONS,
        "full_in_sample": full_is,
        "bad_weather_2020_covid": covid_2020,
        "bad_weather_2022_bear": bear_2022,
        "bad_weather_2022_portfolio": bear_2022_port,
        "in_sample_walkforward_portfolio": wf_bundle["walkforward_metrics"],
        "config_hash": hashlib.sha256(json.dumps(config_snapshot, sort_keys=True).encode()).hexdigest()[:12],
    }
    trial_no = register_trial(trial_name, "IN_SAMPLE_ONLY", config_snapshot, {
        "short_wr": full_is["horizons"][0]["win_rate_pct"],
        "medium_wr": full_is["horizons"][1]["win_rate_pct"],
        "long_wr": full_is["horizons"][2]["win_rate_pct"],
        "wf_cagr": wf_bundle["walkforward_metrics"].get("cagr_pct"),
    })
    report["cumulative_trial_no"] = trial_no
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RAW_DIR / f"trial_{trial_no:03d}_{trial_name}.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def run_sealed_oos_once(
    ohlcv_map: dict[str, pd.DataFrame],
    oos_start: str = "2024-01-01",
    oos_end: Optional[str] = None,
    force_new_seal: bool = False,
) -> dict:
    """Execute the ONE-SHOT sealed Out-of-Sample test (>= 2024-01-01) using frozen config.

    Refuses to run twice on the same frozen config hash to prevent OOS peeking/leakage.
    """
    oos_end_str = oos_end or datetime.today().strftime("%Y-%m-%d")
    config_snapshot = {
        "costs": CONSERVATIVE_COSTS,
        "specs": {k: vars(v) for k, v in HORIZON_SPECS.items()},
        "oos_period": f"{oos_start} ~ {oos_end_str}",
    }
    cfg_hash = hashlib.sha256(json.dumps(config_snapshot, sort_keys=True).encode()).hexdigest()[:12]

    if SEALED_LOCK_PATH.exists() and not force_new_seal:
        existing = json.loads(SEALED_LOCK_PATH.read_text(encoding="utf-8"))
        raise RuntimeError(
            f"Sealed OOS already executed once (trial #{existing.get('cumulative_trial_no')}, "
            f"hash={existing.get('config_hash')}). Re-running after peeking invalidates OOS protection!"
        )

    # Use full history up to oos_end ONLY so rolling selection / indicators warm up prior to 2024-01-01,
    # then evaluate strictly on >= 2024-01-01!
    per_stock_all: dict[str, dict[HorizonType, object]] = {}
    oos_ts = pd.Timestamp(oos_start)
    end_ts = pd.Timestamp(oos_end_str)
    bounded_map = {
        sym: df.loc[df.index <= end_ts].copy()
        for sym, df in ohlcv_map.items()
        if len(df.loc[df.index <= end_ts]) >= 260 and df.loc[df.index <= end_ts].index[-1] >= oos_ts
    }
    market_breadth = compute_universe_breadth(bounded_map)

    for sym, bounded in bounded_map.items():
        feats = compute_horizon_features(bounded, market_breadth=market_breadth)
        h_map = {}
        for h in ("short", "medium", "long"):
            res = run_horizon_backtest(
                sym,
                bounded,
                h,
                fee_discount=CONSERVATIVE_COSTS["fee_discount"],
                tax_rate=CONSERVATIVE_COSTS["tax_rate"],
                slippage_bps=CONSERVATIVE_COSTS["slippage_bps"],
                precomputed=feats,
            )
            h_map[h] = res
        per_stock_all[sym] = h_map

    # Measure horizon stats strictly for trades entered >= oos_start
    oos_horizon_summary = _evaluate_window_metrics(per_stock_all, oos_start, oos_end_str)

    # Measure rolling walk-forward portfolio strictly starting from oos_start!
    sample_dates = sorted(set().union(*(m["short"].equity_curve.index for m in per_stock_all.values())))
    warmup_idx = sum(1 for d in sample_dates if d < oos_ts)
    wf_metrics, wf_curve = run_rolling_walkforward_portfolio(
        per_stock_all,
        warmup_days=max(warmup_idx, 200),
        rebalance_days=63,
        top_k_stocks=20,
        max_slots=5,
        min_past_trades=3,
        min_past_win_rate=55.0,
        min_past_pf=1.15,
        allowed_horizons=("short",),
    )

    trial_no = register_trial("sealed_oos_2024_present", "SEALED_OOS_ONCE", config_snapshot, {
        "short_wr": oos_horizon_summary["horizons"][0]["win_rate_pct"],
        "medium_wr": oos_horizon_summary["horizons"][1]["win_rate_pct"],
        "long_wr": oos_horizon_summary["horizons"][2]["win_rate_pct"],
        "wf_wr": wf_metrics.get("win_rate_pct"),
        "wf_cagr": wf_metrics.get("cagr_pct"),
    })

    result = {
        "trial_name": "sealed_oos_2024_present",
        "cumulative_trial_no": trial_no,
        "phase": "SEALED_OOS_ONCE",
        "config_hash": cfg_hash,
        "executed_at": datetime.now().isoformat(),
        "universe_count": len(per_stock_all),
        "conservative_costs": CONSERVATIVE_COSTS,
        "oos_horizons": oos_horizon_summary,
        "oos_walkforward_portfolio": wf_metrics,
        "oos_walkforward_curve": wf_curve,
    }
    SEALED_LOCK_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def run_us_sealed_oos_once(
    ohlcv_map: dict[str, pd.DataFrame],
    oos_start: str = "2024-01-01",
    oos_end: Optional[str] = None,
    force_new_seal: bool = False,
) -> dict:
    """Execute ONE-SHOT sealed Out-of-Sample portfolio validation for US wave_compound + LW sizing (>= 2024-01-01)."""
    oos_end_str = oos_end or datetime.today().strftime("%Y-%m-%d")
    frozen_cfg = {
        "market": "us",
        "strategy": "Sig_short + wave_compound + LW_marginal_risk_sizing",
        "max_positions": 3,
        "base_slot_weight": 0.33,
        "lw_target_ann_vol": 0.42,
        "slippage_bps_round_trip": 10.0,
        "oos_period": f"{oos_start} ~ {oos_end_str}",
    }
    cfg_hash = hashlib.sha256(json.dumps(frozen_cfg, sort_keys=True).encode()).hexdigest()[:12]

    if US_SEALED_LOCK_PATH.exists() and not force_new_seal:
        existing = json.loads(US_SEALED_LOCK_PATH.read_text(encoding="utf-8"))
        raise RuntimeError(
            f"US Sealed OOS already executed once (trial #{existing.get('cumulative_trial_no')}, "
            f"hash={existing.get('config_hash')}). Re-running invalidates OOS protection!"
        )

    oos_ts = pd.Timestamp(oos_start)
    end_ts = pd.Timestamp(oos_end_str)
    bounded_map = {
        sym: df.loc[df.index <= end_ts].copy()
        for sym, df in ohlcv_map.items()
        if len(df.loc[df.index <= end_ts]) >= 200 and df.loc[df.index <= end_ts].index[-1] >= oos_ts
    }
    breadth = compute_universe_breadth(bounded_map)
    sector_map = fetch_us_sector_map()
    sector_ranks = compute_causal_sector_ranks(bounded_map, sector_map)
    ret60_ranks = compute_causal_ret60_ranks(bounded_map)
    pit_masks = compute_pit_top100_mask(bounded_map, top_k=min(100, len(bounded_map)))

    feats_map = {
        sym: compute_horizon_features(
            df,
            market_breadth=breadth,
            sector_rank=sector_ranks.get(sym),
            ret60_rank=ret60_ranks.get(sym),
            pit_top100=pit_masks.get(sym),
            require_hot_sector_vol=True,
            require_trust_acc=False,
            atr_pct_min=0.015,
        )
        for sym, df in bounded_map.items()
    }

    all_dates = sorted(d for d in set().union(*(f.index for f in feats_map.values())) if d >= oos_ts)
    if len(all_dates) < 20:
        raise RuntimeError("Insufficient US OOS dates >= 2024-01-01")

    cash = 100_000.0
    slip = 0.0005
    positions: dict[str, dict] = {}
    trades: list[dict] = []
    eq_rows: list[dict] = []
    pending_buys: list[tuple[float, str]] = []
    pending_sells: set[str] = set()

    for dt in all_dates:
        b_now = float(breadth.get(dt, 0.5))

        for sym in list(pending_sells):
            if sym in positions and dt in feats_map[sym].index:
                pos = positions.pop(sym)
                fill_p = float(feats_map[sym].loc[dt, "Open"]) * (1.0 - slip)
                rev = pos["shares"] * fill_p
                pnl = rev - pos["cost"]
                trades.append(
                    {
                        "symbol": sym,
                        "entry_date": pos["entry_date"],
                        "exit_date": dt.strftime("%Y-%m-%d"),
                        "net_pnl": round(pnl, 2),
                        "return_pct": round((rev / pos["cost"] - 1.0) * 100.0, 2),
                        "hold_days": pos["hold"],
                    }
                )
                cash += rev
        pending_sells.clear()

        if pending_buys and len(positions) < 3 and b_now >= 0.40:
            eq_now = cash + sum(
                p["shares"] * float(feats_map[s].loc[dt, "Open"]) if dt in feats_map[s].index else p["cost"]
                for s, p in positions.items()
            )
            sliced_hist = {k: bounded_map[k].loc[:dt] for k in set(positions.keys()) | {s for _, s in pending_buys}}
            for _, sym in pending_buys:
                if len(positions) >= 3:
                    break
                if sym in positions or dt not in feats_map[sym].index:
                    continue
                row = feats_map[sym].loc[dt]
                raw_p = float(row["Open"])
                atr_v = float(row["ATR"])
                if raw_p <= 0 or np.isnan(atr_v) or atr_v <= 0:
                    continue
                lw_mult, _, _ = compute_lw_position_multiplier(sliced_hist, list(positions.keys()), sym)
                slot_w = min(0.42, 0.33 * lw_mult)
                fill_p = raw_p * (1.0 + slip)
                budget = min(eq_now * slot_w, cash)
                sh = int(budget // fill_p)
                if sh <= 0:
                    continue
                cost = sh * fill_p
                cash -= cost
                positions[sym] = {
                    "shares": sh,
                    "entry": fill_p,
                    "entry_date": dt.strftime("%Y-%m-%d"),
                    "cost": cost,
                    "atr": atr_v,
                    "stop": fill_p - 2.2 * atr_v,
                    "cat": fill_p - 3.0 * atr_v,
                    "max_p": raw_p,
                    "hold": 0,
                }
        pending_buys.clear()

        tot_pos_val = 0.0
        t_mult = 3.2 if b_now >= 0.55 else 2.2
        for sym, pos in list(positions.items()):
            if dt not in feats_map[sym].index:
                tot_pos_val += pos["shares"] * pos["entry"]
                continue
            row = feats_map[sym].loc[dt]
            c_p = float(row["Close"])
            l_p = float(row["Low"])
            pos["hold"] += 1
            pos["max_p"] = max(pos["max_p"], c_p)
            tot_pos_val += pos["shares"] * c_p
            if (c_p - pos["entry"]) >= 1.2 * pos["atr"]:
                pos["stop"] = max(pos["stop"], pos["entry"] * 1.002)
            if (pos["max_p"] - pos["entry"]) >= 2.0 * pos["atr"]:
                pos["stop"] = max(pos["stop"], pos["max_p"] - t_mult * pos["atr"])
            if l_p <= pos["cat"] or c_p < pos["stop"] or pos["hold"] >= 60:
                pending_sells.add(sym)

        tot_eq = cash + tot_pos_val
        eq_rows.append({"date": dt, "equity": tot_eq, "exposure": tot_pos_val / max(tot_eq, 1.0)})

        if b_now >= 0.40:
            cand = [
                (
                    float(f.loc[dt].get("Ret60_Rank", 0.5)) * 40.0
                    + float(f.loc[dt].get("Sector_Rank", 0.5)) * 30.0
                    + (-float(f.loc[dt]["Z_5"]) if pd.notna(f.loc[dt]["Z_5"]) else 0.0) * 10.0
                    + float(f.loc[dt].get("Efficiency_20", 0.0)) * 15.0,
                    sym,
                )
                for sym, f in feats_map.items()
                if sym not in positions
                and dt in f.index
                and bool(f.loc[dt].get("Sig_short", False))
                and pd.notna(f.loc[dt]["ATR"])
                and float(f.loc[dt]["ATR"]) > 0
            ]
            cand.sort(reverse=True)
            pending_buys = cand[:10]

    eq_df = pd.DataFrame(eq_rows).set_index("date")
    tr_df = pd.DataFrame(trades)
    metrics = _compute_metrics(eq_df["equity"], tr_df, 100_000.0, eq_df["exposure"])
    reg = json.loads(TRIAL_REGISTRY_PATH.read_text(encoding="utf-8")) if TRIAL_REGISTRY_PATH.exists() else {"total_trials": 0}
    stat_audit = compute_trade_statistical_audit(
        [t["return_pct"] for t in trades],
        total_trials=int(reg.get("total_trials", 0)) + 1,
    )

    trial_no = register_trial(
        "us_sealed_oos_2024_present",
        "US_SEALED_OOS_ONCE",
        frozen_cfg,
        {
            "oos_cagr": metrics.get("cagr_pct"),
            "oos_sharpe": metrics.get("sharpe"),
            "oos_mdd": metrics.get("max_drawdown_pct"),
            "oos_wr": metrics.get("win_rate_pct"),
            "t_stat": stat_audit.get("t_stat"),
        },
    )

    result = {
        "trial_name": "us_sealed_oos_2024_present",
        "cumulative_trial_no": trial_no,
        "phase": "US_SEALED_OOS_ONCE",
        "config_hash": cfg_hash,
        "executed_at": datetime.now().isoformat(),
        "universe_count": len(bounded_map),
        "frozen_config": frozen_cfg,
        "oos_metrics": metrics,
        "statistical_audit": stat_audit,
        "oos_curve": [{"time": dt.strftime("%Y-%m-%d"), "equity": round(float(v), 2)} for dt, v in eq_df["equity"].items()],
        "sample_trades": trades[-15:],
    }
    US_SEALED_LOCK_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def load_7y_universe(top_n: int = 40, cached_only: bool = False) -> dict[str, pd.DataFrame]:
    """Load 7-year histories (2019-2026) covering 2020 crash, 2022 bear market, and 2024-2026 OOS."""
    if cached_only:
        from quant_engine.data_sources import _CACHE_DIR
        cache_dir = _CACHE_DIR
        out = {}
        for p in sorted(cache_dir.glob("*_7y.parquet")):
            sym = p.stem.split("_")[0]
            df = pd.read_parquet(p)
            if not df.empty:
                out[sym] = df
        if out:
            return out
    universe = fetch_liquid_tw_universe(top_n=top_n)
    return fetch_universe_histories(universe, years=7)


if __name__ == "__main__":
    import sys

    mode = sys.argv[1] if len(sys.argv) > 1 else "in_sample"
    use_cached = "--cached" in sys.argv
    data = load_7y_universe(top_n=40, cached_only=use_cached)
    if mode == "in_sample":
        rep = run_in_sample_audit(data, trial_name="is_2019_2023_short_only_v4")
        print(json.dumps({k: v for k, v in rep.items() if k != "rule_justifications"}, ensure_ascii=False, indent=2))
    elif mode == "seal_oos":
        rep = run_sealed_oos_once(data)
        print(json.dumps({k: v for k, v in rep.items() if k != "oos_walkforward_curve"}, ensure_ascii=False, indent=2))
    else:
        raise SystemExit(f"Unknown mode: {mode}")
