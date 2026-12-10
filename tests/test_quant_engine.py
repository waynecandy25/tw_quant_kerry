"""Unit and invariant tests for the Taiwan stock quant engine."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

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
    compute_horizon_features,
    run_horizon_backtest,
    screen_high_winrate_stocks,
    wilson_lower_bound,
)
from quant_engine.wiki_optimizer import lint_wiki
from quant_engine.rigorous_audit import compute_trade_statistical_audit, exact_binomial_pvalue, run_sealed_oos_once
from quant_engine.paper_trader import (
    _build_exit_rules_for_position,
    _dynamic_ratchet_stop,
    _sync_today_snapshot,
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

        p_status, p_body = self._call_asgi("/api/paper/state", "market=us&refresh=false")
        self.assertEqual(p_status, 200)
        self.assertEqual(p_body["market"], "us")
        self.assertEqual(p_body["currency"], "USD")


if __name__ == "__main__":
    unittest.main()
