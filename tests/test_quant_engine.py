"""Unit and invariant tests for the Taiwan stock quant engine."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from quant_engine.ai_optimizer import (
    detect_missed_big_gainers,
    dispatch_ai_strategy_review,
    evaluate_ai_triggers,
)
from quant_engine.api import app as asgi_app
from quant_engine.backtester import PortfolioBacktestConfig, run_portfolio_backtest, run_walk_forward
from quant_engine.data_sources import (
    RealtimeQuote,
    parse_tpex_3insti,
    parse_tpex_day_all,
    parse_twse_day_all,
    parse_twse_mis_payload,
    parse_twse_t86,
    roc_date_to_iso,
)
from quant_engine.indicators import compute_dfa_hurst, compute_stock_features
from quant_engine.portfolio_optimizer import (
    compute_lw_position_multiplier,
    compute_pit_top100_mask,
    ledoit_wolf_shrinkage_cov,
)
from quant_engine.strategies import (
    compute_causal_ret60_ranks,
    compute_causal_sector_ranks,
    compute_causal_vpvr_poc,
    compute_horizon_features,
    compute_spy_ema50_gate,
    compute_vpvr_poc_dist_series,
    compute_wave_trail_params,
    passes_wave_entry_gate,
    rank_protected_momentum_candidates,
    run_horizon_backtest,
    score_wave_candidate,
    screen_high_winrate_stocks,
    should_veto_wave_stop_by_ema20,
    wilson_lower_bound,
)
from quant_engine.replay import _run_dual_engine_replay_sim
from quant_engine.daytrade import _sim_gap_strategy, compute_daytrade_features
from quant_engine.wiki_optimizer import lint_wiki
from quant_engine.rigorous_audit import compute_trade_statistical_audit, exact_binomial_pvalue, run_sealed_oos_once
from quant_engine.paper_trader import (
    _build_exit_rules_for_position,
    _dynamic_ratchet_stop,
    _max_entry_mult,
    _recompute_summary,
    _sync_today_snapshot,
    _wave_be_atr,
    get_auto_schedule_info,
    load_paper_state,
)
from quant_engine.us_market import normalize_us_symbol


def _make_ohlcv(n_days: int = 180, seed: int = 42, drift: float = 0.002) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2025-01-02", periods=n_days)
    returns = drift + rng.normal(0.0, 0.015, size=n_days)
    close = 100.0 * np.exp(np.cumsum(returns))
    open_p = np.concatenate([[close[0]], close[:-1] * (1.0 + rng.normal(0.0, 0.003, size=n_days - 1))])
    high = np.maximum(open_p, close) * (1.0 + rng.uniform(0.002, 0.015, size=n_days))
    low = np.minimum(open_p, close) * (1.0 - rng.uniform(0.002, 0.015, size=n_days))
    vol = rng.integers(3_000_000, 12_000_000, size=n_days).astype(float)
    return pd.DataFrame(
        {
            "Open": open_p,
            "High": high,
            "Low": low,
            "Close": close,
            "Volume": vol,
            "Trust_Net": rng.integers(-50_000, 150_000, size=n_days).astype(float),
            "Foreign_Net": rng.integers(-200_000, 300_000, size=n_days).astype(float),
        },
        index=dates,
    )


class TestDataParsers(unittest.TestCase):
    def test_roc_date_to_iso(self) -> None:
        self.assertEqual(roc_date_to_iso("1150730"), "2026-07-30")
        self.assertEqual(roc_date_to_iso("115/07/30"), "2026-07-30")

    def test_parse_twse_mis_payload_and_fallback(self) -> None:
        payload = {
            "msgArray": [
                {
                    "c": "2330",
                    "n": "台積電",
                    "ex": "tse",
                    "y": "1000.00",
                    "z": "1025.00",
                    "o": "1005.00",
                    "h": "1030.00",
                    "l": "1000.00",
                    "v": "25432",
                    "b": "1020.00_1015.00",
                    "a": "1025.00_1030.00",
                    "d": "20261201",
                    "t": "13:30:00",
                },
                {
                    "c": "8069",
                    "n": "元太",
                    "ex": "otc",
                    "y": "280.00",
                    "z": "-",
                    "o": "-",
                    "h": "-",
                    "l": "-",
                    "v": "0",
                    "b": "281.00_280.50",
                    "a": "283.00_283.50",
                    "d": "20261201",
                    "t": "08:55:00",
                },
            ]
        }
        quotes = parse_twse_mis_payload(payload)
        self.assertEqual(len(quotes), 2)
        self.assertEqual(quotes[0].price, 1025.0)
        self.assertEqual(quotes[0].volume_shares, 25_432_000)
        self.assertFalse(quotes[0].is_delayed_or_closed)
        self.assertEqual(quotes[1].market, "TPEx")
        self.assertEqual(quotes[1].price, 282.0)  # mid of 281 and 283
        self.assertTrue(quotes[1].is_delayed_or_closed)

    def test_parse_openapi_twse_and_tpex(self) -> None:
        twse_df = parse_twse_day_all(
            [
                {
                    "Date": "1151201",
                    "Code": "2330",
                    "Name": "台積電",
                    "TradeVolume": "30,000,000",
                    "TradeValue": "30,000,000,000",
                    "OpeningPrice": "1,000.00",
                    "HighestPrice": "1,030.00",
                    "LowestPrice": "995.00",
                    "ClosingPrice": "1,025.00",
                    "Change": "+25.00",
                }
            ]
        )
        self.assertEqual(twse_df.iloc[0]["date"], "2026-12-01")
        self.assertEqual(twse_df.iloc[0]["close"], 1025.0)

        tpex_df = parse_tpex_day_all(
            [
                {
                    "Date": "1151201",
                    "SecuritiesCompanyCode": "8069",
                    "CompanyName": "元太",
                    "Close": "285.5",
                    "Open": "280.0",
                    "High": "287.0",
                    "Low": "279.0",
                    "TradingShares": "5,000,000",
                    "TransactionAmount": "1,400,000,000",
                    "Change": "5.5",
                }
            ]
        )
        self.assertEqual(tpex_df.iloc[0]["market"], "TPEx")
        self.assertEqual(tpex_df.iloc[0]["volume"], 5_000_000.0)


class TestIndicatorsAndBacktester(unittest.TestCase):
    def test_dfa_hurst_distinguishes_random_walk_from_trend(self) -> None:
        rng = np.random.default_rng(7)
        rw_log_p = np.cumsum(rng.normal(0.0, 0.01, size=200))
        h_rw = compute_dfa_hurst(rw_log_p)
        self.assertGreater(h_rw, 0.35)
        self.assertLess(h_rw, 0.65)

        # AR(1) positively autocorrelated returns -> persistent log price
        eps = rng.normal(0.0, 0.01, size=200)
        ar = np.zeros(200)
        for i in range(1, 200):
            ar[i] = 0.65 * ar[i - 1] + eps[i]
        trend_log_p = np.cumsum(ar + 0.002)
        h_trend = compute_dfa_hurst(trend_log_p)
        self.assertGreater(h_trend, 0.65)

    def test_no_lookahead_invariance(self) -> None:
        df_base = _make_ohlcv(180, seed=11, drift=0.004)
        df_mut = df_base.copy()
        # Corrupt the final 20 bars wildly
        df_mut.iloc[-20:, df_mut.columns.get_loc("Close")] *= 5.0
        df_mut.iloc[-20:, df_mut.columns.get_loc("High")] *= 5.0
        df_mut.iloc[-20:, df_mut.columns.get_loc("Open")] *= 5.0

        cfg = PortfolioBacktestConfig(
            max_positions=1,
            max_position_weight=1.0,
            hurst_thresh=0.45,
            min_risk_adj_mom=0.2,
            min_vol_ratio=0.5,
            min_avg_turnover_ntd=1_000_000.0,
            use_regime_filter=False,
        )
        res_base = run_portfolio_backtest({"2330": df_base}, config=cfg)
        res_mut = run_portfolio_backtest({"2330": df_mut}, config=cfg)

        cutoff = df_base.index[-21]
        eq_base = res_base.equity_curve.loc[:cutoff, "equity"]
        eq_mut = res_mut.equity_curve.loc[:cutoff, "equity"]
        pd.testing.assert_series_equal(eq_base, eq_mut)

    def test_limit_up_skips_buy_and_limit_down_defers_sell(self) -> None:
        dates = pd.bdate_range("2025-01-02", periods=95)
        n = len(dates)
        close = np.full(n, 100.0)
        open_p = np.full(n, 100.0)
        high = np.full(n, 101.0)
        low = np.full(n, 99.0)
        vol = np.full(n, 5_000_000.0)

        # Gentle uptrend so Hurst > 0.5 and Risk_Adj_Mom > 0
        for i in range(1, n):
            close[i] = close[i - 1] * 1.003
            open_p[i] = close[i - 1]
            high[i] = close[i] * 1.005
            low[i] = open_p[i] * 0.995

        # Day 80: huge breakout signal on close
        close[80] = close[79] * 1.06
        high[80] = close[80]
        vol[80] = 20_000_000.0

        # Day 81: locked LIMIT UP (cannot buy!)
        limit_up = close[80] * 1.10
        open_p[81] = high[81] = low[81] = close[81] = limit_up

        # Day 82: normal open -> wait, day 81 wasn't breakout? Let's make day 82 also breakout
        # Instead test clean: day 80 breakout -> day 81 limit-up locked (verify 0 trades entered on day 81)
        df = pd.DataFrame({"Open": open_p, "High": high, "Low": low, "Close": close, "Volume": vol}, index=dates)
        cfg = PortfolioBacktestConfig(
            max_positions=1,
            max_position_weight=1.0,
            hurst_thresh=0.40,
            min_risk_adj_mom=0.1,
            min_vol_ratio=1.1,
            min_avg_turnover_ntd=1_000_000.0,
            use_regime_filter=False,
        )
        res = run_portfolio_backtest({"TEST": df}, config=cfg)
        if not res.signals.empty:
            day81_buys = res.signals[(res.signals["date"] == dates[81]) & (res.signals["action"] == "BUY")]
            self.assertTrue(day81_buys.empty)

        # Now test limit-down sell deferral:
        # Force an entry earlier, then drop below stop on day 85, lock limit-down on day 86, unlock on day 87
        df2 = df.copy()
        df2.iloc[85, df2.columns.get_loc("Close")] = df2.iloc[84]["Close"] * 0.91
        df2.iloc[85, df2.columns.get_loc("Low")] = df2.iloc[85]["Close"]
        ld_price = df2.iloc[85]["Close"] * 0.90
        df2.iloc[86, df2.columns.get_loc("Open")] = ld_price
        df2.iloc[86, df2.columns.get_loc("High")] = ld_price
        df2.iloc[86, df2.columns.get_loc("Low")] = ld_price
        df2.iloc[86, df2.columns.get_loc("Close")] = ld_price
        # Day 87 unlocks
        df2.iloc[87, df2.columns.get_loc("Open")] = ld_price * 0.99
        df2.iloc[87, df2.columns.get_loc("High")] = ld_price * 1.02
        df2.iloc[87, df2.columns.get_loc("Low")] = ld_price * 0.98
        df2.iloc[87, df2.columns.get_loc("Close")] = ld_price * 1.00

        res2 = run_portfolio_backtest({"TEST": df2}, config=cfg)
        if not res2.signals.empty:
            day86_sells = res2.signals[(res2.signals["date"] == dates[86]) & (res2.signals["action"] == "SELL")]
            self.assertTrue(day86_sells.empty)

    def test_portfolio_rotation_and_walk_forward(self) -> None:
        universe = {
            "2330": _make_ohlcv(260, seed=1, drift=0.0025),
            "2454": _make_ohlcv(260, seed=2, drift=0.0030),
            "8069": _make_ohlcv(260, seed=3, drift=0.0015),
            "3017": _make_ohlcv(260, seed=4, drift=0.0020),
        }
        cfg = PortfolioBacktestConfig(
            max_positions=2,
            hurst_thresh=0.45,
            min_risk_adj_mom=0.3,
            min_vol_ratio=1.0,
            min_avg_turnover_ntd=1_000_000.0,
        )
        res = run_portfolio_backtest(universe, config=cfg)
        self.assertIn("cagr_pct", res.metrics)
        self.assertIn("sharpe", res.metrics)
        self.assertTrue((res.equity_curve["cash"] >= -1e-6).all())

        wf = run_walk_forward(universe, config=cfg, test_window_days=60, min_warmup_days=80)
        self.assertGreaterEqual(len(wf), 2)


class TestMultiHorizonStrategies(unittest.TestCase):
    def test_wilson_lower_bound_penalizes_small_samples(self) -> None:
        # 2/2 = 100% raw, but lower bound must be far below 16/20 = 80%
        small = wilson_lower_bound(2, 2)
        solid = wilson_lower_bound(16, 20)
        self.assertLess(small, solid)
        self.assertGreater(solid, 0.55)

    def test_horizon_backtest_no_lookahead_and_markers(self) -> None:
        df = _make_ohlcv(280, seed=19, drift=0.0025)
        df_mut = df.copy()
        df_mut.iloc[-25:, df_mut.columns.get_loc("Close")] *= 4.0
        df_mut.iloc[-25:, df_mut.columns.get_loc("Open")] *= 4.0

        res_a = run_horizon_backtest("2330", df, "short")
        res_b = run_horizon_backtest("2330", df_mut, "short")
        cutoff = df.index[-26]
        pd.testing.assert_series_equal(
            res_a.equity_curve.loc[:cutoff, "equity"],
            res_b.equity_curve.loc[:cutoff, "equity"],
        )
        for m in res_a.markers:
            self.assertIn(m["shape"], ("arrowUp", "arrowDown"))
            self.assertRegex(m["time"], r"^\d{4}-\d{2}-\d{2}$")

    def test_universe_screener_returns_all_horizons(self) -> None:
        universe = {
            "2330": _make_ohlcv(300, seed=101, drift=0.0022),
            "2454": _make_ohlcv(300, seed=102, drift=0.0028),
            "3017": _make_ohlcv(300, seed=103, drift=0.0018),
            "8069": _make_ohlcv(300, seed=104, drift=0.0025),
        }
        out = screen_high_winrate_stocks(universe, min_win_rate_pct=50.0, min_trades=2)
        self.assertEqual(out["scanned_count"], 4)
        self.assertEqual({h["horizon"] for h in out["horizon_summary"]}, {"short", "medium", "long"})
        self.assertIn(out["best_overall_horizon"], ("short", "medium", "long"))

    def test_llm_wiki_is_healthy(self) -> None:
        lint = lint_wiki()
        self.assertTrue(lint["healthy"], msg=f"Wiki lint errors: {lint}")
        self.assertGreaterEqual(lint["total_pages"], 10)

    def test_binomial_pvalue_and_sealed_oos_lock(self) -> None:
        # 16/20 = 80% on small sample has p > 0.005, while 115/178 has p < 1e-4
        self.assertGreater(exact_binomial_pvalue(13, 20, 0.50), 0.10)
        self.assertLess(exact_binomial_pvalue(115, 178, 0.50), 0.0001)
        # Verify sealed OOS lock refuses re-execution to prevent peeking
        with self.assertRaises(RuntimeError):
            run_sealed_oos_once({"2330": _make_ohlcv(300, seed=1)}, force_new_seal=False)

    def test_paper_dynamic_ratchet_and_preset_exit_rules(self) -> None:
        pos = {
            "symbol": "2330",
            "name": "台積電",
            "shares": 1000,
            "entry_price": 100.0,
            "entry_atr": 2.0,
            "trail_stop": 95.8,
            "max_price_seen": 100.0,
            "hold_days": 2,
            "stop_history": [],
        }
        # Price rallies +2.0 ATR (to 104.0): ratchet must lock profit above entry & never lower
        adj = _dynamic_ratchet_stop(pos, live_price=104.0, atr_val=2.0, fee_discount=0.60, tax_rate=0.003)
        self.assertIsNotNone(adj)
        self.assertGreater(pos["trail_stop"], 100.5)
        locked_stop = pos["trail_stop"]
        # Subsequent pullback to 101.0 must never lower the stop
        _dynamic_ratchet_stop(pos, live_price=101.0, atr_val=2.0, fee_discount=0.60, tax_rate=0.003)
        self.assertEqual(pos["trail_stop"], locked_stop)

        rules = _build_exit_rules_for_position(
            pos,
            pd.Series({"EMA_10": 102.0}),
            {"fee_discount": 0.60, "tax_rate": 0.003, "strategy_mode": "defensive_short"},
        )
        self.assertEqual(rules["hard_stop_price"], locked_stop)
        self.assertEqual(rules["catastrophe_stop_price"], 94.0)
        self.assertEqual(rules["max_hold_days"], 10)

        rules_wave = _build_exit_rules_for_position(
            pos,
            pd.Series({"EMA_10": 102.0}),
            {"fee_discount": 0.60, "tax_rate": 0.003, "strategy_mode": "wave_compound"},
        )
        self.assertEqual(rules_wave["max_hold_days"], 60)

    def test_paper_snapshot_tracks_buy_and_current_prices(self) -> None:
        state = {
            "positions": [
                {
                    "symbol": "NET",
                    "name": "Cloudflare",
                    "shares": 9,
                    "entry_price": 364.75,
                    "current_price": 372.10,
                    "unrealized_pct": 2.02,
                }
            ],
            "trades": [
                {
                    "symbol": "NVDA",
                    "name": "NVIDIA",
                    "shares": 5,
                    "entry_price": 130.0,
                    "exit_price": 140.0,
                    "exit_date": "2026-12-09",
                    "return_pct": 7.69,
                    "exit_reason": "TRAILING_STOP",
                }
            ],
            "summary": {
                "equity": 10500.0,
                "cash": 7151.1,
                "invested_value": 3348.9,
                "daily_return_pct": 1.5,
                "cum_return_pct": 5.0,
            },
            "daily_snapshots": [{"date": "2026-12-09", "equity": 10000.0}],
        }
        _sync_today_snapshot(state, "2026-12-09")
        snap = state["daily_snapshots"][0]
        self.assertEqual(len(snap["holdings"]), 1)
        self.assertEqual(snap["holdings"][0]["symbol"], "NET")
        self.assertEqual(snap["holdings"][0]["entry_price"], 364.75)
        self.assertEqual(snap["holdings"][0]["current_price"], 372.10)
        self.assertEqual(snap["holdings"][0]["return_pct"], 2.02)
        self.assertEqual(len(snap["closed_trades"]), 1)
        self.assertEqual(snap["closed_trades"][0]["entry_price"], 130.0)
        self.assertEqual(snap["closed_trades"][0]["exit_price"], 140.0)

    def test_causal_sector_ranks_and_hot_sector_vol_filter(self) -> None:
        hot_map = {
            "2330": _make_ohlcv(160, seed=1, drift=0.006),
            "2454": _make_ohlcv(160, seed=2, drift=0.0055),
            "3034": _make_ohlcv(160, seed=3, drift=0.005),
            "2881": _make_ohlcv(160, seed=4, drift=-0.001),
            "2882": _make_ohlcv(160, seed=5, drift=-0.001),
            "2891": _make_ohlcv(160, seed=6, drift=-0.001),
        }
        sec_map = {
            "2330": {"code": "24", "name": "半導體業"},
            "2454": {"code": "24", "name": "半導體業"},
            "3034": {"code": "24", "name": "半導體業"},
            "2881": {"code": "17", "name": "金融保險"},
            "2882": {"code": "17", "name": "金融保險"},
            "2891": {"code": "17", "name": "金融保險"},
        }
        ranks = compute_causal_sector_ranks(hot_map, sec_map, min_sector_members=3)
        self.assertEqual(float(ranks["2330"].iloc[-1]), 1.0)
        self.assertEqual(float(ranks["2881"].iloc[-1]), 0.5)

        # Hot sector rank passes when ATR_Pct >= 2.2%, cold sector rank 0.5 is blocked under filter
        f_cold = compute_horizon_features(hot_map["2881"], sector_rank=ranks["2881"], require_hot_sector_vol=True)
        self.assertFalse(bool(f_cold["Sig_short"].any()))

        # Weak breadth (< 0.55) automatically enforces Ret60_Rank >= 0.65 & Vol_Surge >= 1.15
        ret60_ranks = compute_causal_ret60_ranks(hot_map)
        low_breadth = pd.Series(0.45, index=hot_map["2330"].index)
        lag_ret60 = pd.Series(0.40, index=hot_map["2330"].index)
        f_bear_lag = compute_horizon_features(
            hot_map["2330"],
            market_breadth=low_breadth,
            sector_rank=ranks["2330"],
            ret60_rank=lag_ret60,
            require_hot_sector_vol=True,
        )
        self.assertFalse(bool(f_bear_lag["Sig_short"].any()))
        self.assertIn("2330", ret60_ranks)

    def test_t86_tpex_insti_parsers_pit_and_trust_filter(self) -> None:
        t86 = parse_twse_t86(
            {
                "stat": "OK",
                "fields": [
                    "證券代號", "證券名稱", "買進", "賣出", "外陸資買賣超股數(不含外資自營商)",
                    "b", "s", "外資自營商買賣超股數", "tb", "ts", "投信買賣超股數", "自營商買賣超股數",
                ],
                "data": [["2330", "台積電", "0", "0", "1,500,000", "0", "0", "100,000", "0", "0", "250,000", "-50,000"]],
            }
        )
        self.assertEqual(t86["2330"]["Foreign_Net"], 1_600_000.0)
        self.assertEqual(t86["2330"]["Trust_Net"], 250_000.0)

        tpex_inst = parse_tpex_3insti(
            [
                {
                    "Date": "1151209",
                    "SecuritiesCompanyCode": "3324",
                    "ForeignInvestorsInclude MainlandAreaInvestors-Difference": "120,000",
                    "SecuritiesInvestmentTrustCompanies-Difference": "85,000",
                    "Dealers-Difference": "-10,000",
                }
            ]
        )
        self.assertEqual(tpex_inst["3324"]["Trust_Net"], 85_000.0)

        # PIT top-k mask keeps higher turnover symbol when top_k=1
        d1 = _make_ohlcv(50, seed=10)
        d2 = _make_ohlcv(50, seed=11)
        d2["Volume"] = d2["Volume"] * 0.1
        pit = compute_pit_top100_mask({"2330": d1, "9999": d2}, top_k=1)
        self.assertTrue(bool(pit["2330"].iloc[-1]))
        self.assertFalse(bool(pit["9999"].iloc[-1]))

        # Ledoit-Wolf shrinkage covariance is positive-definite & symmetric
        cov = ledoit_wolf_shrinkage_cov(np.random.default_rng(7).normal(0, 0.01, size=(60, 4)))
        self.assertEqual(cov.shape, (4, 4))
        self.assertTrue(np.allclose(cov, cov.T))

        # Trust_20D <= 0 blocks Sig_short when require_trust_acc=True
        df_neg_trust = _make_ohlcv(160, seed=1, drift=0.006)
        df_neg_trust["Trust_Net"] = -500_000.0
        f_neg = compute_horizon_features(df_neg_trust, require_hot_sector_vol=True, require_trust_acc=True)
        self.assertFalse(bool(f_neg["Sig_short"].any()))

    def test_lw_position_multiplier_and_statistical_audit(self) -> None:
        d1 = _make_ohlcv(80, seed=21)
        d2 = d1.copy()
        mult, vol_pct, avg_corr = compute_lw_position_multiplier({"A": d1, "B": d2}, ["A"], "B")
        self.assertGreaterEqual(mult, 0.72)
        self.assertLessEqual(mult, 1.25)
        self.assertGreater(vol_pct, 0.0)
        self.assertGreater(avg_corr, 0.85)

        sa = compute_trade_statistical_audit([4.0, 6.0, -2.0, 8.0, 5.0, -1.0, 9.0, 3.0], total_trials=10)
        self.assertEqual(sa["total_trades"], 8)
        self.assertGreater(sa["t_stat"], 2.0)
        self.assertLess(sa["t_p_value"], 0.05)
        self.assertGreater(sa["boot_ci_low_pct"], 0.0)
        self.assertGreaterEqual(sa["fdr_p_value"], sa["t_p_value"])

    def test_paper_auto_schedule_dst_and_idempotency(self) -> None:
        base_us = {
            "initialized": True,
            "status": "ACTIVE",
            "auto_schedule_enabled": True,
            "last_auto_market_date": "2026-12-09",
            "tomorrow_plan": {"analysis_close_date": "2026-12-09"},
        }
        # 2026-12-10 21:15 UTC = 16:15 EST (05:15 Taipei): before 16:20 EST trigger
        before_us = get_auto_schedule_info("us", base_us, now_utc=datetime(2026, 12, 10, 21, 15, tzinfo=timezone.utc))
        self.assertFalse(before_us["should_run_post_close"])
        self.assertEqual(before_us["next_run_taipei"], "2026-12-11 05:20")

        # 2026-12-10 21:25 UTC = 16:25 EST (05:25 Taipei): triggers once for 2026-12-10 NY date
        after_us = get_auto_schedule_info("us", base_us, now_utc=datetime(2026, 12, 10, 21, 25, tzinfo=timezone.utc))
        self.assertTrue(after_us["should_run_post_close"])

        # Once last_auto_market_date updates to 2026-12-10, same day will NOT double-trigger
        done_us = {**base_us, "last_auto_market_date": "2026-12-10"}
        recheck = get_auto_schedule_info("us", done_us, now_utc=datetime(2026, 12, 10, 21, 30, tzinfo=timezone.utc))
        self.assertFalse(recheck["should_run_post_close"])

        # Taiwan market at 13:50 TST (05:50 UTC on Thu 2026-12-10)
        base_tw = {**base_us, "last_auto_market_date": "2026-12-09"}
        after_tw = get_auto_schedule_info("tw", base_tw, now_utc=datetime(2026, 12, 10, 5, 50, tzinfo=timezone.utc))
        self.assertTrue(after_tw["should_run_post_close"])

    def test_ai_post_close_loss_and_missed_gainers_dispatcher(self) -> None:
        df = _make_ohlcv(150, seed=9, drift=-0.002)
        # Force last bar +8.0% surge on a downtrend stock
        prev_c = float(df.iloc[-2]["Close"])
        df.iloc[-1, df.columns.get_loc("Close")] = prev_c * 1.08
        feats = compute_horizon_features(df, require_hot_sector_vol=True, atr_pct_min=0.015)

        missed = detect_missed_big_gainers(
            ohlcv_map={"TEST": df},
            feature_map={"TEST": feats},
            name_map={"TEST": "Test Co"},
            sector_map={"TEST": {"code": "US_TECH", "name": "科技"}},
            held_syms=set(),
            breadth_prev=0.45,
            min_gain_pct=5.0,
            is_us=True,
        )
        self.assertEqual(len(missed), 1)
        self.assertAlmostEqual(missed[0]["gain_pct"], 8.0, places=1)
        self.assertTrue(any("非上升多頭" in r for r in missed[0]["reasons"]))

        st = {
            "summary": {"daily_return_pct": -1.8, "cum_return_pct": -2.5, "equity": 9750.0},
            "latest_breadth_pct": 35.0,
            "positions": [{"symbol": "NET", "entry_price": 359.3, "current_price": 327.85, "unrealized_pct": -8.75, "trail_stop": 304.85}],
            "trades": [],
        }
        trig, reasons = evaluate_ai_triggers(st, missed, "2026-12-11")
        self.assertTrue(trig)
        self.assertGreaterEqual(len(reasons), 2)

        launched_cmds: list[list[str]] = []
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("quant_engine.ai_optimizer.REVIEWS_DIR", Path(tmpdir)):
                # 1. If 0-token Python prescreen finds NO beating candidate, AI must NOT be called (0 tokens!)
                rec_skip = dispatch_ai_strategy_review(
                    market="us",
                    state=dict(st),
                    ohlcv_map={"TEST": df},
                    feature_map={"TEST": feats},
                    name_map={"TEST": "Test Co"},
                    sector_map={"TEST": {"code": "US_TECH", "name": "科技"}},
                    close_date="2026-12-10",
                    breadth_prev=0.45,
                    launcher=lambda cmd: (launched_cmds.append(cmd) or 9999),
                    prescreen_fn=lambda _m: {"beats_baseline": False, "tested": 5, "best_candidate": None},
                )
                self.assertEqual(rec_skip["status"], "SKIPPED_NO_EDGE_ZERO_TOKEN")
                self.assertEqual(len(launched_cmds), 0)

                # 2. When prescreen finds a beating candidate and not in cooldown, AI IS dispatched
                rec = dispatch_ai_strategy_review(
                    market="us",
                    state=st,
                    ohlcv_map={"TEST": df},
                    feature_map={"TEST": feats},
                    name_map={"TEST": "Test Co"},
                    sector_map={"TEST": {"code": "US_TECH", "name": "科技"}},
                    close_date="2026-12-11",
                    breadth_prev=0.45,
                    launcher=lambda cmd: (launched_cmds.append(cmd) or 9999),
                    prescreen_fn=lambda _m: {"beats_baseline": True, "tested": 5, "best_candidate": {"name": "trail_3.5_2.2"}},
                )
                self.assertEqual(rec["status"], "AI_DISPATCHED")
                self.assertEqual(rec["verdict"], "PENDING_AI_VALIDATION")
                self.assertEqual(len(launched_cmds), 1)
                self.assertEqual(launched_cmds[0][1], "new-conversation")

                # 3. Another day within 7-day cooldown skips AI call cleanly
                rec_cool = dispatch_ai_strategy_review(
                    market="us",
                    state=st,
                    ohlcv_map={"TEST": df},
                    feature_map={"TEST": feats},
                    name_map={"TEST": "Test Co"},
                    sector_map={"TEST": {"code": "US_TECH", "name": "科技"}},
                    close_date="2026-12-14",
                    breadth_prev=0.45,
                    launcher=lambda cmd: (launched_cmds.append(cmd) or 9999),
                    prescreen_fn=lambda _m: {"beats_baseline": True, "tested": 5, "best_candidate": {"name": "trail_3.5_2.2"}},
                )
                self.assertEqual(rec_cool["status"], "COOLDOWN_THROTTLED_ZERO_TOKEN")
                self.assertEqual(len(launched_cmds), 1)


class TestAsgiApi(unittest.TestCase):
    def _call_asgi(self, path: str, query: str = "") -> tuple[int, dict]:
        async def run() -> tuple[int, bytes]:
            scope = {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "GET",
                "scheme": "http",
                "path": path,
                "raw_path": path.encode(),
                "query_string": query.encode(),
                "headers": [],
                "client": ("127.0.0.1", 0),
                "server": ("testserver", 80),
            }
            status_code = 500
            body_chunks = []

            async def receive() -> dict:
                return {"type": "http.request", "body": b"", "more_body": False}

            async def send(message: dict) -> None:
                nonlocal status_code
                if message["type"] == "http.response.start":
                    status_code = message["status"]
                elif message["type"] == "http.response.body":
                    body_chunks.append(message.get("body", b""))

            await asgi_app(scope, receive, send)
            return status_code, b"".join(body_chunks)

        status, raw = asyncio.run(run())
        return status, json.loads(raw.decode("utf-8"))

    def test_health_and_quotes_endpoints(self) -> None:
        status, body = self._call_asgi("/health")
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "ok")

        mock_quote = RealtimeQuote(
            symbol="2330",
            name="台積電",
            market="TWSE",
            price=1025.0,
            prev_close=1000.0,
            open=1005.0,
            high=1030.0,
            low=1000.0,
            volume_shares=20_000_000,
            change=25.0,
            change_pct=2.5,
            best_bids=[1020.0],
            best_asks=[1025.0],
            timestamp="20261201 13:30:00",
            is_delayed_or_closed=False,
        )
        with patch("quant_engine.api.fetch_realtime_quotes", return_value=[mock_quote]):
            q_status, q_body = self._call_asgi("/api/quotes", "symbols=2330")
        self.assertEqual(q_status, 200)
        self.assertEqual(q_body["count"], 1)
        self.assertEqual(q_body["quotes"][0]["price"], 1025.0)

    def test_replay_2026_endpoint(self) -> None:
        mock_payload = {
            "metrics": {"final_equity": 105911.0, "total_return_pct": 5.91, "total_trades": 76, "win_rate_pct": 67.11},
            "comparison_other_lot_mode": {"final_equity": 100231.0, "total_return_pct": 0.23, "total_trades": 1},
            "equity_curve": [{"time": "2026-01-02", "equity": 100000.0, "exposure_pct": 0.0, "breadth_pct": 60.0}],
            "trades": [],
            "open_positions": [],
            "stock_charts": [],
        }
        with patch("quant_engine.api.run_causal_2026_replay", return_value=mock_payload):
            r_status, r_body = self._call_asgi("/api/replay/2026", "initial_capital=100000&odd_lot=true&mode=wave_compound")
        self.assertEqual(r_status, 200)
        self.assertEqual(r_body["metrics"]["final_equity"], 105911.0)

    def test_us_market_isolation_and_api(self) -> None:
        self.assertEqual(normalize_us_symbol("NASDAQ:NVDA"), "NVDA")
        self.assertEqual(normalize_us_symbol("BRK.B"), "BRK-B")

        tw_state = load_paper_state("tw")
        us_state = load_paper_state("us")
        self.assertEqual(tw_state.get("currency", "NTD"), "NTD")
        self.assertEqual(us_state.get("currency", "USD"), "USD")
        self.assertEqual(us_state.get("market", "us"), "us")
        self.assertEqual(float(us_state.get("tax_rate", 0.0)), 0.0)

        mock_us_quote = RealtimeQuote(
            symbol="NVDA",
            name="NVIDIA 輝達",
            market="US",
            price=145.5,
            prev_close=142.0,
            open=143.0,
            high=146.0,
            low=142.5,
            volume_shares=40_000_000,
            change=3.5,
            change_pct=2.46,
            best_bids=[],
            best_asks=[],
            timestamp="2026-12-09",
            is_delayed_or_closed=False,
        )
        with patch("quant_engine.api.fetch_us_realtime_quotes", return_value=[mock_us_quote]):
            q_status, q_body = self._call_asgi("/api/quotes", "market=us&symbols=NVDA")
        self.assertEqual(q_status, 200)
        self.assertEqual(q_body["market"], "us")
        self.assertEqual(q_body["quotes"][0]["symbol"], "NVDA")

        with patch("quant_engine.api.ensure_recommended_candidates", side_effect=lambda m, f=False: load_paper_state(m)):
            p_status, p_body = self._call_asgi("/api/paper/state", "market=us&refresh=false")
        self.assertEqual(p_status, 200)
        self.assertEqual(p_body["market"], "us")
        self.assertEqual(p_body["currency"], "USD")

    def test_us_a1_breakeven_trigger_vs_tw_c0(self) -> None:
        self.assertEqual(_wave_be_atr("us"), 0.9)
        self.assertEqual(_wave_be_atr("tw"), 1.2)

        pos = {
            "symbol": "NET",
            "name": "Cloudflare",
            "shares": 10,
            "entry_price": 100.0,
            "entry_cost": 1000.0,
            "entry_atr": 10.0,
            "current_price": 105.0,
            "trail_stop": 78.0,
            "catastrophe_stop": 70.0,
            "max_price_seen": 105.0,
            "hold_days": 1,
        }
        us_state = {
            "market": "us",
            "cash": 9000.0,
            "initial_capital": 10000.0,
            "fee_discount": 0.0,
            "tax_rate": 0.0,
            "strategy_mode": "wave_compound",
            "target_days": 10,
            "positions": [dict(pos)],
            "trades": [],
            "daily_snapshots": [{"date": "2026-12-11", "equity": 10000.0}],
            "tomorrow_plan": {"exit_watch_rules": [{"symbol": "NET", "ratchet_trigger_price": 112.0}]},
        }
        _recompute_summary(us_state)
        self.assertEqual(us_state["positions"][0]["today_ratchet_trigger"], 109.0)
        self.assertEqual(us_state["tomorrow_plan"]["exit_watch_rules"][0]["ratchet_trigger_price"], 109.0)
        us_rule = _build_exit_rules_for_position(us_state["positions"][0], None, us_state)
        self.assertEqual(us_rule["ratchet_trigger_price"], 109.0)

        tw_state = {
            "market": "tw",
            "cash": 9000.0,
            "initial_capital": 10000.0,
            "fee_discount": 0.6,
            "tax_rate": 0.003,
            "strategy_mode": "wave_compound",
            "target_days": 10,
            "positions": [dict(pos)],
            "trades": [],
            "daily_snapshots": [{"date": "2026-12-11", "equity": 10000.0}],
        }
        _recompute_summary(tw_state)
        self.assertEqual(tw_state["positions"][0]["today_ratchet_trigger"], 112.0)
        tw_rule = _build_exit_rules_for_position(tw_state["positions"][0], None, tw_state)
        self.assertEqual(tw_rule["ratchet_trigger_price"], 112.0)

    def test_us_vpvr_poc_bonus_and_max_entry_mult(self) -> None:
        self.assertEqual(_max_entry_mult("us"), 1.07)
        self.assertEqual(_max_entry_mult("tw"), 1.035)

        df = _make_ohlcv(120, seed=7, drift=0.002)
        poc_at_99 = compute_causal_vpvr_poc(df, 99, window=90, n_bins=20)
        self.assertIsNotNone(poc_at_99)

        # Zero look-ahead: mutating bars after idx 99 must not alter POC at idx 99
        df_mut = df.copy()
        df_mut.iloc[100:, df_mut.columns.get_loc("Close")] *= 3.0
        df_mut.iloc[100:, df_mut.columns.get_loc("High")] *= 3.0
        df_mut.iloc[100:, df_mut.columns.get_loc("Volume")] *= 10.0
        self.assertEqual(compute_causal_vpvr_poc(df_mut, 99, window=90, n_bins=20), poc_at_99)

        mask = pd.Series(False, index=df.index)
        mask.iloc[99] = True
        dist_s = compute_vpvr_poc_dist_series(df, eval_mask=mask)
        self.assertTrue(pd.isna(dist_s.iloc[50]))
        self.assertTrue(pd.notna(dist_s.iloc[99]))

        row = pd.Series({"Ret60_Rank": 0.8, "Sector_Rank": 0.9, "Z_5": -1.0, "Efficiency_20": 0.4, "Trust_20D_Ratio": 0.01, "ATR_Pct": 0.03})
        base_us = score_wave_candidate(row, is_us=True, is_wave=True, vpvr_bonus=True, poc_dist_atr=2.5)
        bonus_us = score_wave_candidate(row, is_us=True, is_wave=True, vpvr_bonus=True, poc_dist_atr=1.0)
        self.assertAlmostEqual(bonus_us - base_us, 15.0, places=6)

        # TW must never receive the US VPVR bonus even when poc_dist_atr is inside [0, 1.8]
        tw_a = score_wave_candidate(row, is_us=False, is_wave=True, vpvr_bonus=True, poc_dist_atr=1.0)
        tw_b = score_wave_candidate(row, is_us=False, is_wave=True, vpvr_bonus=False, poc_dist_atr=1.0)
        self.assertEqual(tw_a, tw_b)

    def test_replay_start_month_strictly_causal_no_lookahead(self) -> None:
        from quant_engine.replay import _run_replay_sim
        from quant_engine.strategies import compute_universe_breadth

        dates = pd.bdate_range("2025-07-01", "2026-11-30")
        n = len(dates)
        bounded = {}
        for idx, sym in enumerate(("AAPL", "NVDA", "MSFT", "AVGO")):
            rng = np.random.default_rng(100 + idx)
            rets = 0.0025 + rng.normal(0.0, 0.018, size=n)
            # Inject sharp 3-day pullbacks every ~25 bars to trigger Sig_short entries in 2026
            for k in range(140, n - 5, 25):
                rets[k] = -0.028
                rets[k + 1] = -0.022
                rets[k + 2] = 0.015
            close = 100.0 * np.exp(np.cumsum(rets))
            bounded[sym] = pd.DataFrame(
                {
                    "Open": close * 0.998,
                    "High": close * 1.015,
                    "Low": close * 0.985,
                    "Close": close,
                    "Volume": np.full(n, 2_000_000.0 + idx * 100_000.0),
                },
                index=dates,
            )

        sec_map = {s: {"code": "US_TECH", "name": "Tech"} for s in bounded}
        name_map = {s: s for s in bounded}

        def build_and_run(data_map: dict[str, pd.DataFrame]) -> dict:
            b = compute_universe_breadth(data_map)
            sr = compute_causal_sector_ranks(data_map, sec_map, min_sector_members=2)
            r60 = compute_causal_ret60_ranks(data_map)
            feats = {
                s: compute_horizon_features(
                    df,
                    market_breadth=b,
                    sector_rank=sr.get(s),
                    ret60_rank=r60.get(s),
                    require_hot_sector_vol=True,
                    require_trust_acc=False,
                    atr_pct_min=0.012,
                )
                for s, df in data_map.items()
            }
            return _run_replay_sim(
                data_map,
                feats,
                b,
                name_map,
                sec_map,
                start_date="2026-06-01",
                initial_capital=10_000.0,
                odd_lot=True,
                mode="wave_compound",
                build_charts=True,
                market="us",
            )

        res_full = build_and_run(bounded)
        cutoff = "2026-09-01"
        mutated = {}
        for s, df in bounded.items():
            d2 = df.copy()
            mask = d2.index > pd.Timestamp(cutoff)
            d2.loc[mask, ["Open", "High", "Low", "Close"]] *= 4.0
            d2.loc[mask, "Volume"] *= 20.0
            mutated[s] = d2
        res_mut = build_and_run(mutated)

        eq_full = [r for r in res_full["equity_curve"] if r["time"] <= cutoff]
        eq_mut = [r for r in res_mut["equity_curve"] if r["time"] <= cutoff]
        self.assertGreater(len(eq_full), 40)
        self.assertEqual(eq_full[0]["time"][:7], "2026-06")
        self.assertEqual(eq_full, eq_mut)

        tr_full = [t for t in res_full["trades"] if t["exit_date"] <= cutoff]
        tr_mut = [t for t in res_mut["trades"] if t["exit_date"] <= cutoff]
        self.assertEqual(tr_full, tr_mut)

    def test_dual_market_wave_exit_rules_us_nosqz_and_tw_ema20_veto(self) -> None:
        # US: EntATR + NoSqz >= 15% ignores <55% breadth tightening
        be_us, tm_us_early, atr_us = compute_wave_trail_params(
            is_us=True, entry_price=100.0, entry_atr=4.0, cur_atr=9.0, max_price=110.0, breadth=0.45
        )
        self.assertEqual((be_us, tm_us_early, atr_us), (0.9, 2.2, 4.0))

        _, tm_us_leader, atr_us_leader = compute_wave_trail_params(
            is_us=True, entry_price=100.0, entry_atr=4.0, cur_atr=9.0, max_price=115.5, breadth=0.45
        )
        self.assertEqual((tm_us_leader, atr_us_leader), (3.2, 4.0))
        self.assertFalse(
            should_veto_wave_stop_by_ema20(
                is_us=True, entry_price=100.0, entry_atr=4.0, max_price=115.5, close_price=110.0, ema20=105.0
            )
        )

        # TW: CurATR + EMA20_Veto after +1.5 ATR
        be_tw, tm_tw_low, atr_tw = compute_wave_trail_params(
            is_us=False, entry_price=100.0, entry_atr=4.0, cur_atr=9.0, max_price=125.0, breadth=0.45
        )
        self.assertEqual((be_tw, tm_tw_low, atr_tw), (1.2, 2.2, 9.0))
        self.assertTrue(
            should_veto_wave_stop_by_ema20(
                is_us=False, entry_price=100.0, entry_atr=4.0, max_price=106.0, close_price=103.0, ema20=102.0
            )
        )
        self.assertFalse(
            should_veto_wave_stop_by_ema20(
                is_us=False, entry_price=100.0, entry_atr=4.0, max_price=106.0, close_price=101.5, ema20=102.0
            )
        )
        # Before reaching +1.5 ATR peak gain, EMA20 does not veto stop
        self.assertFalse(
            should_veto_wave_stop_by_ema20(
                is_us=False, entry_price=100.0, entry_atr=4.0, max_price=105.0, close_price=103.0, ema20=102.0
            )
        )

    def test_tw_ret60_leader_gate_and_us_atr_rank_bonus(self) -> None:
        weak_tw = pd.Series({"Ret60_Rank": 0.72, "Sector_Rank": 0.85, "Z_5": -1.0, "Efficiency_20": 0.35, "ATR_Pct": 0.03})
        self.assertTrue(passes_wave_entry_gate(weak_tw, is_us=False, is_wave=True))
        self.assertTrue(passes_wave_entry_gate(weak_tw, is_us=False, is_wave=False))
        self.assertTrue(passes_wave_entry_gate(weak_tw, is_us=True, is_wave=True))

        # US wave_compound rewards higher ATR_Pct (+4.0 * clip(ATR%, 0, 6)), TW does not
        us_low_atr = pd.Series({"Ret60_Rank": 0.8, "Sector_Rank": 0.8, "Z_5": -1.0, "Efficiency_20": 0.3, "ATR_Pct": 0.02})
        us_hi_atr = pd.Series({"Ret60_Rank": 0.8, "Sector_Rank": 0.8, "Z_5": -1.0, "Efficiency_20": 0.3, "ATR_Pct": 0.05})
        self.assertAlmostEqual(
            score_wave_candidate(us_hi_atr, is_us=True, is_wave=True, vpvr_bonus=False)
            - score_wave_candidate(us_low_atr, is_us=True, is_wave=True, vpvr_bonus=False),
            12.0,
            places=6,
        )
        self.assertEqual(
            score_wave_candidate(us_hi_atr, is_us=False, is_wave=True),
            score_wave_candidate(us_low_atr, is_us=False, is_wave=True),
        )

    def test_dual_engine_protected_momentum_and_zero_shorting(self) -> None:
        dates = pd.bdate_range("2025-01-01", periods=240)
        # Rising leader AAA, flat-below-SMA200 BBB, choppy CCC
        aaa_close = np.linspace(100.0, 220.0, len(dates))
        bbb_close = np.concatenate([np.linspace(200.0, 180.0, 180), np.linspace(180.0, 90.0, len(dates) - 180)])
        ccc_close = np.linspace(100.0, 130.0, len(dates))

        def _mk(close_arr: np.ndarray) -> pd.DataFrame:
            return pd.DataFrame(
                {
                    "Open": close_arr * 0.995,
                    "High": close_arr * 1.01,
                    "Low": close_arr * 0.99,
                    "Close": close_arr,
                    "Volume": np.full(len(dates), 2_000_000.0),
                },
                index=dates,
            )

        ohlcv_map = {"AAA": _mk(aaa_close), "BBB": _mk(bbb_close), "CCC": _mk(ccc_close)}
        eval_dt = dates[215]

        # Blocked when breadth < 0.50 or SPY gate is False
        self.assertEqual(rank_protected_momentum_candidates(ohlcv_map, eval_dt, breadth_val=0.45, spy_ok=True), [])
        self.assertEqual(rank_protected_momentum_candidates(ohlcv_map, eval_dt, breadth_val=0.70, spy_ok=False), [])

        # Strict causality: mutating future prices after eval_dt must not alter ranking at eval_dt
        ranked_base = rank_protected_momentum_candidates(ohlcv_map, eval_dt, breadth_val=0.70, spy_ok=True)
        ohlcv_future = {k: v.copy() for k, v in ohlcv_map.items()}
        ohlcv_future["AAA"].loc[dates[216:], "Close"] *= 5.0
        ranked_mut = rank_protected_momentum_candidates(ohlcv_future, eval_dt, breadth_val=0.70, spy_ok=True)
        self.assertEqual(ranked_base, ranked_mut)
        syms = [r["symbol"] for r in ranked_base]
        self.assertIn("AAA", syms)
        self.assertNotIn("BBB", syms)  # BBB is below SMA200
        self.assertEqual(syms[0], "AAA")
        self.assertIn("dist_52w_high_pct", ranked_base[0])

        # SPY EMA50 gate
        spy_df = _mk(np.linspace(400.0, 520.0, len(dates)))
        spy_gate = compute_spy_ema50_gate(spy_df)
        self.assertTrue(bool(spy_gate.loc[eval_dt]))

        # Paper trader MOM_25 rule respects 3.0 ATR trail without max_hold cap
        state = {
            "market": "us",
            "strategy_mode": "dual_engine",
            "initial_capital": 100_000.0,
            "cash": 90_000.0,
            "fee_discount": 0.0,
            "tax_rate": 0.0,
            "target_days": 10,
            "latest_breadth_pct": 65.0,
            "positions": [
                {
                    "symbol": "AAA",
                    "name": "AAA",
                    "sleeve": "MOM_25",
                    "shares": 50,
                    "entry_price": 200.0,
                    "current_price": 220.0,
                    "entry_cost": 10_000.0,
                    "entry_atr": 5.0,
                    "trail_stop": 205.0,
                    "catastrophe_stop": 185.0,
                    "max_price_seen": 220.0,
                    "hold_days": 15,
                }
            ],
            "trades": [],
            "daily_snapshots": [],
        }
        _recompute_summary(state)
        self.assertEqual(state["positions"][0]["today_trail_mult"], 3.0)
        self.assertEqual(state["positions"][0]["today_ratchet_trigger"], 0.0)
        rule = _build_exit_rules_for_position(state["positions"][0], None, state)
        self.assertEqual(rule["max_hold_days"], 0)
        self.assertIn("長線動能25%", rule["rule_summary"])

        # Dual-engine replay sim must never go negative cash (zero leverage / zero shorting)
        breadth_s = pd.Series(0.70, index=dates)
        feats_map = {s: compute_horizon_features(df, market_breadth=breadth_s, atr_pct_min=0.005) for s, df in ohlcv_map.items()}
        res = _run_dual_engine_replay_sim(
            ohlcv_map,
            feats_map,
            breadth_s,
            spy_gate,
            {"AAA": "AAA", "BBB": "BBB", "CCC": "CCC"},
            {},
            start_date=dates[205].strftime("%Y-%m-%d"),
            initial_capital=100_000.0,
            build_charts=False,
            market="us",
        )
        self.assertEqual(res["metrics"]["mode"], "dual_engine")
        self.assertTrue(all(pt["equity"] > 0 for pt in res["equity_curve"]))
        self.assertTrue(all(0.0 <= pt["exposure_pct"] <= 100.5 for pt in res["equity_curve"]))

    def test_tw_daytrade_panic_gap_strictly_causal_and_zero_shorting(self) -> None:
        dates = pd.bdate_range("2025-01-01", periods=90)
        closes = np.linspace(100.0, 140.0, len(dates))
        opens = closes * 1.0
        # Inject a -5% panic gap down on bar 75 above SMA60 that recovers to prior close by EOD
        opens[75] = closes[74] * 0.95
        closes[75] = closes[74] * 0.995
        df = pd.DataFrame(
            {
                "Open": opens,
                "High": np.maximum(opens, closes) * 1.01,
                "Low": np.minimum(opens, closes) * 0.99,
                "Close": closes,
                "Volume": np.full(len(dates), 5_000_000.0),
            },
            index=dates,
        )
        feats_base = compute_daytrade_features(df)
        # Mutating future bars after index 75 must not alter bar 75 shifted features
        df_mut = df.copy()
        df_mut.iloc[76:, df_mut.columns.get_loc("Close")] *= 3.0
        feats_mut = compute_daytrade_features(df_mut)
        self.assertEqual(
            float(feats_base.iloc[75]["SMA60_p"]),
            float(feats_mut.iloc[75]["SMA60_p"]),
        )
        self.assertEqual(
            float(feats_base.iloc[75]["Gap"]),
            float(feats_mut.iloc[75]["Gap"]),
        )

        res = _sim_gap_strategy(
            {"2330": feats_base},
            {"2330": "台積電"},
            {"2330": {"name": "半導體"}},
            initial_capital=1_000_000.0,
            gap_threshold=-0.04,
            atr_min=0.0,
            slippage_bps=10.0,
            start_date=dates[65].strftime("%Y-%m-%d"),
            build_charts=True,
        )
        self.assertEqual(len(res["recent_trades"]), 1)
        tr = res["recent_trades"][0]
        self.assertEqual(tr["hold_days"], 0)
        self.assertGreater(tr["net_pnl"], 0)
        self.assertEqual(tr["date"], dates[75].strftime("%Y-%m-%d"))
        self.assertIn("Z_Gap", feats_base.columns)
        self.assertIn("ER20_p", feats_base.columns)

        res_z = _sim_gap_strategy(
            {"2330": feats_base},
            {"2330": "台積電"},
            {"2330": {"name": "半導體"}},
            initial_capital=1_000_000.0,
            gap_threshold=-0.025,
            z_gap_threshold=-1.5,
            atr_min=0.0,
            slippage_bps=10.0,
            start_date=dates[65].strftime("%Y-%m-%d"),
            build_charts=False,
        )
        self.assertEqual(len(res_z["recent_trades"]), 1)

    def test_new_quant_indicators_causal_and_return_priority_screening(self) -> None:
        df_a = _make_ohlcv(n_days=280, seed=11, drift=0.004)
        df_b = _make_ohlcv(n_days=280, seed=22, drift=-0.001)

        feats_orig = compute_horizon_features(df_a, require_hot_sector_vol=False, require_trust_acc=False)
        expected_cols = (
            "OBV_Slope_20",
            "CMF_20",
            "MFI_14",
            "ADX_14",
            "DI_Spread",
            "Dist_52W_High",
            "BB_KC_Ratio",
            "Sharpe_Mom_60",
            "Ret60",
        )
        for col in expected_cols:
            self.assertIn(col, feats_orig.columns)

        # Strict causality: mutating future bars (> 210) must not change bar 210 values
        df_mut = df_a.copy()
        for col in ("Open", "High", "Low", "Close", "Volume"):
            df_mut.iloc[211:, df_mut.columns.get_loc(col)] *= 2.5
        feats_mut = compute_horizon_features(df_mut, require_hot_sector_vol=False, require_trust_acc=False)
        for col in expected_cols:
            self.assertAlmostEqual(
                float(feats_orig.iloc[210][col]),
                float(feats_mut.iloc[210][col]),
                places=8,
                msg=f"Indicator {col} leaked future bar data!",
            )

        res = screen_high_winrate_stocks(
            {"AAA": df_a, "BBB": df_b},
            name_map={"AAA": "Leader", "BBB": "Laggard"},
            min_win_rate_pct=40.0,
            min_trades=2,
            hot_sector_filter=False,
            atr_pct_min=0.005,
            sort_by="return_priority",
        )
        self.assertEqual(res["sort_by"], "return_priority")
        self.assertTrue(len(res["qualified_stocks"]) >= 1)
        top = res["qualified_stocks"][0]
        for k in ("return_priority_score", "total_return_pct", "adx_14", "cmf_20", "obv_slope_20", "mfi_14", "dist_52w_high_pct", "bb_kc_ratio", "sharpe_mom_60"):
            self.assertIn(k, top)

    def test_tw_dual_medquant_and_us_wave_defaults(self) -> None:
        from quant_engine.paper_trader import _build_exit_rules_for_position, _default_state
        from quant_engine.replay import _run_tri_engine_replay_sim
        from quant_engine.strategies import (
            compute_universe_breadth,
            passes_tw_breakout_b5_entry,
            passes_tw_medquant_entry,
            score_tw_breakout_b5_candidate,
            score_tw_medquant_candidate,
        )

        # 1. Verify market-specific defaults after exp-025 user promotion (TW=tri_engine TW-2E3 6 slots 3M/3B, US=wave_compound 3 slots)
        tw_st = _default_state("tw")
        us_st = _default_state("us")
        self.assertEqual(tw_st["strategy_mode"], "tri_engine")
        self.assertEqual(tw_st["max_positions"], 6)
        self.assertEqual(us_st["strategy_mode"], "wave_compound")
        self.assertEqual(us_st["max_positions"], 3)

        # 2. Verify causal MedQuant (with Bias_60 <= 45% anti-exhaustion guard) & B5 Breakout gate
        good_row = pd.Series(
            {
                "Pit_Top100": True,
                "Close": 105.0,
                "EMA_20": 100.0,
                "EMA_60": 95.0,
                "ADX_14": 24.0,
                "CMF_20": 0.12,
                "Dist_52W_High": -0.08,
                "RSI_3": 38.0,
                "Bias_60": 0.105,
                "Sharpe_Mom_60": 1.8,
                "ATR": 3.0,
            }
        )
        bad_row = good_row.copy()
        bad_row["CMF_20"] = -0.05
        overheated_row = good_row.copy()
        overheated_row["Bias_60"] = 0.55
        self.assertTrue(passes_tw_medquant_entry(good_row))
        self.assertFalse(passes_tw_medquant_entry(bad_row))
        self.assertFalse(passes_tw_medquant_entry(overheated_row))
        self.assertGreater(score_tw_medquant_candidate(good_row), 50.0)

        bo_row = pd.Series(
            {
                "Pit_Top100": True,
                "Close": 2077.6,
                "High_60_Prev": 1963.3,
                "EMA_20": 1726.7,
                "EMA_60": 1649.7,
                "Dist_52W_High": 0.0,
                "Vol_Ratio_20": 1.79,
                "ADX_14": 27.8,
                "Sector_Rank": 0.73,
                "Trust_5D_Ratio": 0.0512,
                "Insti_5D_Ratio": 0.0512,
                "CMF_20": -0.10,
                "Bias_60": 0.259,
                "Sharpe_Mom_60": 1.2,
                "Efficiency_20": 0.42,
                "BB_KC_Ratio": 1.10,
                "ATR": 80.0,
            }
        )
        self.assertTrue(passes_tw_breakout_b5_entry(bo_row))
        self.assertGreater(score_tw_breakout_b5_candidate(bo_row), 50.0)
        bo_low_vol = bo_row.copy()
        bo_low_vol["Vol_Ratio_20"] = 0.9
        self.assertFalse(passes_tw_breakout_b5_entry(bo_low_vol))

        # 3. Verify MED_33 & BO_33 exit rule summaries
        med_rule = _build_exit_rules_for_position(
            {
                "symbol": "2330",
                "name": "台積電",
                "sleeve": "MED_33",
                "entry_price": 1000.0,
                "entry_atr": 25.0,
                "trail_stop": 937.5,
                "catastrophe_stop": 925.0,
                "hold_days": 5,
            },
            None,
            {"fee_discount": 0.60, "tax_rate": 0.003, "strategy_mode": "tri_engine", "market": "tw"},
        )
        self.assertEqual(med_rule["max_hold_days"], 28)
        self.assertAlmostEqual(med_rule["ratchet_trigger_price"], 1025.0, places=2)
        self.assertIn("中線量化50%", med_rule["rule_summary"])

        bo_rule = _build_exit_rules_for_position(
            {
                "symbol": "2454",
                "name": "聯發科",
                "sleeve": "BO_33",
                "entry_price": 2100.0,
                "entry_atr": 80.0,
                "trail_stop": 1924.0,
                "catastrophe_stop": 1860.0,
                "hold_days": 4,
            },
            None,
            {"fee_discount": 0.60, "tax_rate": 0.003, "strategy_mode": "tri_engine", "market": "tw"},
        )
        self.assertEqual(bo_rule["max_hold_days"], 60)
        self.assertAlmostEqual(bo_rule["ratchet_trigger_price"], 2220.0, places=2)
        self.assertIn("突破起爆50% B5・3倉", bo_rule["rule_summary"])

        # 4. Verify TW tri_engine replay executes 34% Wave + 33% MedQuant + 33% B5 Breakout strictly long-only
        df1 = _make_ohlcv(n_days=280, seed=101, drift=0.003)
        df2 = _make_ohlcv(n_days=280, seed=202, drift=0.0025)
        bounded = {"2330": df1, "2454": df2}
        breadth = compute_universe_breadth(bounded)
        feats_map = {
            s: compute_horizon_features(df, market_breadth=breadth, require_hot_sector_vol=False, require_trust_acc=False)
            for s, df in bounded.items()
        }
        res = _run_tri_engine_replay_sim(
            bounded,
            feats_map,
            breadth,
            {"2330": "台積電", "2454": "聯發科"},
            {"2330": {"code": "SEMI", "name": "半導體"}, "2454": {"code": "SEMI", "name": "半導體"}},
            start_date=df1.index[150].strftime("%Y-%m-%d"),
            initial_capital=100_000.0,
            odd_lot=True,
            build_charts=False,
        )
        self.assertEqual(res["metrics"]["mode"], "tri_engine")
        self.assertEqual(res["metrics"]["market"], "tw")
        for tr in res["trades"]:
            self.assertGreater(tr["shares"], 0)

    def test_paper_recommended_candidates_and_manual_buy(self) -> None:
        from quant_engine.paper_trader import _build_recommended_candidates, manual_buy_position

        idx = pd.bdate_range("2026-11-01", periods=5)
        f_pb = pd.DataFrame(
            {
                "Close": [100.0, 101.0, 102.0, 103.0, 104.0],
                "ATR": [4.0] * 5,
                "EMA_20": [98.0] * 5,
                "EMA_60": [92.0] * 5,
                "EMA_20_Slope": [0.5] * 5,
                "ADX_14": [28.0] * 5,
                "CMF_20": [0.12] * 5,
                "Dist_52W_High": [-0.04] * 5,
                "Z_5": [-1.1] * 5,
                "RSI_3": [32.0] * 5,
                "Efficiency_20": [0.35] * 5,
                "Stabilized": [True] * 5,
                "High_60_Prev": [110.0] * 5,
                "Vol_Ratio_20": [1.1] * 5,
                "Bias_60": [0.13] * 5,
                "Trust_5D_Ratio": [0.01] * 5,
                "Insti_5D_Ratio": [0.01] * 5,
                "Sector_Rank": [0.85] * 5,
                "Sharpe_Mom_60": [1.4] * 5,
            },
            index=idx,
        )
        f_bo = f_pb.copy()
        f_bo["Close"] = 120.0
        f_bo["High_60_Prev"] = 115.0
        f_bo["Dist_52W_High"] = -0.01
        f_bo["Vol_Ratio_20"] = 2.0
        f_bo["RSI_3"] = 78.0
        f_bo["Z_5"] = 1.5
        f_bo["Stabilized"] = False

        mock_state = {
            "initialized": True,
            "market": "tw",
            "currency": "NTD",
            "strategy_mode": "tri_engine",
            "initial_capital": 1_000_000.0,
            "cash": 1_000_000.0,
            "target_days": 10,
            "odd_lot": True,
            "max_positions": 9,
            "fee_discount": 0.60,
            "tax_rate": 0.003,
            "slippage_bps": 10.0,
            "positions": [],
            "trades": [],
            "daily_snapshots": [{"date": "2026-12-11", "equity": 1_000_000.0}],
            "tomorrow_plan": {"buy_watchlist": [], "recommended_candidates": [], "exit_watch_rules": []},
        }

        recs = _build_recommended_candidates(
            feature_map={"2330": f_pb, "2454": f_bo},
            live_map={},
            name_map={"2330": "台積電", "2454": "聯發科"},
            sector_map={"2330": {"name": "半導體"}, "2454": {"name": "IC設計"}},
            held_syms=set(),
            latest_breadth=0.22,
            total_eq=1_000_000.0,
            state=mock_state,
            limit=8,
        )
        self.assertEqual(len(recs), 2)
        by_sym = {r["symbol"]: r for r in recs}
        self.assertEqual(by_sym["2330"]["pullback_passed"], 6)
        self.assertEqual(by_sym["2330"]["best_track"], "pullback")
        # TW-2E3 default sizing is inv_atr_mild (0.70x–1.35x around 16.5% -> 11.5%..22.3%)
        self.assertGreaterEqual(by_sym["2330"]["planned_weight_pct"], 11.5)
        self.assertLessEqual(by_sym["2330"]["planned_weight_pct"], 22.3)
        self.assertTrue(any("紅燈鎖" in m for m in by_sym["2330"]["missing_checks"]))
        self.assertEqual(by_sym["2454"]["breakout_passed"], 6)
        self.assertEqual(by_sym["2454"]["best_track"], "breakout")
        self.assertGreaterEqual(by_sym["2454"]["planned_weight_pct"], 11.5)
        self.assertLessEqual(by_sym["2454"]["planned_weight_pct"], 22.3)
        self.assertEqual(by_sym["2454"]["name"], "聯發科")

        # Manual buy should create a long-only position with auto-stops and deduct cash
        mock_state["tomorrow_plan"]["recommended_candidates"] = list(recs)
        hist_df = _make_ohlcv(n_days=90, seed=55, drift=0.002)
        with (
            patch("quant_engine.paper_trader.load_paper_state", return_value=mock_state),
            patch("quant_engine.paper_trader.save_paper_state", side_effect=lambda s, m="tw": s),
            patch("quant_engine.paper_trader.fetch_stock_history", return_value=hist_df),
            patch("quant_engine.paper_trader.fetch_realtime_quotes", return_value=[]),
            patch("quant_engine.paper_trader._sync_paper_journal_md", return_value=None),
        ):
            updated = manual_buy_position("2454", market="tw", weight_pct=15.0, sleeve="BO_33")
        self.assertEqual(len(updated["positions"]), 1)
        pos = updated["positions"][0]
        self.assertEqual(pos["symbol"], "2454")
        self.assertEqual(pos["name"], "聯發科")
        self.assertEqual(pos["sleeve"], "BO_33")
        self.assertEqual(pos["sector_code"], "MANUAL_2454")
        self.assertGreater(pos["shares"], 0)
        self.assertLess(updated["cash"], 1_000_000.0)
        self.assertLess(pos["trail_stop"], pos["entry_price"])
        self.assertLess(pos["catastrophe_stop"], pos["trail_stop"])
        self.assertEqual(len(updated["tomorrow_plan"]["exit_watch_rules"]), 1)
        # Bought symbol should be removed from recommended_candidates
        self.assertFalse(any(r["symbol"] == "2454" for r in updated["tomorrow_plan"]["recommended_candidates"]))

    def test_exp023_convexity_guards_tw_med_atr25_and_us_winhold120(self) -> None:
        from quant_engine.strategies import compute_wave_max_hold_days, passes_tw_medquant_entry

        # 1. TW MedQuant must reject slow low-vol stocks (ATR% < 2.5%) and accept >= 2.5%
        slow_bank = pd.Series(
            {
                "Pit_Top100": True,
                "Close": 100.0,
                "ATR": 1.8,  # 1.8% < 2.5% -> reject
                "EMA_20": 98.0,
                "EMA_60": 95.0,
                "ADX_14": 25.0,
                "CMF_20": 0.10,
                "Dist_52W_High": -0.04,
                "RSI_3": 30.0,
                "Bias_60": 0.05,
            }
        )
        self.assertFalse(passes_tw_medquant_entry(slow_bank))
        fast_leader = slow_bank.copy()
        fast_leader["ATR"] = 3.0  # 3.0% >= 2.5% -> pass
        self.assertTrue(passes_tw_medquant_entry(fast_leader))

        # 2. US Winner-Only Hold Extension (120d only for US winners >= +15% holding above EMA20)
        self.assertEqual(compute_wave_max_hold_days(is_us=True, entry_price=100.0, close_price=120.0, ema20=115.0), 120)
        self.assertEqual(compute_wave_max_hold_days(is_us=True, entry_price=100.0, close_price=110.0, ema20=105.0), 60)
        self.assertEqual(compute_wave_max_hold_days(is_us=True, entry_price=100.0, close_price=120.0, ema20=125.0), 60)
        self.assertEqual(compute_wave_max_hold_days(is_us=False, entry_price=100.0, close_price=140.0, ema20=120.0), 60)

    def test_exp024_cross_domain_sox_lead_qqq_sweep_and_persistent_cache(self) -> None:
        from quant_engine.data_sources import _CACHE_DIR
        from quant_engine.macro_signals import (
            compute_tw_sox_early_b5_series,
            compute_us_qqq_sweep_gate_series,
        )
        from quant_engine.paper_trader import _build_exit_rules_for_position

        # 1. Persistent cache must reside in project .quant_cache, not /tmp
        self.assertEqual(_CACHE_DIR.name, ".quant_cache")
        self.assertNotIn("/tmp/", str(_CACHE_DIR))

        # 2. TW ^SOX lead-lag must strictly shift by 1 day (zero same-day lookahead)
        dates = pd.bdate_range("2025-01-01", periods=80)
        sox_base = pd.Series(np.linspace(4000.0, 5600.0, len(dates)), index=dates)
        sig_base = compute_tw_sox_early_b5_series(dates, macro_closes={"SOX": sox_base})
        self.assertTrue(bool(sig_base.iloc[-1]))

        # Mutating SOX on date T (index 50) must NOT change TW signal on date T (index 50)
        sox_mut = sox_base.copy()
        sox_mut.iloc[50:] = 1000.0
        sig_mut = compute_tw_sox_early_b5_series(dates, macro_closes={"SOX": sox_mut})
        self.assertEqual(bool(sig_base.iloc[50]), bool(sig_mut.iloc[50]))
        # Date T+1 (index 51) DOES reflect the crash from date T
        self.assertFalse(bool(sig_mut.iloc[51]))

        # 3. US-X2 Clean-Trend 2-factor macro gate (QQQ >= EMA50 & VIX/VIX3M < 1.05 — removes VIX < 22 whipsaw!)
        qqq = pd.Series(np.linspace(400.0, 520.0, len(dates)), index=dates)
        vix_high_recover = pd.Series(np.full(len(dates), 26.0), index=dates)  # VIX=26 (>22!) during V-recovery, ratio=26/28=0.93 < 1.05
        vix3m = pd.Series(np.full(len(dates), 28.0), index=dates)
        brd = pd.Series(np.full(len(dates), 0.60), index=dates)
        gate_ok = compute_us_qqq_sweep_gate_series(
            dates, brd, macro_closes={"QQQ": qqq, "VIX": vix_high_recover, "VIX3M": vix3m}
        )
        self.assertTrue(bool(gate_ok.iloc[-1]))

        # True panic VIX backwardation (VIX / VIX3M >= 1.05) must immediately turn off TQQQ sweep
        vix_inv = vix_high_recover.copy()
        vix_inv.iloc[-1] = 30.0  # 30/28 = 1.071 >= 1.05 -> panic backwardation!
        gate_inv = compute_us_qqq_sweep_gate_series(
            dates, brd, macro_closes={"QQQ": qqq, "VIX": vix_inv, "VIX3M": vix3m}
        )
        self.assertFalse(bool(gate_inv.iloc[-1]))

        # QQQ trend break (< EMA50) must turn off TQQQ sweep
        qqq_bad = qqq.copy()
        qqq_bad.iloc[-1] = 350.0
        gate_trend = compute_us_qqq_sweep_gate_series(
            dates, brd, macro_closes={"QQQ": qqq_bad, "VIX": vix_high_recover, "VIX3M": vix3m}
        )
        self.assertFalse(bool(gate_trend.iloc[-1]))

        # 4. Paper trader QQQ_SWEEP (TQQQ 65%) exit rule summary
        qqq_rule = _build_exit_rules_for_position(
            {
                "symbol": "TQQQ",
                "name": "ProShares TQQQ (宏觀閒置停泊)",
                "sleeve": "QQQ_SWEEP",
                "entry_price": 50.0,
                "entry_atr": 1.5,
                "trail_stop": 0.0,
                "hold_days": 3,
            },
            None,
            {"fee_discount": 0.0, "tax_rate": 0.0, "strategy_mode": "wave_compound", "market": "us"},
        )
        self.assertEqual(qqq_rule["hard_stop_price"], 0.0)
        self.assertIn("宏觀閒置停泊 TQQQ", qqq_rule["rule_summary"])

    def test_stock_search_fuzzy_cross_market_and_name_resolution(self) -> None:
        from quant_engine.api import _resolve_symbol_and_market, _search_catalog_items

        # 1. Typo fuzzy matching (e.g. TALA -> TSLA, NVAD -> NVDA)
        tala_hits = _search_catalog_items("tala", "us", limit=5)
        self.assertTrue(any(h["symbol"] == "TSLA" and h.get("fuzzy") for h in tala_hits))
        nvad_hits = _search_catalog_items("nvad", "us", limit=5)
        self.assertTrue(any(h["symbol"] == "NVDA" and h.get("fuzzy") for h in nvad_hits))

        # 2. Cross-market symbol auto-detection & Chinese/English company name resolution
        self.assertEqual(_resolve_symbol_and_market("2330", "us"), ("2330", "tw"))
        self.assertEqual(_resolve_symbol_and_market("00631L", "us"), ("00631L", "tw"))
        self.assertEqual(_resolve_symbol_and_market("TSLA", "tw"), ("TSLA", "us"))
        self.assertEqual(_resolve_symbol_and_market("TSLA Tesla 特斯拉", "us"), ("TSLA", "us"))
        self.assertEqual(_resolve_symbol_and_market("tesla", "us"), ("TSLA", "us"))
        self.assertEqual(_resolve_symbol_and_market("輝達", "us"), ("NVDA", "us"))
        self.assertEqual(_resolve_symbol_and_market("台積電", "tw"), ("2330", "tw"))

        # 3. 404 response for unknown ticker returns helpful suggestions
        with patch("quant_engine.api.fetch_us_stock_history", return_value=pd.DataFrame()):
            st, body = self._call_asgi("/api/stock/TALA/analysis", "market=us&years=3&horizon=auto&live=false")
        self.assertEqual(st, 404)
        self.assertTrue(any(s["symbol"] == "TSLA" for s in body.get("suggestions", [])))

    def test_capital_allocator_and_daily_pnl_accounting_conservation(self) -> None:
        from quant_engine.paper_trader import (
            _build_daily_stock_pnl_breakdown,
            _compute_slot_weight,
            _recompute_summary,
            recommend_capital_allocation,
        )

        # 1. Capital-tier allocator recommendations
        tw_rec = recommend_capital_allocation("tw", 100_000.0)
        self.assertEqual(tw_rec["recommended_sizing_mode"], "inv_atr_mild")
        self.assertTrue(tw_rec["recommended_odd_lot"])
        self.assertEqual(tw_rec["recommended_max_positions"], 6)

        us_rec = recommend_capital_allocation("us", 10_000.0)
        self.assertEqual(us_rec["recommended_sizing_mode"], "equal")
        self.assertTrue(us_rec["recommended_fractional"])
        self.assertEqual(us_rec["recommended_max_positions"], 3)
        self.assertEqual(us_rec["tqqq_sweep_pct"], 65.0)

        # InvATR_Mild scales down high-volatility stocks and scales up calmer stocks within [0.70x, 1.35x]
        w_hi = _compute_slot_weight(0.165, "inv_atr_mild", 0.08, is_us=False)
        w_lo = _compute_slot_weight(0.165, "inv_atr_mild", 0.018, is_us=False)
        self.assertAlmostEqual(w_hi, 0.165 * 0.70, places=5)
        self.assertAlmostEqual(w_lo, 0.165 * 1.35, places=5)

        # 2. Strict accounting conservation across HOLD + NEW_BUY + CLOSED + fractional US shares + TQQQ sweep
        # Day 1 end state: cash=2000, HOLD NVDA (20.5 sh @ 100 = 2050), HOLD AAPL (10 sh @ 200 = 2000), HOLD TQQQ (50 sh @ 40 = 2000) -> prev_equity = 8050
        # Day 2 events:
        #   - CLOSED AAPL (10 sh, prev_close=200 -> net proceeds 2150 -> today_pnl = +150)
        #   - HOLD NVDA (20.5 sh, 100 -> 112 -> today_pnl = +246)
        #   - NEW_BUY MSFT (5.25 sh, entry_cost=2100.50, close=410 -> cur_val=2152.50 -> today_pnl = +52.00)
        #   - HOLD TQQQ (50 sh, 40 -> 38.50 -> today_pnl = -75.00)
        # Ending cash = 2000 + 2150 - 2100.50 = 2049.50
        # Ending invested = 20.5*112 (2296) + 5.25*410 (2152.50) + 50*38.50 (1925) = 6373.50
        # Ending equity = 2049.50 + 6373.50 = 8423.00 -> Delta = +373.00 == 150 + 246 + 52 - 75 = +373.00!
        state = {
            "market": "us",
            "currency": "USD",
            "initial_capital": 10_000.0,
            "cash": 2049.50,
            "fee_discount": 0.0,
            "tax_rate": 0.0,
            "strategy_mode": "wave_compound",
            "target_days": 10,
            "latest_breadth_pct": 65.0,
            "positions": [
                {
                    "symbol": "NVDA", "name": "NVIDIA 輝達", "sleeve": "WAVE_75",
                    "shares": 20.5, "entry_date": "2026-12-14", "entry_price": 98.0,
                    "entry_cost": 2009.0, "entry_atr": 3.0, "trail_stop": 91.4,
                    "prev_close_price": 100.0, "current_price": 112.0, "max_price_seen": 112.0, "hold_days": 2,
                },
                {
                    "symbol": "MSFT", "name": "Microsoft 微軟", "sleeve": "WAVE_75",
                    "shares": 5.25, "entry_date": "2026-12-15", "entry_price": 400.1,
                    "entry_cost": 2100.50, "entry_atr": 8.0, "trail_stop": 382.5,
                    "prev_close_price": None, "current_price": 410.0, "max_price_seen": 410.0, "hold_days": 1,
                },
                {
                    "symbol": "TQQQ", "name": "ProShares TQQQ", "sleeve": "QQQ_SWEEP",
                    "shares": 50.0, "entry_date": "2026-12-14", "entry_price": 39.5,
                    "entry_cost": 1975.0, "entry_atr": 1.2, "trail_stop": 0.0,
                    "prev_close_price": 40.0, "current_price": 38.5, "max_price_seen": 40.0, "hold_days": 2,
                },
            ],
            "trades": [
                {
                    "symbol": "AAPL", "name": "Apple 蘋果", "sleeve": "WAVE_75",
                    "entry_date": "2026-12-14", "exit_date": "2026-12-15",
                    "entry_price": 195.0, "exit_price": 215.0,
                    "prev_snapshot_price": 200.0, "entry_cost": 1950.0, "net_proceeds": 2150.0,
                    "shares": 10, "hold_days": 2, "net_pnl": 200.0, "return_pct": 10.26, "exit_reason": "CHANDELIER_WAVE",
                }
            ],
            "daily_snapshots": [{"date": "2026-12-14", "equity": 8050.0}],
        }
        _recompute_summary(state, as_of_date="2026-12-15")
        rows, tot_pnl, eq_delta, gap = _build_daily_stock_pnl_breakdown(state, "2026-12-15", 8050.0, 8423.0)
        self.assertEqual(len(rows), 4)
        self.assertAlmostEqual(tot_pnl, 373.0, places=2)
        self.assertAlmostEqual(eq_delta, 373.0, places=2)
        self.assertLess(abs(gap), 0.01)
        by_sym = {r["symbol"]: r for r in rows}
        self.assertEqual(by_sym["NVDA"]["status"], "HOLD")
        self.assertAlmostEqual(by_sym["NVDA"]["today_pnl"], 246.0, places=2)
        self.assertEqual(by_sym["MSFT"]["status"], "NEW_BUY")
        self.assertAlmostEqual(by_sym["MSFT"]["today_pnl"], 52.0, places=2)
        self.assertEqual(by_sym["AAPL"]["status"], "CLOSED")
        self.assertAlmostEqual(by_sym["AAPL"]["today_pnl"], 150.0, places=2)
        self.assertAlmostEqual(by_sym["TQQQ"]["today_pnl"], -75.0, places=2)
        self.assertAlmostEqual(sum(r["contribution_pct"] for r in rows), (373.0 / 8050.0) * 100.0, places=1)

        # 3. API endpoint /api/paper/recommend-allocation
        st_rec, b_rec = self._call_asgi("/api/paper/recommend-allocation", "market=tw&capital=100000")
        self.assertEqual(st_rec, 200)
        self.assertEqual(b_rec["recommended_sizing_mode"], "inv_atr_mild")

        # 4. _sync_today_snapshot must create a new day snapshot when positions exist on a newer date
        from quant_engine.paper_trader import _sync_today_snapshot, run_scheduled_paper_tick
        snap_state = {
            "market": "tw",
            "initial_capital": 100_000.0,
            "cash": 80_000.0,
            "fee_discount": 0.6,
            "tax_rate": 0.003,
            "strategy_mode": "tri_engine",
            "target_days": 10,
            "positions": [
                {
                    "symbol": "2330", "name": "台積電", "sleeve": "BO_33",
                    "shares": 20, "entry_date": "2026-12-17", "entry_price": 1000.0,
                    "entry_cost": 20_000.0, "entry_atr": 25.0, "trail_stop": 945.0,
                    "prev_close_price": None, "current_price": 1050.0, "max_price_seen": 1050.0, "hold_days": 1,
                }
            ],
            "trades": [],
            "daily_snapshots": [{"date": "2026-12-16", "equity": 100_000.0}],
        }
        _recompute_summary(snap_state, as_of_date="2026-12-17")
        _sync_today_snapshot(snap_state, "2026-12-17")
        self.assertEqual(len(snap_state["daily_snapshots"]), 2)
        self.assertEqual(snap_state["daily_snapshots"][-1]["date"], "2026-12-17")
        self.assertAlmostEqual(snap_state["daily_snapshots"][-1]["daily_pnl"], 1000.0, places=1)
        self.assertLess(abs(snap_state["daily_snapshots"][-1]["accounting_gap"]), 1.0)

        # 5. Scheduler must NOT mark holiday when settled_checker returns None (network outage)
        net_state = {
            "initialized": True, "status": "ACTIVE", "auto_schedule_enabled": True,
            "market": "tw", "last_auto_market_date": "2026-12-16",
            "tomorrow_plan": {"analysis_close_date": "2026-12-16"}, "positions": [],
        }
        with (
            patch("quant_engine.paper_trader.load_paper_state", return_value=dict(net_state)),
            patch("quant_engine.paper_trader.save_paper_state") as mock_save,
        ):
            # 16:00 TST (more than 90 min past 13:45 TST) with network error (None)
            t_outage = datetime(2026, 12, 23, 8, 0, tzinfo=timezone.utc)
            res_outage = run_scheduled_paper_tick(now_utc=t_outage, settled_checker=lambda m, d: None)
        self.assertEqual(res_outage["tw"], "network_unavailable:2026-12-23")
        mock_save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
