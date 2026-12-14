"""Open-source Taiwan stock data adapters (same-day quotes, full-market snapshots, historical & chip flows)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
import time
from typing import Iterable, Optional

import numpy as np
import pandas as pd
import requests

TWSE_MIS_URL = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"
TWSE_OPENAPI_DAY_ALL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TPEX_OPENAPI_DAY_ALL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"
TWSE_T86_URL = "https://www.twse.com.tw/rwd/zh/fund/T86"
TPEX_3INSTI_OPENAPI = "https://www.tpex.org.tw/openapi/v1/tpex_3insti_daily_trading"
FINMIND_V4_URL = "https://api.finmindtrade.com/api/v4/data"

_DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Referer": "https://mis.twse.com.tw/stock/fibest.jsp",
}
_QUOTE_CACHE: dict[str, tuple[float, RealtimeQuote]] = {}
_QUOTE_CACHE_TTL = 15.0


def normalize_symbol(symbol: str) -> str:
    """Strip .TW / .TWO suffixes and return bare Taiwan stock code (e.g. '2330')."""
    clean = symbol.strip().upper()
    return re.sub(r"\.(TWO|TW)$", "", clean)


def infer_market_prefix(symbol: str) -> str:
    """Return 'tse' or 'otc' prefix for TWSE MIS API based on suffix, defaulting to 'tse'."""
    upper = symbol.strip().upper()
    if upper.endswith(".TWO"):
        return "otc"
    return "tse"


def _to_float(val: object) -> float:
    """Parse numeric strings with commas or '-' placeholders safely into float/NaN."""
    if val is None:
        return np.nan
    if isinstance(val, (int, float)):
        return float(val)
    text = str(val).strip().replace(",", "")
    if text in ("", "-", "--", "---", "N/A", "null", "None"):
        return np.nan
    try:
        return float(text)
    except ValueError:
        return np.nan


def roc_date_to_iso(roc_date: str) -> str:
    """Convert ROC date string like '1150730' or '115/07/30' to 'YYYY-MM-DD'."""
    digits = re.sub(r"\D", "", str(roc_date))
    if len(digits) == 7:
        year = int(digits[:3]) + 1911
        return f"{year:04d}-{digits[3:5]}-{digits[5:7]}"
    if len(digits) == 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    return str(roc_date)


@dataclass
class RealtimeQuote:
    symbol: str
    name: str
    market: str
    price: float
    prev_close: float
    open: float
    high: float
    low: float
    volume_shares: int
    change: float
    change_pct: float
    best_bids: list[float]
    best_asks: list[float]
    timestamp: str
    is_delayed_or_closed: bool

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "name": self.name,
            "market": self.market,
            "price": None if np.isnan(self.price) else round(self.price, 2),
            "prev_close": None if np.isnan(self.prev_close) else round(self.prev_close, 2),
            "open": None if np.isnan(self.open) else round(self.open, 2),
            "high": None if np.isnan(self.high) else round(self.high, 2),
            "low": None if np.isnan(self.low) else round(self.low, 2),
            "volume_shares": self.volume_shares,
            "change": None if np.isnan(self.change) else round(self.change, 2),
            "change_pct": None if np.isnan(self.change_pct) else round(self.change_pct, 2),
            "best_bids": self.best_bids,
            "best_asks": self.best_asks,
            "timestamp": self.timestamp,
            "is_delayed_or_closed": self.is_delayed_or_closed,
        }


def parse_twse_mis_payload(payload: dict) -> list[RealtimeQuote]:
    """Parse raw JSON response from mis.twse.com.tw/stock/api/getStockInfo.jsp."""
    quotes: list[RealtimeQuote] = []
    for item in payload.get("msgArray", []):
        code = str(item.get("c", "")).strip()
        if not code:
            continue
        prev_close = _to_float(item.get("y"))
        last_trade = _to_float(item.get("z"))
        bids = [_to_float(x) for x in str(item.get("b", "")).split("_") if x.strip()]
        asks = [_to_float(x) for x in str(item.get("a", "")).split("_") if x.strip()]
        bids = [round(x, 2) for x in bids if not np.isnan(x)]
        asks = [round(x, 2) for x in asks if not np.isnan(x)]

        # During pre-market or thin matching, MIS sets z='-'; fall back to mid/bid/prev_close.
        is_closed = bool(np.isnan(last_trade))
        if not is_closed:
            price = float(last_trade)
        elif bids and asks:
            price = float((bids[0] + asks[0]) / 2.0)
        elif bids:
            price = float(bids[0])
        else:
            price = float(prev_close)

        change = float(price - prev_close) if not (np.isnan(price) or np.isnan(prev_close)) else np.nan
        change_pct = float(change / prev_close * 100.0) if (not np.isnan(change) and prev_close > 0) else np.nan
        vol_lots = _to_float(item.get("v"))
        vol_shares = int(vol_lots * 1000) if not np.isnan(vol_lots) else 0
        ex = str(item.get("ex", "tse")).lower()
        quotes.append(
            RealtimeQuote(
                symbol=code,
                name=str(item.get("n", code)).strip(),
                market="TWSE" if ex == "tse" else "TPEx",
                price=price,
                prev_close=float(prev_close),
                open=float(_to_float(item.get("o"))),
                high=float(_to_float(item.get("h"))),
                low=float(_to_float(item.get("l"))),
                volume_shares=vol_shares,
                change=change,
                change_pct=change_pct,
                best_bids=[float(x) for x in bids],
                best_asks=[float(x) for x in asks],
                timestamp=f"{item.get('d', '')} {item.get('t', '')}".strip(),
                is_delayed_or_closed=is_closed,
            )
        )
    return quotes


def fetch_realtime_quotes(
    symbols: Iterable[str],
    market_hints: Optional[dict[str, str]] = None,
    timeout: float = 6.0,
    batch_size: int = 40,
) -> list[RealtimeQuote]:
    """Fetch same-day intraday quotes from TWSE MIS with cache and OpenAPI snapshot fallback."""
    market_hints = market_hints or {}
    now_ts = time.time()
    wanted = [normalize_symbol(s) for s in symbols if normalize_symbol(s)]
    results: dict[str, RealtimeQuote] = {}
    uncached: list[str] = []

    for raw in symbols:
        bare = normalize_symbol(raw)
        if not bare:
            continue
        cached = _QUOTE_CACHE.get(bare)
        if cached and (now_ts - cached[0]) < _QUOTE_CACHE_TTL:
            results[bare] = cached[1]
        else:
            uncached.append(raw)

    channels: list[str] = []
    for raw in uncached:
        bare = normalize_symbol(raw)
        upper = raw.strip().upper()
        if upper.endswith(".TW"):
            channels.append(f"tse_{bare}.tw")
        elif upper.endswith(".TWO"):
            channels.append(f"otc_{bare}.tw")
        elif bare in market_hints:
            prefix = "otc" if market_hints[bare].upper() in ("OTC", "TPEX", "TWO") else "tse"
            channels.append(f"{prefix}_{bare}.tw")
        else:
            channels.append(f"tse_{bare}.tw")
            channels.append(f"otc_{bare}.tw")

    dedup_channels = list(dict.fromkeys(channels))
    if dedup_channels:
        session = requests.Session()
        try:
            for i in range(0, len(dedup_channels), batch_size):
                chunk = dedup_channels[i : i + batch_size]
                params = {"ex_ch": "|".join(chunk), "json": "1", "delay": "0"}
                resp = session.get(TWSE_MIS_URL, params=params, headers=_DEFAULT_HEADERS, timeout=timeout)
                resp.raise_for_status()
                for q in parse_twse_mis_payload(resp.json()):
                    prev = results.get(q.symbol)
                    if prev is None or (np.isnan(prev.price) and not np.isnan(q.price)) or q.volume_shares > prev.volume_shares:
                        results[q.symbol] = q
                        _QUOTE_CACHE[q.symbol] = (now_ts, q)
                if i + batch_size < len(dedup_channels):
                    time.sleep(0.25)
        except Exception:
            # Fallback to TWSE/TPEx official end-of-day OpenAPI snapshot if MIS throttles/times out
            try:
                snap = fetch_market_snapshot(timeout=timeout)
                if not snap.empty:
                    sub = snap[snap["symbol"].isin(wanted)]
                    for _, r in sub.iterrows():
                        sym = str(r["symbol"])
                        if sym in results:
                            continue
                        close_p = float(r["close"])
                        chg = float(r["change"]) if pd.notna(r["change"]) else 0.0
                        prev_c = close_p - chg
                        pct = (chg / prev_c * 100.0) if prev_c > 0 else 0.0
                        q = RealtimeQuote(
                            symbol=sym,
                            name=str(r["name"]),
                            market=str(r["market"]),
                            price=close_p,
                            prev_close=prev_c,
                            open=float(r["open"]) if pd.notna(r["open"]) else close_p,
                            high=float(r["high"]) if pd.notna(r["high"]) else close_p,
                            low=float(r["low"]) if pd.notna(r["low"]) else close_p,
                            volume_shares=int(r["volume"]) if pd.notna(r["volume"]) else 0,
                            change=chg,
                            change_pct=pct,
                            best_bids=[],
                            best_asks=[],
                            timestamp=f"{r['date']} (OpenAPI)",
                            is_delayed_or_closed=True,
                        )
                        results[sym] = q
                        _QUOTE_CACHE[sym] = (now_ts, q)
            except Exception:
                pass

    return [results[s] for s in dict.fromkeys(wanted) if s in results]


def parse_twse_day_all(rows: list[dict]) -> pd.DataFrame:
    """Normalize TWSE OpenAPI STOCK_DAY_ALL JSON rows into standard OHLCV schema."""
    records = []
    for r in rows:
        code = str(r.get("Code", "")).strip()
        if not re.fullmatch(r"\d{4,6}", code):
            continue
        close_p = _to_float(r.get("ClosingPrice"))
        if np.isnan(close_p) or close_p <= 0:
            continue
        records.append(
            {
                "symbol": code,
                "name": str(r.get("Name", "")).strip(),
                "market": "TWSE",
                "date": roc_date_to_iso(str(r.get("Date", ""))),
                "open": _to_float(r.get("OpeningPrice")),
                "high": _to_float(r.get("HighestPrice")),
                "low": _to_float(r.get("LowestPrice")),
                "close": close_p,
                "volume": _to_float(r.get("TradeVolume")),
                "turnover": _to_float(r.get("TradeValue")),
                "change": _to_float(r.get("Change")),
            }
        )
    return pd.DataFrame(records)


def parse_tpex_day_all(rows: list[dict]) -> pd.DataFrame:
    """Normalize TPEx OpenAPI tpex_mainboard_daily_close_quotes rows into standard OHLCV schema."""
    records = []
    for r in rows:
        code = str(r.get("SecuritiesCompanyCode", "")).strip()
        if not re.fullmatch(r"\d{4,6}", code):
            continue
        close_p = _to_float(r.get("Close"))
        if np.isnan(close_p) or close_p <= 0:
            continue
        records.append(
            {
                "symbol": code,
                "name": str(r.get("CompanyName", "")).strip(),
                "market": "TPEx",
                "date": roc_date_to_iso(str(r.get("Date", ""))),
                "open": _to_float(r.get("Open")),
                "high": _to_float(r.get("High")),
                "low": _to_float(r.get("Low")),
                "close": close_p,
                "volume": _to_float(r.get("TradingShares")),
                "turnover": _to_float(r.get("TransactionAmount")),
                "change": _to_float(r.get("Change")),
            }
        )
    return pd.DataFrame(records)


def fetch_market_snapshot(timeout: float = 12.0) -> pd.DataFrame:
    """Fetch latest full-market TWSE + TPEx daily snapshot via official zero-token OpenAPIs."""
    frames = []
    twse_resp = requests.get(TWSE_OPENAPI_DAY_ALL, headers=_DEFAULT_HEADERS, timeout=timeout)
    twse_resp.raise_for_status()
    frames.append(parse_twse_day_all(twse_resp.json()))

    tpex_resp = requests.get(TPEX_OPENAPI_DAY_ALL, headers=_DEFAULT_HEADERS, timeout=timeout)
    tpex_resp.raise_for_status()
    frames.append(parse_tpex_day_all(tpex_resp.json()))

    combined = pd.concat([f for f in frames if not f.empty], ignore_index=True)
    return combined


def parse_twse_t86(payload: dict) -> dict[str, dict[str, float]]:
    """Parse TWSE T86 three-institutional-investor daily buy/sell table into net shares by symbol."""
    if str(payload.get("stat", "")).upper() != "OK":
        return {}
    rows = payload.get("data", [])
    fields = payload.get("fields", [])
    # Locate column indices defensively against minor TWSE label changes
    idx_code = 0
    idx_foreign = 4
    idx_foreign_dealer = 7
    idx_trust = 10
    idx_dealer = 11
    for i, label in enumerate(fields):
        txt = str(label)
        if "證券代號" in txt:
            idx_code = i
        elif "外陸資買賣超" in txt:
            idx_foreign = i
        elif "外資自營商買賣超" in txt:
            idx_foreign_dealer = i
        elif "投信買賣超" in txt:
            idx_trust = i
        elif txt.strip() == "自營商買賣超股數":
            idx_dealer = i

    out: dict[str, dict[str, float]] = {}
    for row in rows:
        if len(row) <= max(idx_code, idx_foreign, idx_trust, idx_dealer):
            continue
        sym = str(row[idx_code]).strip()
        if not re.fullmatch(r"\d{4,6}", sym):
            continue
        f_main = _to_float(row[idx_foreign])
        f_dlr = _to_float(row[idx_foreign_dealer]) if len(row) > idx_foreign_dealer else 0.0
        t_net = _to_float(row[idx_trust])
        d_net = _to_float(row[idx_dealer])
        out[sym] = {
            "Foreign_Net": float((0.0 if np.isnan(f_main) else f_main) + (0.0 if np.isnan(f_dlr) else f_dlr)),
            "Trust_Net": float(0.0 if np.isnan(t_net) else t_net),
            "Dealer_Net": float(0.0 if np.isnan(d_net) else d_net),
        }
    return out


def parse_tpex_3insti(rows: list[dict]) -> dict[str, dict[str, float]]:
    """Parse TPEx OpenAPI tpex_3insti_daily_trading rows into net shares by symbol."""
    out: dict[str, dict[str, float]] = {}
    for r in rows:
        sym = str(r.get("SecuritiesCompanyCode", "")).strip()
        if not re.fullmatch(r"\d{4,6}", sym):
            continue
        f_net = _to_float(
            r.get("ForeignInvestorsInclude MainlandAreaInvestors-Difference")
            or r.get("Foreign Investors include Mainland Area Investors (Foreign Dealers excluded)-Difference")
        )
        t_net = _to_float(r.get("SecuritiesInvestmentTrustCompanies-Difference"))
        d_net = _to_float(r.get("Dealers-Difference"))
        date_iso = roc_date_to_iso(str(r.get("Date", "")))
        out[sym] = {
            "date": date_iso,
            "Foreign_Net": float(0.0 if np.isnan(f_net) else f_net),
            "Trust_Net": float(0.0 if np.isnan(t_net) else t_net),
            "Dealer_Net": float(0.0 if np.isnan(d_net) else d_net),
        }
    return out


def fetch_daily_institutional_snapshot(
    date_iso: Optional[str] = None,
    cache_ttl_seconds: int = 14400,
) -> dict[str, dict[str, float]]:
    """Fetch latest full-market TWSE T86 + TPEx 3-institutional net shares in 2 requests."""
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tag = (date_iso or datetime.today().strftime("%Y%m%d")).replace("-", "")
    cache_path = _CACHE_DIR / f"insti_snap_{tag}.json"
    if cache_path.exists() and (time.time() - cache_path.stat().st_mtime) < cache_ttl_seconds:
        try:
            loaded = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and loaded:
                return loaded
        except Exception:
            pass

    merged: dict[str, dict[str, float]] = {}
    # Try requested date, or step back up to 5 calendar days (handles weekends/holidays/pre-16:00)
    base_dt = datetime.strptime(tag, "%Y%m%d")
    for offset in range(0, 6):
        dt_str = (base_dt - timedelta(days=offset)).strftime("%Y%m%d")
        try:
            r1 = requests.get(
                TWSE_T86_URL,
                params={"response": "json", "date": dt_str, "selectType": "ALLBUT0999"},
                headers=_DEFAULT_HEADERS,
                timeout=10.0,
            )
            r1.raise_for_status()
            parsed = parse_twse_t86(r1.json())
            if parsed:
                iso_d = f"{dt_str[:4]}-{dt_str[4:6]}-{dt_str[6:8]}"
                for sym, vals in parsed.items():
                    merged[sym] = {"date": iso_d, **vals}
                break
        except Exception:
            continue

    try:
        r2 = requests.get(TPEX_3INSTI_OPENAPI, headers=_DEFAULT_HEADERS, timeout=10.0)
        r2.raise_for_status()
        rows = r2.json()
        if isinstance(rows, list):
            for sym, vals in parse_tpex_3insti(rows).items():
                merged.setdefault(sym, vals)
    except Exception:
        pass

    if merged:
        try:
            cache_path.write_text(json.dumps(merged, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    return merged


def fetch_batch_chip_histories(
    symbols: list[str],
    years: int = 7,
    cache_ttl_seconds: int = 86400 * 3,
    max_fetch_new: int = 250,
    budget_seconds: float = 10.0,
) -> dict[str, pd.DataFrame]:
    """Load/cache FinMind institutional net flows (Foreign_Net, Trust_Net, Dealer_Net) per symbol."""
    chip_dir = _CACHE_DIR / "chips"
    chip_dir.mkdir(parents=True, exist_ok=True)
    start_str = (datetime.today() - timedelta(days=years * 365 + 150)).strftime("%Y-%m-%d")
    now_ts = time.time()
    latest_tw_day = _latest_completed_tw_trade_date()

    results: dict[str, pd.DataFrame] = {}
    stale_fallback: dict[str, pd.DataFrame] = {}
    to_fetch: list[str] = []
    for raw_s in symbols:
        sym = normalize_symbol(raw_s)
        loaded = False
        for cy in [years] + [y for y in (7, 5, 3, 2) if y > years]:
            cfile = chip_dir / f"{sym}_{cy}y.parquet"
            if not cfile.exists():
                continue
            try:
                cdf = pd.read_parquet(cfile)
                if cdf.empty:
                    continue
                is_fresh = (now_ts - cfile.stat().st_mtime) < cache_ttl_seconds
                up_to_date = pd.Timestamp(cdf.index[-1]).normalize() >= (latest_tw_day - pd.Timedelta(days=3))
                if is_fresh or up_to_date:
                    results[sym] = cdf
                    loaded = True
                    break
                if sym not in stale_fallback:
                    stale_fallback[sym] = cdf
            except Exception:
                continue
        if not loaded:
            to_fetch.append(sym)

    if to_fetch and max_fetch_new > 0:
        client = FinMindClient(timeout=5.0)
        fetched_count = 0
        deadline = time.time() + max(1.0, float(budget_seconds))
        for sym in to_fetch[:max_fetch_new]:
            if time.time() >= deadline:
                break
            try:
                cdf = client.fetch_institutional_net_buy(sym, start_date=start_str)
                if not cdf.empty:
                    results[sym] = cdf
                    try:
                        cdf.to_parquet(chip_dir / f"{sym}_{years}y.parquet")
                    except Exception:
                        pass
                fetched_count += 1
            except Exception:
                # Gracefully degrade if FinMind rate-limits or offline
                if fetched_count == 0:
                    break
                continue
    for sym, cdf_stale in stale_fallback.items():
        if sym not in results:
            results[sym] = cdf_stale
    return results


class FinMindClient:
    """Lightweight REST client for FinMind v4 (adjusted OHLCV, institutional flows, monthly revenue)."""

    def __init__(self, token: Optional[str] = None, timeout: float = 15.0):
        self.token = token or os.getenv("FINMIND_TOKEN", "")
        self.timeout = timeout
        self.session = requests.Session()

    def query(
        self,
        dataset: str,
        data_id: str,
        start_date: str,
        end_date: Optional[str] = None,
    ) -> pd.DataFrame:
        params = {
            "dataset": dataset,
            "data_id": normalize_symbol(data_id),
            "start_date": start_date,
        }
        if end_date:
            params["end_date"] = end_date
        if self.token:
            params["token"] = self.token

        resp = self.session.get(FINMIND_V4_URL, params=params, headers=_DEFAULT_HEADERS, timeout=self.timeout)
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("status") != 200:
            raise RuntimeError(f"FinMind error for {dataset}/{data_id}: {payload.get('msg')}")
        return pd.DataFrame(payload.get("data", []))

    def fetch_adjusted_ohlcv(self, symbol: str, start_date: str, end_date: Optional[str] = None) -> pd.DataFrame:
        """Fetch ex-dividend/split adjusted OHLCV from FinMind, falling back to unadjusted price."""
        try:
            df = self.query("TaiwanStockPriceAdj", symbol, start_date, end_date)
        except Exception:
            df = pd.DataFrame()
        if df.empty:
            df = self.query("TaiwanStockPrice", symbol, start_date, end_date)
        if df.empty:
            return df

        renamed = df.rename(
            columns={
                "date": "Date",
                "open": "Open",
                "max": "High",
                "min": "Low",
                "close": "Close",
                "Trading_Volume": "Volume",
                "Trading_money": "Turnover",
            }
        )
        renamed["Date"] = pd.to_datetime(renamed["Date"])
        for col in ["Open", "High", "Low", "Close", "Volume"]:
            renamed[col] = pd.to_numeric(renamed[col], errors="coerce")
        renamed = renamed.dropna(subset=["Open", "High", "Low", "Close"]).set_index("Date").sort_index()
        return renamed[["Open", "High", "Low", "Close", "Volume"]]

    def fetch_institutional_net_buy(self, symbol: str, start_date: str, end_date: Optional[str] = None) -> pd.DataFrame:
        """Aggregate Foreign Investor & Investment Trust daily net buy shares."""
        df = self.query("TaiwanStockInstitutionalInvestorsBuySell", symbol, start_date, end_date)
        if df.empty:
            return pd.DataFrame(columns=["Foreign_Net", "Trust_Net", "Dealer_Net"])

        df["net"] = pd.to_numeric(df["buy"], errors="coerce").fillna(0) - pd.to_numeric(df["sell"], errors="coerce").fillna(0)
        df["date"] = pd.to_datetime(df["date"])
        pivot = df.pivot_table(index="date", columns="name", values="net", aggfunc="sum").fillna(0.0)
        out = pd.DataFrame(index=pivot.index)
        out["Foreign_Net"] = pivot.get("Foreign_Investor", 0.0) + pivot.get("Foreign_Dealer_Self", 0.0)
        out["Trust_Net"] = pivot.get("Investment_Trust", 0.0)
        out["Dealer_Net"] = pivot.get("Dealer_self", 0.0) + pivot.get("Dealer_Hedging", 0.0)
        return out.sort_index()


def fetch_stock_history(
    symbol: str,
    years: int = 3,
    include_chips: bool = True,
    finmind_token: Optional[str] = None,
    cache_ttl_seconds: int = 14400,
) -> pd.DataFrame:
    """Load adjusted Taiwan stock OHLCV + institutional net buy via FinMind, with yfinance fallback and parquet cache."""
    end_dt = datetime.today()
    start_str = (end_dt - timedelta(days=years * 365 + 120)).strftime("%Y-%m-%d")
    end_str = end_dt.strftime("%Y-%m-%d")
    bare = normalize_symbol(symbol)

    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    for candidate_name in (
        f"{bare}_{years}y_{'chips' if include_chips else 'px'}.parquet",
        f"{bare}_{years}y.parquet",
    ):
        cache_file = _CACHE_DIR / candidate_name
        if cache_file.exists() and (time.time() - cache_file.stat().st_mtime) < cache_ttl_seconds:
            try:
                cached_df = pd.read_parquet(cache_file)
                if not cached_df.empty:
                    return cached_df
            except Exception:
                pass
    cache_file = _CACHE_DIR / f"{bare}_{years}y_{'chips' if include_chips else 'px'}.parquet"

    client = FinMindClient(token=finmind_token, timeout=8.0)
    ohlcv = pd.DataFrame()
    try:
        ohlcv = client.fetch_adjusted_ohlcv(bare, start_str, end_str)
    except Exception:
        ohlcv = pd.DataFrame()

    if ohlcv.empty:
        import yfinance as yf

        candidates = [symbol] if symbol.upper().endswith((".TW", ".TWO")) else [f"{bare}.TW", f"{bare}.TWO"]
        for yf_ticker in candidates:
            df_yf = yf.download(yf_ticker, start=start_str, end=end_str, progress=False, auto_adjust=True)
            if isinstance(df_yf.columns, pd.MultiIndex):
                df_yf.columns = df_yf.columns.get_level_values(0)
            if not df_yf.empty:
                ohlcv = df_yf[["Open", "High", "Low", "Close", "Volume"]].dropna()
                break

    if ohlcv.empty:
        return ohlcv

    if include_chips:
        try:
            chips = client.fetch_institutional_net_buy(bare, start_str, end_str)
            if not chips.empty:
                ohlcv = ohlcv.join(chips, how="left").fillna(0.0)
        except Exception:
            pass

    for col in ("Foreign_Net", "Trust_Net", "Dealer_Net"):
        if col not in ohlcv.columns:
            ohlcv[col] = 0.0

    try:
        ohlcv.to_parquet(cache_file)
    except Exception:
        pass

    return ohlcv


_CACHE_DIR = Path(__file__).resolve().parents[1] / ".quant_cache"
_FALLBACK_LIQUID_UNIVERSE = [
    ("2330", "TWSE"), ("2454", "TWSE"), ("2317", "TWSE"), ("2382", "TWSE"), ("3231", "TWSE"),
    ("2308", "TWSE"), ("3711", "TWSE"), ("2303", "TWSE"), ("2881", "TWSE"), ("2882", "TWSE"),
    ("2891", "TWSE"), ("2886", "TWSE"), ("2884", "TWSE"), ("2603", "TWSE"), ("2609", "TWSE"),
    ("2615", "TWSE"), ("3017", "TWSE"), ("3661", "TWSE"), ("6669", "TWSE"), ("3034", "TWSE"),
    ("2379", "TWSE"), ("3008", "TWSE"), ("2345", "TWSE"), ("2059", "TWSE"), ("3443", "TWSE"),
    ("2357", "TWSE"), ("2327", "TWSE"), ("2395", "TWSE"), ("2408", "TWSE"), ("2344", "TWSE"),
    ("2376", "TWSE"), ("2377", "TWSE"), ("3037", "TWSE"), ("3189", "TWSE"), ("3044", "TWSE"),
    ("2383", "TWSE"), ("2368", "TWSE"), ("2313", "TWSE"), ("4938", "TWSE"), ("2356", "TWSE"),
    ("3293", "TPEx"), ("8069", "TPEx"), ("5274", "TPEx"), ("3529", "TPEx"), ("6488", "TPEx"),
    ("8299", "TPEx"), ("5347", "TPEx"), ("3105", "TPEx"), ("6121", "TPEx"), ("5483", "TPEx"),
    ("1519", "TWSE"), ("1513", "TWSE"), ("1504", "TWSE"), ("2002", "TWSE"), ("1101", "TWSE"),
    ("1216", "TWSE"), ("2912", "TWSE"), ("2412", "TWSE"), ("3045", "TWSE"), ("4904", "TWSE"),
]


def fetch_liquid_tw_universe(top_n: int = 60, min_turnover_ntd: float = 100_000_000.0) -> list[dict[str, str]]:
    """Select top-N liquid 4-digit Taiwan common stocks by daily turnover from TWSE/TPEx OpenAPI (with /tmp cache)."""
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    uni_cache = _CACHE_DIR / "universe_220.json"
    now_ts = time.time()
    if uni_cache.exists() and (now_ts - uni_cache.stat().st_mtime) < 43200:
        try:
            cached = json.loads(uni_cache.read_text(encoding="utf-8"))
            if isinstance(cached, list) and len(cached) >= min(top_n, 40):
                return cached[:top_n]
        except Exception:
            pass

    try:
        snap = fetch_market_snapshot(timeout=8.0)
        if not snap.empty:
            # 4-digit ordinary stock codes starting 1-9 (excludes 00xx ETFs and warrants)
            mask = snap["symbol"].str.match(r"^[1-9]\d{3}$", na=False) & (snap["turnover"] >= min_turnover_ntd)
            filtered = snap.loc[mask].sort_values("turnover", ascending=False).head(max(top_n, 220))
            if not filtered.empty:
                rows = [
                    {"symbol": str(r["symbol"]), "name": str(r["name"]), "market": str(r["market"])}
                    for _, r in filtered.iterrows()
                ]
                if len(rows) >= 60:
                    try:
                        uni_cache.write_text(json.dumps(rows[:220], ensure_ascii=False), encoding="utf-8")
                    except Exception:
                        pass
                return rows[:top_n]
    except Exception:
        pass

    if uni_cache.exists():
        try:
            cached = json.loads(uni_cache.read_text(encoding="utf-8"))
            if isinstance(cached, list) and cached:
                return cached[:top_n]
        except Exception:
            pass

    return [
        {"symbol": sym, "name": sym, "market": mkt}
        for sym, mkt in _FALLBACK_LIQUID_UNIVERSE[:top_n]
    ]


def _latest_completed_tw_trade_date() -> pd.Timestamp:
    """Return latest completed Taiwan trading date (Asia/Taipei, post-13:35 close)."""
    try:
        from zoneinfo import ZoneInfo

        now_tw = datetime.now(ZoneInfo("Asia/Taipei"))
    except Exception:
        now_tw = datetime.now()
    d = now_tw.date()
    if now_tw.weekday() == 5:  # Sat -> Fri
        d = d - timedelta(days=1)
    elif now_tw.weekday() == 6:  # Sun -> Fri
        d = d - timedelta(days=2)
    elif (now_tw.hour, now_tw.minute) < (13, 35):
        d = d - timedelta(days=3 if now_tw.weekday() == 0 else 1)
    return pd.Timestamp(d)


def fetch_universe_histories(
    universe: list[dict[str, str]],
    years: int = 3,
    cache_ttl_seconds: int = 14400,
    include_chips: bool = False,
) -> dict[str, pd.DataFrame]:
    """Batch-load adjusted OHLCV for a large universe with smart /tmp parquet caching + stale fallback."""
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    end_dt = datetime.today()
    start_ts = pd.Timestamp(end_dt - timedelta(days=years * 365 + 150))
    start_str = start_ts.strftime("%Y-%m-%d")
    end_str = end_dt.strftime("%Y-%m-%d")
    now_ts = time.time()
    latest_tw_day = _latest_completed_tw_trade_date()

    results: dict[str, pd.DataFrame] = {}
    stale_fallback: dict[str, pd.DataFrame] = {}
    to_fetch: list[tuple[str, str]] = []

    for item in universe:
        sym = normalize_symbol(item["symbol"])
        mkt = item.get("market", "TWSE")
        loaded = False
        # Prefer exact horizon cache, else slice longer cached parquet (e.g. 7y -> 3y/2y)
        candidate_years = [years] + [y for y in (7, 5, 3, 2) if y > years]
        for cy in candidate_years:
            cf = _CACHE_DIR / f"{sym}_{cy}y.parquet"
            if not cf.exists():
                continue
            try:
                df = pd.read_parquet(cf)
                if df.empty:
                    continue
                df_slice = df.loc[df.index >= start_ts].copy() if cy > years else df
                if len(df_slice) < 60:
                    continue
                is_fresh = (now_ts - cf.stat().st_mtime) < cache_ttl_seconds
                up_to_date = pd.Timestamp(df_slice.index[-1]).normalize() >= latest_tw_day
                if is_fresh or up_to_date:
                    results[sym] = df_slice
                    loaded = True
                    break
                if sym not in stale_fallback:
                    stale_fallback[sym] = df_slice
            except Exception:
                continue
        if loaded:
            continue
        suffix = ".TWO" if mkt.upper() in ("TPEX", "OTC", "TWO") else ".TW"
        to_fetch.append((sym, f"{sym}{suffix}"))

    if to_fetch:
        import yfinance as yf

        yf_map = {yf_sym: sym for sym, yf_sym in to_fetch}
        tickers = list(yf_map.keys())
        # Chunk batch downloads to stay resilient against Yahoo timeouts
        for idx in range(0, len(tickers), 30):
            chunk = tickers[idx : idx + 30]
            try:
                raw = yf.download(
                    chunk,
                    start=start_str,
                    end=end_str,
                    group_by="ticker",
                    auto_adjust=True,
                    threads=True,
                    progress=False,
                )
            except Exception:
                continue

            if raw.empty:
                continue

            for yf_sym in chunk:
                bare = yf_map[yf_sym]
                try:
                    if isinstance(raw.columns, pd.MultiIndex):
                        if yf_sym not in raw.columns.get_level_values(0):
                            continue
                        sub = raw[yf_sym][["Open", "High", "Low", "Close", "Volume"]].dropna()
                    else:
                        sub = raw[["Open", "High", "Low", "Close", "Volume"]].dropna()
                    if len(sub) >= 60:
                        sub = sub.copy()
                        sub["Foreign_Net"] = 0.0
                        sub["Trust_Net"] = 0.0
                        sub["Dealer_Net"] = 0.0
                        results[bare] = sub
                        try:
                            sub.to_parquet(_CACHE_DIR / f"{bare}_{years}y.parquet")
                        except Exception:
                            pass
                except Exception:
                    continue

    # Fall back to stale cached parquet if Yahoo download failed/rate-limited/offline
    for sym, df_stale in stale_fallback.items():
        if sym not in results:
            results[sym] = df_stale

    if include_chips and results:
        chip_map = fetch_batch_chip_histories(
            list(results.keys()),
            years=years,
            cache_ttl_seconds=86400 * 5,
            max_fetch_new=15,
            budget_seconds=6.0,
        )
        snap = fetch_daily_institutional_snapshot()
        for sym, df in list(results.items()):
            out_df = df.copy()
            cdf = chip_map.get(sym)
            if cdf is not None and not cdf.empty:
                aligned = cdf.reindex(out_df.index).fillna(0.0)
                for col in ("Foreign_Net", "Trust_Net", "Dealer_Net"):
                    if col in aligned.columns:
                        out_df[col] = aligned[col].astype(float)
            latest_insti = snap.get(sym)
            if latest_insti and not out_df.empty:
                snap_dt = pd.to_datetime(latest_insti.get("date"), errors="coerce")
                if pd.notna(snap_dt) and snap_dt in out_df.index:
                    for col in ("Foreign_Net", "Trust_Net", "Dealer_Net"):
                        if col in latest_insti:
                            out_df.loc[snap_dt, col] = float(latest_insti[col])
            results[sym] = out_df

    return results


TWSE_SECTOR_LABELS: dict[str, str] = {
    "01": "水泥工業",
    "02": "食品工業",
    "03": "塑膠工業",
    "04": "紡織纖維",
    "05": "電機機械",
    "06": "電器電纜",
    "08": "玻璃陶瓷",
    "09": "造紙工業",
    "10": "鋼鐵工業",
    "11": "橡膠工業",
    "12": "汽車工業",
    "14": "建材營造",
    "15": "航運業",
    "16": "觀光餐旅",
    "17": "金融保險",
    "18": "貿易百貨",
    "20": "其他",
    "21": "化學工業",
    "22": "生技醫療",
    "23": "油電燃氣",
    "24": "半導體業",
    "25": "電腦及週邊",
    "26": "光電業",
    "27": "通信網路",
    "28": "電子零組件",
    "29": "電子通路",
    "30": "資訊服務",
    "31": "其他電子",
    "32": "文化創意",
    "35": "綠能環保",
    "36": "數位雲端",
    "37": "運動休閒",
    "38": "居家生活",
}


def fetch_tw_sector_map(cache_ttl_seconds: int = 86400) -> dict[str, dict[str, str]]:
    """Return TWSE/TPEx industry classification {symbol: {code, name}} with 24h /tmp cache."""
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = _CACHE_DIR / "sector_map.json"
    now_ts = time.time()

    def _normalize_loaded(raw_obj: dict) -> dict[str, dict[str, str]]:
        out: dict[str, dict[str, str]] = {}
        for k, v in raw_obj.items():
            sym = normalize_symbol(str(k))
            if isinstance(v, dict):
                code = str(v.get("code", "")).strip()
                name = str(v.get("name") or TWSE_SECTOR_LABELS.get(code, code)).strip()
            else:
                code = str(v).strip()
                name = TWSE_SECTOR_LABELS.get(code, code)
            if sym and code:
                out[sym] = {"code": code, "name": name}
        return out

    if cache_path.exists() and (now_ts - cache_path.stat().st_mtime) < cache_ttl_seconds:
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and cached:
                return _normalize_loaded(cached)
        except Exception:
            pass

    raw_codes: dict[str, str] = {}
    urls = (
        ("https://openapi.twse.com.tw/v1/opendata/t187ap03_L", "公司代號", "產業別"),
        ("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O", "SecuritiesCompanyCode", "SecuritiesIndustryCode"),
    )
    for url, code_k, ind_k in urls:
        try:
            resp = requests.get(url, headers=_DEFAULT_HEADERS, timeout=10.0)
            resp.raise_for_status()
            rows = resp.json()
            if isinstance(rows, list):
                for row in rows:
                    sym = normalize_symbol(str(row.get(code_k) or row.get("公司代號") or ""))
                    ind = str(row.get(ind_k) or row.get("產業別") or "").strip()
                    if sym and ind:
                        raw_codes[sym] = ind
        except Exception:
            continue

    if raw_codes:
        try:
            cache_path.write_text(json.dumps(raw_codes, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
        return _normalize_loaded(raw_codes)

    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and cached:
                return _normalize_loaded(cached)
        except Exception:
            pass
    return {}
