"""Starlette REST API exposing live Taiwan stock quotes, portfolio backtesting, and OpenStock-ready payloads."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
from typing import Any

import numpy as np
import pandas as pd
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from quant_engine.backtester import PortfolioBacktestConfig, run_portfolio_backtest, run_walk_forward
from quant_engine.data_sources import (
    fetch_liquid_tw_universe,
    fetch_market_snapshot,
    fetch_realtime_quotes,
    fetch_stock_history,
    fetch_tw_sector_map,
    fetch_universe_histories,
    normalize_symbol,
)
from quant_engine.indicators import compute_stock_features
from quant_engine.strategies import (
    HORIZON_SPECS,
    compute_horizon_features,
    run_horizon_backtest,
    screen_high_winrate_stocks,
    select_best_horizon,
)
from quant_engine.wiki_optimizer import RAW_DIR, WIKI_DIR, lint_wiki
from quant_engine.rigorous_audit import (
    CONSERVATIVE_COSTS,
    RULE_JUSTIFICATIONS,
    SEALED_LOCK_PATH,
    TRIAL_REGISTRY_PATH,
    US_SEALED_LOCK_PATH,
)
from quant_engine.paper_trader import (
    adjust_position_stop,
    init_paper_account,
    load_paper_state,
    manual_close_position,
    refresh_live_mtm,
    run_daily_cycle,
    run_scheduled_paper_tick,
    set_auto_schedule,
)
from quant_engine.replay import run_causal_2026_replay
from quant_engine.us_market import (
    fetch_us_market_snapshot,
    fetch_us_realtime_quotes,
    fetch_us_sector_map,
    fetch_us_stock_history,
    fetch_us_universe,
    fetch_us_universe_histories,
    normalize_us_symbol,
)

DEFAULT_TW_UNIVERSE = [
    "2330", "2454", "2317", "2382", "3231", "2308", "3711", "2303", "2881", "2882",
    "2603", "2609", "3017", "3661", "6669", "3034", "2379", "3008", "2345", "2059",
    "3443", "5274", "6515", "8069", "3529", "4966", "6488", "3293", "8299", "6239",
]

DEFAULT_US_UNIVERSE = [
    "NVDA", "AVGO", "AMD", "AAPL", "MSFT", "GOOGL", "AMZN", "META", "TSLA", "NFLX",
    "PLTR", "CRWD", "ANET", "MU", "MRVL", "LLY", "COST", "JPM", "GS", "GE",
]


def _resolve_market(raw_market: str | None, symbol: str | None = None) -> str:
    if raw_market and str(raw_market).lower() in ("tw", "us"):
        return str(raw_market).lower()
    if symbol:
        clean = symbol.strip().upper()
        if clean.isdigit() or clean.endswith((".TW", ".TWO")):
            return "tw"
        return "us"
    return "tw"


def _clean_float(val: Any) -> float | None:
    if val is None:
        return None
    f = float(val)
    return None if (np.isnan(f) or np.isinf(f)) else round(f, 4)


async def health(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "tw-quant-engine"})


async def get_quotes(request: Request) -> JSONResponse:
    mkt = _resolve_market(request.query_params.get("market"))
    default_syms = "NVDA,AAPL,MSFT,AVGO,SPY,QQQ" if mkt == "us" else "2330,2454,2317,8069"
    raw = request.query_params.get("symbols", default_syms)
    symbols = [s.strip() for s in raw.split(",") if s.strip()]
    if not symbols:
        return JSONResponse({"error": "symbols query parameter is required"}, status_code=400)
    try:
        quotes = fetch_us_realtime_quotes(symbols) if mkt == "us" else fetch_realtime_quotes(symbols)
        return JSONResponse({"market": mkt, "count": len(quotes), "quotes": [q.to_dict() for q in quotes]})
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)


async def get_market_snapshot_endpoint(request: Request) -> JSONResponse:
    mkt = _resolve_market(request.query_params.get("market"))
    limit = int(request.query_params.get("limit", "100"))
    sort_by = request.query_params.get("sort_by", "turnover")
    try:
        df = fetch_us_market_snapshot(limit=max(limit, 60)) if mkt == "us" else fetch_market_snapshot()
        if not df.empty and sort_by in df.columns:
            df = df.sort_values(sort_by, ascending=False)
        records = df.head(limit).replace({np.nan: None}).to_dict(orient="records")
        return JSONResponse({"market": mkt, "total": len(df), "items": records})
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)


async def get_stock_analysis(request: Request) -> JSONResponse:
    raw_sym = request.path_params["symbol"]
    mkt = _resolve_market(request.query_params.get("market"), symbol=raw_sym)
    is_us = mkt == "us"
    symbol = normalize_us_symbol(raw_sym) if is_us else normalize_symbol(raw_sym)
    years = int(request.query_params.get("years", "3"))
    horizon_param = request.query_params.get("horizon", "auto").lower()
    include_live = request.query_params.get("live", "true").lower() == "true"

    try:
        hist = fetch_us_stock_history(symbol, years=years) if is_us else fetch_stock_history(symbol, years=years, include_chips=True)
        if hist.empty:
            return JSONResponse({"error": f"No historical data found for {symbol}"}, status_code=404)

        live_quote = None
        if include_live:
            try:
                quotes = fetch_us_realtime_quotes([symbol]) if is_us else fetch_realtime_quotes([symbol])
                if quotes:
                    q = quotes[0]
                    live_quote = q.to_dict()
                    if q.timestamp and not np.isnan(q.price) and not np.isnan(q.open):
                        today_str = q.timestamp.split()[0].replace("/", "-")
                        if len(today_str) == 8 and today_str.isdigit():
                            today_str = f"{today_str[:4]}-{today_str[4:6]}-{today_str[6:8]}"
                        today_dt = pd.to_datetime(today_str, errors="coerce")
                        if pd.notna(today_dt) and today_dt >= hist.index[-1]:
                            if today_dt in hist.index:
                                hist.loc[today_dt, "Open"] = q.open
                                hist.loc[today_dt, "High"] = max(float(hist.loc[today_dt, "High"]), float(q.high))
                                hist.loc[today_dt, "Low"] = min(float(hist.loc[today_dt, "Low"]), float(q.low))
                                hist.loc[today_dt, "Close"] = q.price
                                if q.volume_shares > 0:
                                    hist.loc[today_dt, "Volume"] = float(q.volume_shares)
                            else:
                                new_row = {
                                    "Open": q.open,
                                    "High": q.high,
                                    "Low": q.low,
                                    "Close": q.price,
                                    "Volume": float(q.volume_shares),
                                }
                                if not is_us:
                                    new_row.update({"Foreign_Net": 0.0, "Trust_Net": 0.0, "Dealer_Net": 0.0})
                                hist.loc[today_dt] = new_row
            except Exception:
                live_quote = None

        feats_legacy = compute_stock_features(hist)
        h_feats = compute_horizon_features(hist, atr_pct_min=0.015 if is_us else 0.022)
        fee_disc = 0.0 if is_us else 0.28
        tax_r = 0.0 if is_us else 0.003
        slip_bps = 5.0
        best_h, per_h = select_best_horizon(
            symbol,
            hist,
            precomputed=h_feats,
            fee_discount=fee_disc,
            tax_rate=tax_r,
            slippage_bps=slip_bps,
        )
        chosen_h = horizon_param if horizon_param in ("short", "medium", "long") else best_h
        chosen_res = per_h[chosen_h]

        # Format for TradingView lightweight-charts
        candles = []
        indicators = []
        for dt, row in feats_legacy.iterrows():
            t_str = dt.strftime("%Y-%m-%d")
            candles.append(
                {
                    "time": t_str,
                    "open": round(float(row["Open"]), 2),
                    "high": round(float(row["High"]), 2),
                    "low": round(float(row["Low"]), 2),
                    "close": round(float(row["Close"]), 2),
                    "volume": int(row["Volume"]),
                }
            )
            indicators.append(
                {
                    "time": t_str,
                    "hurst": _clean_float(row["Hurst"]),
                    "risk_adj_mom": _clean_float(row["Risk_Adj_Mom"]),
                    "atr": _clean_float(row["ATR"]),
                    "vcp_ratio": _clean_float(row["VCP_Ratio"]),
                    "trust_net": _clean_float(row.get("Trust_Net", 0.0)),
                    "foreign_net": _clean_float(row.get("Foreign_Net", 0.0)),
                }
            )

        horizon_comparison = [
            {
                "horizon": h,
                "label": HORIZON_SPECS[h].label,
                "wilson_lb_pct": per_h[h].wilson_lb_pct,
                "oos_win_rate_pct": per_h[h].oos_metrics.get("win_rate_pct", 0.0),
                **per_h[h].metrics,
            }
            for h in ("short", "medium", "long")
        ]

        return JSONResponse(
            {
                "symbol": symbol,
                "horizon": chosen_h,
                "horizon_label": HORIZON_SPECS[chosen_h].label,
                "best_horizon": best_h,
                "horizon_comparison": horizon_comparison,
                "live_quote": live_quote,
                "metrics": chosen_res.metrics,
                "oos_metrics": chosen_res.oos_metrics,
                "wilson_lb_pct": chosen_res.wilson_lb_pct,
                "open_positions": [chosen_res.open_position] if chosen_res.open_position else [],
                "recommendations": [chosen_res.next_action] if chosen_res.next_action else [],
                "candles": candles,
                "indicators": indicators,
                "markers": chosen_res.markers,
                "stop_line": chosen_res.stop_line,
                "trades": chosen_res.trades.to_dict(orient="records") if not chosen_res.trades.empty else [],
            }
        )
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


async def post_portfolio_backtest(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except json.JSONDecodeError:
        return JSONResponse({"error": "Invalid JSON body"}, status_code=400)

    mkt = _resolve_market(body.get("market"))
    is_us = mkt == "us"
    default_uni = DEFAULT_US_UNIVERSE[:15] if is_us else DEFAULT_TW_UNIVERSE[:15]
    raw_syms = body.get("symbols", default_uni)
    symbols = [normalize_us_symbol(s) if is_us else normalize_symbol(s) for s in raw_syms if str(s).strip()]
    years = int(body.get("years", 3))
    do_wf = bool(body.get("walk_forward", True))
    cfg_raw = dict(body.get("config", {}))
    if is_us:
        cfg_raw.setdefault("fee_discount", 0.0)
        cfg_raw.setdefault("tax_rate", 0.0)
        cfg_raw.setdefault("slippage_bps", 5.0)
    cfg = PortfolioBacktestConfig(**{k: v for k, v in cfg_raw.items() if hasattr(PortfolioBacktestConfig, k)})

    ohlcv_map = {}
    failed = []
    for sym in symbols:
        try:
            df = fetch_us_stock_history(sym, years=years) if is_us else fetch_stock_history(sym, years=years, include_chips=True)
            if not df.empty:
                ohlcv_map[sym] = df
            else:
                failed.append(sym)
        except Exception:
            failed.append(sym)

    if not ohlcv_map:
        return JSONResponse({"error": "No valid historical data loaded for any symbol", "failed": failed}, status_code=404)

    res = run_portfolio_backtest(ohlcv_map, config=cfg)
    wf = run_walk_forward(ohlcv_map, config=cfg) if do_wf else []

    equity_series = [
        {"time": dt.strftime("%Y-%m-%d"), "equity": row["equity"], "exposure": round(row["exposure"] * 100.0, 1)}
        for dt, row in res.equity_curve.iterrows()
    ]
    return JSONResponse(
        {
            "universe_loaded": list(ohlcv_map.keys()),
            "universe_failed": failed,
            "metrics": res.metrics,
            "open_positions": res.open_positions,
            "recommendations": res.recommendations,
            "equity_curve": equity_series,
            "trades": res.trades.to_dict(orient="records") if not res.trades.empty else [],
            "walk_forward": wf,
        }
    )


async def get_today_radar(request: Request) -> JSONResponse:
    mkt = _resolve_market(request.query_params.get("market"))
    is_us = mkt == "us"
    raw = request.query_params.get("symbols", "")
    symbols = (
        [normalize_us_symbol(s) if is_us else normalize_symbol(s) for s in raw.split(",") if s.strip()]
        if raw
        else (DEFAULT_US_UNIVERSE if is_us else DEFAULT_TW_UNIVERSE)
    )
    years = int(request.query_params.get("years", "1"))

    ohlcv_map = {}
    for sym in symbols:
        try:
            df = fetch_us_stock_history(sym, years=years) if is_us else fetch_stock_history(sym, years=years, include_chips=True)
            if not df.empty:
                ohlcv_map[sym] = df
        except Exception:
            continue

    if not ohlcv_map:
        return JSONResponse({"error": "Failed to fetch market history for radar scan"}, status_code=502)

    cfg = PortfolioBacktestConfig(fee_discount=0.0, tax_rate=0.0, slippage_bps=5.0) if is_us else PortfolioBacktestConfig()
    res = run_portfolio_backtest(ohlcv_map, config=cfg)

    rec_syms = [r["symbol"] for r in res.recommendations]
    live_map = {}
    if rec_syms:
        try:
            quotes = fetch_us_realtime_quotes(rec_syms) if is_us else fetch_realtime_quotes(rec_syms)
            for q in quotes:
                live_map[q.symbol] = q.to_dict()
        except Exception:
            pass

    enriched = []
    for rec in res.recommendations:
        enriched.append({**rec, "live_quote": live_map.get(rec["symbol"])})

    return JSONResponse(
        {
            "market": mkt,
            "scanned_count": len(ohlcv_map),
            "backtest_metrics": res.metrics,
            "recommendations": enriched,
            "open_positions": res.open_positions,
        }
    )


async def post_strategy_screen(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except json.JSONDecodeError:
        body = {}

    mkt = _resolve_market(body.get("market"))
    is_us = mkt == "us"
    top_n = max(10, min(int(body.get("top_n", 180 if is_us else 200)), 180 if is_us else 220))
    years = max(1, min(int(body.get("years", 3)), 6))
    min_win_rate = float(body.get("min_win_rate_pct", 50.0))
    hot_sector_filter = bool(body.get("hot_sector_filter", True))
    horizon_filter = body.get("horizon")
    if horizon_filter not in ("short", "medium", "long"):
        horizon_filter = None

    if is_us:
        universe = fetch_us_universe(top_n=top_n)
        name_map = {item["symbol"]: item.get("name", item["symbol"]) for item in universe}
        market_hints = {item["symbol"]: "US" for item in universe}
        sector_map = fetch_us_sector_map()
        ohlcv_map = fetch_us_universe_histories(universe, years=years)
    else:
        universe = fetch_liquid_tw_universe(top_n=top_n)
        name_map = {item["symbol"]: item.get("name", item["symbol"]) for item in universe}
        market_hints = {item["symbol"]: item.get("market", "TWSE") for item in universe}
        sector_map = fetch_tw_sector_map()
        ohlcv_map = fetch_universe_histories(universe, years=years, include_chips=True)

    if not ohlcv_map:
        return JSONResponse({"error": "Failed to load universe historical data"}, status_code=502)

    screened = screen_high_winrate_stocks(
        ohlcv_map,
        name_map=name_map,
        min_win_rate_pct=min_win_rate,
        min_trades=4,
        horizon_filter=horizon_filter,
        sector_map=sector_map,
        hot_sector_filter=hot_sector_filter,
        atr_pct_min=0.015 if is_us else 0.022,
        fee_discount=0.0 if is_us else 0.28,
        tax_rate=0.0 if is_us else 0.003,
        slippage_bps=5.0,
    )
    screened["market"] = mkt

    top_syms = [r["symbol"] for r in screened["qualified_stocks"][:30]]
    live_map = {}
    if top_syms:
        try:
            quotes = fetch_us_realtime_quotes(top_syms) if is_us else fetch_realtime_quotes(top_syms, market_hints=market_hints)
            for q in quotes:
                live_map[q.symbol] = q.to_dict()
        except Exception:
            pass

    for row in screened["qualified_stocks"]:
        lq = live_map.get(row["symbol"])
        row["live_price"] = lq.get("price") if lq else None
        row["live_change_pct"] = lq.get("change_pct") if lq else None

    return JSONResponse(screened)


async def get_wiki_summary(request: Request) -> JSONResponse:
    index_path = WIKI_DIR / "index.md"
    log_path = WIKI_DIR / "log.md"
    return JSONResponse(
        {
            "lint": lint_wiki(),
            "index_md": index_path.read_text(encoding="utf-8") if index_path.exists() else "",
            "log_md": log_path.read_text(encoding="utf-8") if log_path.exists() else "",
        }
    )


async def get_audit_report(request: Request) -> JSONResponse:
    registry = json.loads(TRIAL_REGISTRY_PATH.read_text(encoding="utf-8")) if TRIAL_REGISTRY_PATH.exists() else {"total_trials": 0, "trials": []}
    sealed = json.loads(SEALED_LOCK_PATH.read_text(encoding="utf-8")) if SEALED_LOCK_PATH.exists() else None
    us_sealed = json.loads(US_SEALED_LOCK_PATH.read_text(encoding="utf-8")) if US_SEALED_LOCK_PATH.exists() else None
    is_trials = sorted(RAW_DIR.glob("trial_*_is_*.json"))
    latest_is = json.loads(is_trials[-1].read_text(encoding="utf-8")) if is_trials else None
    return JSONResponse(
        {
            "conservative_costs": CONSERVATIVE_COSTS,
            "rule_justifications": RULE_JUSTIFICATIONS,
            "trial_registry": registry,
            "latest_in_sample": latest_is,
            "sealed_oos": sealed,
            "us_sealed_oos": us_sealed,
        }
    )


async def get_paper_state_endpoint(request: Request) -> JSONResponse:
    mkt = _resolve_market(request.query_params.get("market"))
    refresh = request.query_params.get("refresh", "false").lower() == "true"
    try:
        state = refresh_live_mtm(market=mkt) if refresh else load_paper_state(market=mkt)
        return JSONResponse(state)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


async def post_paper_start(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except json.JSONDecodeError:
        body = {}
    mkt = _resolve_market(body.get("market") or request.query_params.get("market"))
    default_cap = 100_000 if mkt == "us" else 1_000_000
    default_topn = 180 if mkt == "us" else 200
    try:
        state = init_paper_account(
            initial_capital=float(body.get("initial_capital", default_cap)),
            target_days=int(body.get("target_days", 10)),
            odd_lot=bool(body.get("odd_lot", True)),
            top_n=int(body.get("top_n", default_topn)),
            hot_sector_filter=bool(body.get("hot_sector_filter", True)),
            strategy_mode=str(body.get("strategy_mode", "wave_compound")),
            auto_run_day1=bool(body.get("auto_run_day1", True)),
            market=mkt,
        )
        return JSONResponse(state)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


async def post_paper_step(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        body = {}
    mkt = _resolve_market(body.get("market") or request.query_params.get("market"))
    try:
        state = run_daily_cycle(market=mkt)
        return JSONResponse(state)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


async def post_paper_adjust_stop(request: Request) -> JSONResponse:
    try:
        body = await request.json()
        mkt = _resolve_market(body.get("market") or request.query_params.get("market"))
        state = adjust_position_stop(
            symbol=str(body["symbol"]),
            new_stop=float(body["new_stop"]),
            reason=str(body.get("reason", "手動調整停損點")),
            market=mkt,
        )
        return JSONResponse(state)
    except KeyError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


async def post_paper_close(request: Request) -> JSONResponse:
    try:
        body = await request.json()
        mkt = _resolve_market(body.get("market") or request.query_params.get("market"))
        state = manual_close_position(str(body["symbol"]), market=mkt)
        return JSONResponse(state)
    except KeyError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


async def post_paper_schedule(request: Request) -> JSONResponse:
    try:
        body = await request.json()
        mkt = _resolve_market(body.get("market") or request.query_params.get("market"))
        enabled = bool(body.get("enabled", True))
        state = set_auto_schedule(enabled=enabled, market=mkt)
        return JSONResponse(state)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


async def get_replay_2026(request: Request) -> JSONResponse:
    try:
        mkt = _resolve_market(request.query_params.get("market"))
        default_cap = "10000" if mkt == "us" else "100000"
        cap = float(request.query_params.get("initial_capital", default_cap))
        odd_lot = request.query_params.get("odd_lot", "true").lower() != "false"
        start_dt = request.query_params.get("start_date", "2026-01-01")
        mode = request.query_params.get("mode", "wave_compound")
        data = run_causal_2026_replay(initial_capital=cap, odd_lot=odd_lot, start_date=start_dt, mode=mode, market=mkt)
        return JSONResponse(data)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


routes = [
    Route("/health", health, methods=["GET"]),
    Route("/api/quotes", get_quotes, methods=["GET"]),
    Route("/api/market/snapshot", get_market_snapshot_endpoint, methods=["GET"]),
    Route("/api/stock/{symbol}/analysis", get_stock_analysis, methods=["GET"]),
    Route("/api/backtest/portfolio", post_portfolio_backtest, methods=["POST"]),
    Route("/api/strategy/screen", post_strategy_screen, methods=["POST"]),
    Route("/api/radar/today", get_today_radar, methods=["GET"]),
    Route("/api/wiki/summary", get_wiki_summary, methods=["GET"]),
    Route("/api/audit/report", get_audit_report, methods=["GET"]),
    Route("/api/paper/state", get_paper_state_endpoint, methods=["GET"]),
    Route("/api/paper/start", post_paper_start, methods=["POST"]),
    Route("/api/paper/step", post_paper_step, methods=["POST"]),
    Route("/api/paper/adjust-stop", post_paper_adjust_stop, methods=["POST"]),
    Route("/api/paper/close", post_paper_close, methods=["POST"]),
    Route("/api/paper/schedule", post_paper_schedule, methods=["POST"]),
    Route("/api/replay/2026", get_replay_2026, methods=["GET"]),
]


async def _paper_scheduler_loop() -> None:
    """Background loop running every 60s to trigger post-close scans & intraday MTM hands-free."""
    await asyncio.sleep(3)
    while True:
        try:
            await asyncio.to_thread(run_scheduled_paper_tick)
        except Exception:
            pass
        await asyncio.sleep(60)


@asynccontextmanager
async def _lifespan(_app: Starlette):
    task = asyncio.create_task(_paper_scheduler_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = Starlette(
    routes=routes,
    lifespan=_lifespan,
    middleware=[
        Middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_methods=["*"],
            allow_headers=["*"],
        )
    ],
)
