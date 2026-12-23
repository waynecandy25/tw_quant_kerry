"""Starlette REST API exposing live Taiwan stock quotes, portfolio backtesting, and OpenStock-ready payloads."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import difflib
import json
import re
import time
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
from quant_engine.daytrade import run_tw_daytrade_analysis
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
    compute_stock_entry_diagnostic,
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
    ensure_recommended_candidates,
    init_paper_account,
    load_paper_state,
    manual_buy_position,
    manual_close_position,
    recommend_capital_allocation,
    refresh_live_mtm,
    run_daily_cycle,
    run_scheduled_paper_tick,
    set_ai_auto_review,
    set_auto_schedule,
    trigger_manual_ai_review,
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


_TW_CODE_RE = re.compile(r"^\d{4,6}[A-Z]?(\.(TW|TWO))?$", re.IGNORECASE)
_US_TICKER_RE = re.compile(r"^[A-Z][A-Z0-9.-]{0,6}$")

_EXTRA_US_ETFS: list[dict[str, str]] = [
    {"symbol": "TQQQ", "name": "ProShares UltraPro QQQ 3x", "sector": "槓桿指數 ETF", "market": "US"},
    {"symbol": "QLD", "name": "ProShares Ultra QQQ 2x", "sector": "槓桿指數 ETF", "market": "US"},
    {"symbol": "QQQ", "name": "Invesco QQQ 納斯達克100", "sector": "指數 ETF", "market": "US"},
    {"symbol": "SPY", "name": "SPDR S&P 500 ETF", "sector": "指數 ETF", "market": "US"},
    {"symbol": "VOO", "name": "Vanguard S&P 500 ETF", "sector": "指數 ETF", "market": "US"},
    {"symbol": "SOXL", "name": "Direxion 半導體 3x ETF", "sector": "槓桿指數 ETF", "market": "US"},
    {"symbol": "SMH", "name": "VanEck 半導體 ETF", "sector": "半導體 ETF", "market": "US"},
    {"symbol": "IWM", "name": "iShares Russell 2000 ETF", "sector": "指數 ETF", "market": "US"},
]

_EXTRA_TW_ETFS: list[dict[str, str]] = [
    {"symbol": "0050", "name": "元大台灣50", "sector": "指數 ETF", "market": "TWSE"},
    {"symbol": "00631L", "name": "元大台灣50正2", "sector": "槓桿指數 ETF", "market": "TWSE"},
    {"symbol": "006208", "name": "富邦台50", "sector": "指數 ETF", "market": "TWSE"},
    {"symbol": "0056", "name": "元大高股息", "sector": "高股息 ETF", "market": "TWSE"},
    {"symbol": "00878", "name": "國泰永續高股息", "sector": "高股息 ETF", "market": "TWSE"},
    {"symbol": "00919", "name": "群益台灣精選高息", "sector": "高股息 ETF", "market": "TWSE"},
]


def _resolve_market(raw_market: str | None, symbol: str | None = None) -> str:
    if raw_market and str(raw_market).lower() in ("tw", "us"):
        return str(raw_market).lower()
    if symbol:
        clean = symbol.strip().upper()
        if _TW_CODE_RE.match(clean):
            return "tw"
        return "us"
    return "tw"


def _build_search_catalog(mkt: str) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    seen: set[str] = set()
    if mkt == "us":
        sec_map = fetch_us_sector_map()
        for item in fetch_us_universe(top_n=250):
            sym = item["symbol"]
            if sym in seen:
                continue
            seen.add(sym)
            sec = sec_map.get(sym, {})
            name = item.get("name") or sec.get("company") or sym
            items.append({"symbol": sym, "name": name, "sector": sec.get("name", ""), "market": "US"})
        for sym, sec in sec_map.items():
            if sym in seen:
                continue
            seen.add(sym)
            items.append({"symbol": sym, "name": sec.get("company", sym), "sector": sec.get("name", ""), "market": "US"})
        for etf in _EXTRA_US_ETFS:
            if etf["symbol"] not in seen:
                seen.add(etf["symbol"])
                items.append(dict(etf))
    else:
        sec_map = fetch_tw_sector_map()
        for item in fetch_liquid_tw_universe(top_n=300):
            sym = item["symbol"]
            if sym in seen:
                continue
            seen.add(sym)
            sec = sec_map.get(sym, {})
            items.append(
                {
                    "symbol": sym,
                    "name": item.get("name") or sym,
                    "sector": sec.get("name", ""),
                    "market": item.get("market", "TWSE"),
                }
            )
        for sym, sec in sec_map.items():
            if sym in seen:
                continue
            seen.add(sym)
            items.append({"symbol": sym, "name": sec.get("company", sym), "sector": sec.get("name", ""), "market": "TW"})
        for etf in _EXTRA_TW_ETFS:
            if etf["symbol"] not in seen:
                seen.add(etf["symbol"])
                items.append(dict(etf))
    return items


def _search_catalog_items(
    raw_query: str,
    preferred_mkt: str,
    limit: int = 12,
    *,
    allow_fuzzy: bool = True,
    allow_cross_market: bool = True,
) -> list[dict[str, Any]]:
    """Search symbols/names with exact/substring priority + fuzzy typo & cross-market fallback."""
    q_full = raw_query.strip().lower()
    if not q_full:
        return _build_search_catalog(preferred_mkt)[:limit]

    # Handle pasted/selected "SYMBOL NAME" labels (e.g. "TSLA Tesla 特斯拉")
    first_tok = q_full.split()[0]

    def _score_market(mkt: str, cross_penalty: int) -> list[tuple[int, float, int, dict[str, Any]]]:
        out: list[tuple[int, float, int, dict[str, Any]]] = []
        for it in _build_search_catalog(mkt):
            sym_l = it["symbol"].lower()
            name_l = it["name"].lower()
            sec_l = it["sector"].lower()
            rank: int | None = None
            sim = 1.0
            fuzzy = False

            if sym_l == q_full or sym_l == first_tok:
                rank = 0
            elif name_l == q_full:
                rank = 1
            elif sym_l.startswith(q_full):
                rank = 2
            elif name_l.startswith(q_full):
                rank = 3
            elif q_full in sym_l:
                rank = 4
            elif q_full in name_l:
                rank = 5
            elif q_full in sec_l:
                rank = 6
            elif allow_fuzzy and len(q_full) >= 2:
                sym_ratio = difflib.SequenceMatcher(None, q_full, sym_l).ratio()
                # Check individual words in company name too (e.g. "tesla" vs "tesla 特斯拉")
                name_tokens = [tok for tok in re.split(r"[\s/\-()]+", name_l) if len(tok) >= 2]
                name_ratio = max(
                    (difflib.SequenceMatcher(None, q_full, tok).ratio() for tok in name_tokens),
                    default=0.0,
                )
                best_ratio = max(sym_ratio, name_ratio)
                # Allow 1-character typo on 3-5 char tickers (e.g. TALA -> TSLA has ratio 0.75)
                if best_ratio >= 0.72:
                    rank = 7
                    sim = best_ratio
                    fuzzy = True

            if rank is not None:
                entry: dict[str, Any] = dict(it)
                entry["scope"] = mkt
                if fuzzy:
                    entry["fuzzy"] = True
                out.append((rank + cross_penalty, -sim, len(it["symbol"]), entry))
        return out

    scored = _score_market(preferred_mkt, cross_penalty=0)
    has_direct = any(r[0] < 7 for r in scored)
    if allow_cross_market and (not has_direct or len(scored) < limit):
        other_mkt = "tw" if preferred_mkt == "us" else "us"
        # Direct matches in the other market beat fuzzy matches in the preferred market
        other_scored = _score_market(other_mkt, cross_penalty=1 if not has_direct else 8)
        scored.extend(other_scored)

    scored.sort(key=lambda x: (x[0], x[1], x[2], x[3]["symbol"]))
    dedup: list[dict[str, Any]] = []
    seen_key: set[tuple[str, str]] = set()
    for _, _, _, item in scored:
        key = (item["scope"], item["symbol"])
        if key in seen_key:
            continue
        seen_key.add(key)
        dedup.append(item)
        if len(dedup) >= limit:
            break
    return dedup


def _resolve_symbol_and_market(raw_sym: str, raw_market: str | None) -> tuple[str, str]:
    """Resolve user-entered ticker or Chinese/English company name to canonical (symbol, market)."""
    preferred_mkt = _resolve_market(raw_market, symbol=raw_sym)
    cleaned = raw_sym.strip()
    if not cleaned:
        return "", preferred_mkt

    # If user pasted/submitted "TSLA Tesla 特斯拉" or "2330 台積電", check first token
    parts = cleaned.split()
    head = parts[0].upper() if parts else cleaned.upper()
    if len(parts) > 1 and (_TW_CODE_RE.match(head) or _US_TICKER_RE.match(head)):
        cleaned = head

    upper = cleaned.upper()
    # Unambiguous Taiwan numeric/ETF code (e.g. 2330, 0050, 00631L, 2330.TW)
    if _TW_CODE_RE.match(upper):
        return normalize_symbol(upper), "tw"

    # Unambiguous ASCII ticker (e.g. TSLA, NVDA, TQQQ, BRK-B)
    if _US_TICKER_RE.match(upper) and not upper.endswith((".TW", ".TWO")):
        # Check if exact English company name matches a known ticker (e.g. "TESLA" -> "TSLA", "APPLE" -> "AAPL")
        direct = _search_catalog_items(cleaned, preferred_mkt, limit=3, allow_fuzzy=False, allow_cross_market=True)
        exact_sym = next((it for it in direct if it["symbol"].upper() == upper), None)
        if exact_sym is not None:
            return exact_sym["symbol"], str(exact_sym["scope"])
        exact_name = next(
            (
                it
                for it in direct
                if any(tok.upper() == upper for tok in re.split(r"[\s/\-()]+", it["name"]))
            ),
            None,
        )
        if exact_name is not None:
            return exact_name["symbol"], str(exact_name["scope"])
        return normalize_us_symbol(upper), "us"

    # Non-ASCII or multi-word company name (e.g. "台積電", "輝達", "特斯拉", "Eli Lilly")
    direct = _search_catalog_items(cleaned, preferred_mkt, limit=3, allow_fuzzy=False, allow_cross_market=True)
    if direct:
        top = direct[0]
        top_mkt = str(top["scope"])
        top_sym = normalize_us_symbol(top["symbol"]) if top_mkt == "us" else normalize_symbol(top["symbol"])
        return top_sym, top_mkt

    return (normalize_us_symbol(upper) if preferred_mkt == "us" else normalize_symbol(upper)), preferred_mkt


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
    symbol, mkt = _resolve_symbol_and_market(raw_sym, request.query_params.get("market"))
    is_us = mkt == "us"
    years = int(request.query_params.get("years", "3"))
    horizon_param = request.query_params.get("horizon", "auto").lower()
    include_live = request.query_params.get("live", "true").lower() == "true"

    try:
        hist = fetch_us_stock_history(symbol, years=years) if is_us else fetch_stock_history(symbol, years=years, include_chips=True)
        if hist.empty:
            suggestions = _search_catalog_items(raw_sym, mkt, limit=5, allow_fuzzy=True, allow_cross_market=True)
            hint = ""
            if suggestions:
                hint = "；您是不是要找：" + "、".join(f"{s['symbol']} {s['name']}" for s in suggestions[:3])
            return JSONResponse(
                {
                    "error": f"找不到「{symbol or raw_sym}」的歷史報價（可能拼字有誤、代號不存在或已下市）{hint}",
                    "symbol": symbol or raw_sym,
                    "suggestions": suggestions,
                },
                status_code=404,
            )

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
        h_feats = compute_horizon_features(hist, atr_pct_min=0.018 if is_us else 0.022)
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

        last_hf = h_feats.iloc[-1]
        quant_summary = {
            "adx_14": round(float(last_hf.get("ADX_14", 20.0)), 1),
            "di_spread": round(float(last_hf.get("DI_Spread", 0.0)), 1),
            "cmf_20": round(float(last_hf.get("CMF_20", 0.0)), 3),
            "obv_slope_20": round(float(last_hf.get("OBV_Slope_20", 0.0)), 3),
            "mfi_14": round(float(last_hf.get("MFI_14", 50.0)), 1),
            "dist_52w_high_pct": round(float(last_hf.get("Dist_52W_High", -0.2)) * 100.0, 1),
            "bb_kc_ratio": round(float(last_hf.get("BB_KC_Ratio", 1.2)), 2),
            "sharpe_mom_60": round(float(last_hf.get("Sharpe_Mom_60", 0.0)), 2),
            "ret60_pct": round(float(last_hf.get("Ret60", 0.0)) * 100.0, 1),
        }

        # Reuse latest cached market breadth from screen cache or paper state (zero extra latency)
        mkt_breadth_pct: Optional[float] = None
        for ck, (_, cpayload) in _SCREEN_CACHE.items():
            if ck[0] == mkt and isinstance(cpayload, dict) and cpayload.get("market_breadth_pct") is not None:
                mkt_breadth_pct = float(cpayload["market_breadth_pct"])
                break
        if mkt_breadth_pct is None:
            try:
                pst = load_paper_state(mkt)
                if pst.get("latest_breadth_pct") is not None:
                    mkt_breadth_pct = float(pst["latest_breadth_pct"])
            except Exception:
                pass

        live_px = float(live_quote["price"]) if (isinstance(live_quote, dict) and live_quote.get("price") is not None) else None
        entry_diagnostic = compute_stock_entry_diagnostic(
            h_feats,
            chosen_res=chosen_res,
            is_us=is_us,
            ref_price=live_px,
            market_breadth_pct=mkt_breadth_pct,
        )

        # Resolve human-readable stock name from live quote or cached universe (zero extra network calls)
        stock_name = ""
        if isinstance(live_quote, dict) and live_quote.get("name") and str(live_quote["name"]).strip() != symbol:
            stock_name = str(live_quote["name"]).strip()
        if not stock_name:
            try:
                for u in _build_search_catalog(mkt):
                    if u.get("symbol") == symbol and u.get("name"):
                        stock_name = str(u["name"]).strip()
                        break
            except Exception:
                pass
        if not stock_name:
            stock_name = symbol

        return JSONResponse(
            {
                "symbol": symbol,
                "name": stock_name,
                "market": mkt,
                "horizon": chosen_h,
                "horizon_label": HORIZON_SPECS[chosen_h].label,
                "best_horizon": best_h,
                "horizon_comparison": horizon_comparison,
                "quant_summary": quant_summary,
                "entry_diagnostic": entry_diagnostic,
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


_SCREEN_CACHE: dict[tuple, tuple[float, dict]] = {}
_SCREEN_CACHE_TTL_SECONDS = 600.0


def _run_strategy_screen_sync(
    *,
    mkt: str,
    is_us: bool,
    top_n: int,
    years: int,
    min_win_rate: float,
    hot_sector_filter: bool,
    horizon_filter: str | None,
    sort_by: str,
) -> tuple[dict | None, str | None, int]:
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
        ohlcv_map = fetch_universe_histories(universe, years=years, cache_ttl_seconds=86400, include_chips=True)

    if not ohlcv_map:
        return None, "無法取得歷史股價資料（Yahoo / 交易所暫時無回應，請稍後重試）", 502

    screened = screen_high_winrate_stocks(
        ohlcv_map,
        name_map=name_map,
        min_win_rate_pct=min_win_rate,
        min_trades=4,
        horizon_filter=horizon_filter,
        sector_map=sector_map,
        hot_sector_filter=hot_sector_filter,
        atr_pct_min=0.018 if is_us else 0.022,
        fee_discount=0.0 if is_us else 0.28,
        tax_rate=0.0 if is_us else 0.003,
        slippage_bps=5.0,
        sort_by=sort_by,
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

    return screened, None, 200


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
    sort_by = body.get("sort_by")
    if sort_by not in ("return_priority", "win_rate"):
        sort_by = "win_rate" if is_us else "return_priority"
    force_refresh = bool(body.get("force_refresh", False))

    cache_key = (mkt, top_n, years, round(min_win_rate, 2), hot_sector_filter, horizon_filter, sort_by)
    now_ts = time.time()
    if not force_refresh and cache_key in _SCREEN_CACHE:
        cached_ts, cached_payload = _SCREEN_CACHE[cache_key]
        if (now_ts - cached_ts) < _SCREEN_CACHE_TTL_SECONDS:
            return JSONResponse(cached_payload)

    try:
        screened, err_msg, status_code = await asyncio.to_thread(
            _run_strategy_screen_sync,
            mkt=mkt,
            is_us=is_us,
            top_n=top_n,
            years=years,
            min_win_rate=min_win_rate,
            hot_sector_filter=hot_sector_filter,
            horizon_filter=horizon_filter,
            sort_by=sort_by,
        )
        if err_msg or screened is None:
            return JSONResponse({"error": err_msg or "Screen failed"}, status_code=status_code)
        _SCREEN_CACHE[cache_key] = (time.time(), screened)
        return JSONResponse(screened)
    except Exception as exc:
        return JSONResponse({"error": f"掃描執行例外：{exc}"}, status_code=500)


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
        if state.get("initialized") and not (state.get("tomorrow_plan") or {}).get("recommended_candidates"):
            state = await asyncio.to_thread(ensure_recommended_candidates, mkt, False)
        return JSONResponse(state)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


async def get_paper_recommend_allocation(request: Request) -> JSONResponse:
    mkt = _resolve_market(request.query_params.get("market"))
    default_cap = 10_000.0 if mkt == "us" else 100_000.0
    try:
        cap = float(request.query_params.get("capital", str(default_cap)))
    except ValueError:
        cap = default_cap
    return JSONResponse(recommend_capital_allocation(mkt, cap))


async def post_paper_start(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except json.JSONDecodeError:
        body = {}
    mkt = _resolve_market(body.get("market") or request.query_params.get("market"))
    default_cap = 10_000 if mkt == "us" else 100_000
    default_topn = 180 if mkt == "us" else 200
    default_mode = "wave_compound" if mkt == "us" else "tri_engine"
    try:
        state = init_paper_account(
            initial_capital=float(body.get("initial_capital", default_cap)),
            target_days=int(body.get("target_days", 10)),
            odd_lot=body.get("odd_lot"),
            fractional=body.get("fractional"),
            sizing_mode=body.get("sizing_mode"),
            top_n=int(body.get("top_n", default_topn)),
            hot_sector_filter=bool(body.get("hot_sector_filter", True)),
            strategy_mode=str(body.get("strategy_mode", default_mode)),
            auto_run_day1=bool(body.get("auto_run_day1", True)),
            market=mkt,
            start_date=body.get("start_date"),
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


async def post_paper_buy(request: Request) -> JSONResponse:
    try:
        body = await request.json()
        mkt = _resolve_market(body.get("market") or request.query_params.get("market"))
        weight_raw = body.get("weight_pct")
        state = await asyncio.to_thread(
            manual_buy_position,
            str(body["symbol"]),
            market=mkt,
            weight_pct=float(weight_raw) if weight_raw is not None else None,
            sleeve=str(body["sleeve"]) if body.get("sleeve") else None,
        )
        return JSONResponse(state)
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


async def post_paper_ai_review(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except json.JSONDecodeError:
        body = {}
    mkt = _resolve_market(body.get("market") or request.query_params.get("market"))
    try:
        if "enabled" in body:
            state = set_ai_auto_review(enabled=bool(body["enabled"]), market=mkt)
        else:
            state = trigger_manual_ai_review(market=mkt, force=True)
        return JSONResponse(state)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


async def get_replay_2026(request: Request) -> JSONResponse:
    try:
        mkt = _resolve_market(request.query_params.get("market"))
        default_cap = "10000" if mkt == "us" else "100000"
        cap = float(request.query_params.get("initial_capital", default_cap))
        odd_lot = request.query_params.get("odd_lot", "true").lower() != "false"
        start_month_raw = request.query_params.get("start_month")
        if start_month_raw is not None:
            sm = max(1, min(12, int(start_month_raw)))
            start_dt = f"2026-{sm:02d}-01"
        else:
            start_dt = str(request.query_params.get("start_date", "2026-01-01")).strip()
            pd.Timestamp(start_dt)
        mode = request.query_params.get("mode", "wave_compound" if mkt == "us" else "tri_engine")
        data = run_causal_2026_replay(initial_capital=cap, odd_lot=odd_lot, start_date=start_dt, mode=mode, market=mkt)
        return JSONResponse(data)
    except ValueError as exc:
        return JSONResponse({"error": f"Invalid parameter: {exc}"}, status_code=400)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


async def get_daytrade_analyze(request: Request) -> JSONResponse:
    try:
        cap = float(request.query_params.get("initial_capital", "1000000"))
        gap_thr = float(request.query_params.get("gap_threshold_pct", "-4.0"))
        z_raw = request.query_params.get("z_gap_threshold")
        z_thr = float(z_raw) if (z_raw is not None and z_raw.strip() != "") else None
        stop_pct = float(request.query_params.get("stop_pct", "0.0"))
        slip_bps = float(request.query_params.get("slippage_bps", "10.0"))
        excl_summer = request.query_params.get("exclude_summer_div", "false").lower() == "true"
        rsi2_raw = request.query_params.get("rsi2_cap")
        rsi2_cap = float(rsi2_raw) if (rsi2_raw is not None and rsi2_raw.strip() != "") else None
        data = run_tw_daytrade_analysis(
            initial_capital=cap,
            gap_threshold_pct=gap_thr,
            z_gap_threshold=z_thr,
            stop_pct=stop_pct,
            slippage_bps=slip_bps,
            exclude_summer_div=excl_summer,
            rsi2_cap=rsi2_cap,
        )
        return JSONResponse(data)
    except ValueError as exc:
        return JSONResponse({"error": f"Invalid parameter: {exc}"}, status_code=400)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


async def get_stocks_search(request: Request) -> JSONResponse:
    """Fast ticker / Chinese & English company name autocomplete with typo & cross-market fallback."""
    mkt = _resolve_market(request.query_params.get("market"))
    q = (request.query_params.get("q") or "").strip()
    limit = max(1, min(int(request.query_params.get("limit", "12")), 30))
    items = _search_catalog_items(q, mkt, limit=limit, allow_fuzzy=True, allow_cross_market=True)
    return JSONResponse({"market": mkt, "items": items})


routes = [
    Route("/health", health, methods=["GET"]),
    Route("/api/quotes", get_quotes, methods=["GET"]),
    Route("/api/stocks/search", get_stocks_search, methods=["GET"]),
    Route("/api/market/snapshot", get_market_snapshot_endpoint, methods=["GET"]),
    Route("/api/stock/{symbol}/analysis", get_stock_analysis, methods=["GET"]),
    Route("/api/backtest/portfolio", post_portfolio_backtest, methods=["POST"]),
    Route("/api/strategy/screen", post_strategy_screen, methods=["POST"]),
    Route("/api/radar/today", get_today_radar, methods=["GET"]),
    Route("/api/wiki/summary", get_wiki_summary, methods=["GET"]),
    Route("/api/audit/report", get_audit_report, methods=["GET"]),
    Route("/api/paper/state", get_paper_state_endpoint, methods=["GET"]),
    Route("/api/paper/recommend-allocation", get_paper_recommend_allocation, methods=["GET"]),
    Route("/api/paper/start", post_paper_start, methods=["POST"]),
    Route("/api/paper/step", post_paper_step, methods=["POST"]),
    Route("/api/paper/adjust-stop", post_paper_adjust_stop, methods=["POST"]),
    Route("/api/paper/buy", post_paper_buy, methods=["POST"]),
    Route("/api/paper/close", post_paper_close, methods=["POST"]),
    Route("/api/paper/schedule", post_paper_schedule, methods=["POST"]),
    Route("/api/paper/ai-review", post_paper_ai_review, methods=["POST"]),
    Route("/api/replay/2026", get_replay_2026, methods=["GET"]),
    Route("/api/daytrade/analyze", get_daytrade_analyze, methods=["GET"]),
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
