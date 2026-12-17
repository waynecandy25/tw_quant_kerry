"""Open-source US equity universe, GICS sector map, batch OHLCV cache, live quotes, and earnings-blackout adapter."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import io
import json
from pathlib import Path
import time
from typing import Iterable, Optional

import numpy as np
import pandas as pd
import requests
import yfinance as yf

from quant_engine.data_sources import _CACHE_DIR, RealtimeQuote

_US_CACHE_DIR = _CACHE_DIR / "us"
_US_SECTOR_CACHE = _CACHE_DIR / "us_sector_map.json"
_US_UNIVERSE_CACHE = _CACHE_DIR / "us_universe.json"
_US_EARNINGS_CACHE = _CACHE_DIR / "us_earnings.json"
_SP500_CSV_URL = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"

_US_QUOTE_CACHE: dict[str, tuple[float, RealtimeQuote]] = {}
_US_QUOTE_TTL = 15.0

# Curated high-liquidity US equities (S&P 100 + Nasdaq 100 + high-beta AI/Semi/Cloud/Bio/Power leaders)
_CURATED_US_UNIVERSE: list[tuple[str, str, str, str]] = [
    # Semiconductors & Equipment
    ("NVDA", "NVIDIA 輝達", "US_SEMI", "半導體與設備"),
    ("AVGO", "Broadcom 博通", "US_SEMI", "半導體與設備"),
    ("AMD", "AMD 超微", "US_SEMI", "半導體與設備"),
    ("TSM", "TSMC ADR 台積電", "US_SEMI", "半導體與設備"),
    ("ASML", "ASML 艾司摩爾", "US_SEMI", "半導體與設備"),
    ("MU", "Micron 美光", "US_SEMI", "半導體與設備"),
    ("QCOM", "Qualcomm 高通", "US_SEMI", "半導體與設備"),
    ("AMAT", "Applied Materials 應材", "US_SEMI", "半導體與設備"),
    ("LRCX", "Lam Research 科林研發", "US_SEMI", "半導體與設備"),
    ("KLAC", "KLA 科磊", "US_SEMI", "半導體與設備"),
    ("MRVL", "Marvell 邁威爾", "US_SEMI", "半導體與設備"),
    ("ARM", "Arm Holdings 安謀", "US_SEMI", "半導體與設備"),
    ("TXN", "Texas Instruments 德儀", "US_SEMI", "半導體與設備"),
    ("ADI", "Analog Devices 亞德諾", "US_SEMI", "半導體與設備"),
    ("INTC", "Intel 英特爾", "US_SEMI", "半導體與設備"),
    ("NXPI", "NXP 恩智浦", "US_SEMI", "半導體與設備"),
    ("ON", "ON Semiconductor 安森美", "US_SEMI", "半導體與設備"),
    ("MCHP", "Microchip 微芯科技", "US_SEMI", "半導體與設備"),
    # Mega-Cap Tech / Software / Cloud / Cyber
    ("AAPL", "Apple 蘋果", "US_HARD", "科技硬體與網通"),
    ("MSFT", "Microsoft 微軟", "US_SOFT", "軟體與雲端服務"),
    ("GOOGL", "Alphabet Google", "US_MEDIA", "網際網路與媒體"),
    ("AMZN", "Amazon 亞馬遜", "US_RETAIL", "電商與非必需消費"),
    ("META", "Meta Platforms", "US_MEDIA", "網際網路與媒體"),
    ("ORCL", "Oracle 甲骨文", "US_SOFT", "軟體與雲端服務"),
    ("CRM", "Salesforce 賽富時", "US_SOFT", "軟體與雲端服務"),
    ("ADBE", "Adobe 奧多比", "US_SOFT", "軟體與雲端服務"),
    ("NOW", "ServiceNow", "US_SOFT", "軟體與雲端服務"),
    ("INTU", "Intuit", "US_SOFT", "軟體與雲端服務"),
    ("PLTR", "Palantir", "US_SOFT", "軟體與雲端服務"),
    ("PANW", "Palo Alto Networks", "US_SOFT", "軟體與雲端服務"),
    ("CRWD", "CrowdStrike", "US_SOFT", "軟體與雲端服務"),
    ("FTNT", "Fortinet", "US_SOFT", "軟體與雲端服務"),
    ("SNPS", "Synopsys 新思科技", "US_SOFT", "軟體與雲端服務"),
    ("CDNS", "Cadence 益華電腦", "US_SOFT", "軟體與雲端服務"),
    ("SNOW", "Snowflake", "US_SOFT", "軟體與雲端服務"),
    ("DDOG", "Datadog", "US_SOFT", "軟體與雲端服務"),
    ("NET", "Cloudflare", "US_SOFT", "軟體與雲端服務"),
    ("ZS", "Zscaler", "US_SOFT", "軟體與雲端服務"),
    ("APP", "AppLovin", "US_SOFT", "軟體與雲端服務"),
    ("IBM", "IBM", "US_SOFT", "軟體與雲端服務"),
    ("ACN", "Accenture 埃森哲", "US_SOFT", "軟體與雲端服務"),
    ("ADSK", "Autodesk", "US_SOFT", "軟體與雲端服務"),
    ("WDAY", "Workday", "US_SOFT", "軟體與雲端服務"),
    # Hardware / AI Infra / Networking
    ("ANET", "Arista Networks", "US_HARD", "科技硬體與網通"),
    ("CSCO", "Cisco 思科", "US_HARD", "科技硬體與網通"),
    ("DELL", "Dell Technologies 戴爾", "US_HARD", "科技硬體與網通"),
    ("SMCI", "Super Micro 美超微", "US_HARD", "科技硬體與網通"),
    ("VRT", "Vertiv 維諦", "US_HARD", "科技硬體與網通"),
    ("APH", "Amphenol 安費諾", "US_HARD", "科技硬體與網通"),
    ("TEL", "TE Connectivity", "US_HARD", "科技硬體與網通"),
    ("GLW", "Corning 康寧", "US_HARD", "科技硬體與網通"),
    ("MSI", "Motorola Solutions", "US_HARD", "科技硬體與網通"),
    ("HPE", "Hewlett Packard Enterprise", "US_HARD", "科技硬體與網通"),
    ("STX", "Seagate 希捷", "US_HARD", "科技硬體與網通"),
    ("WDC", "Western Digital", "US_HARD", "科技硬體與網通"),
    # Internet / Media / Telecom
    ("NFLX", "Netflix 網飛", "US_MEDIA", "網際網路與媒體"),
    ("DIS", "Disney 迪士尼", "US_MEDIA", "網際網路與媒體"),
    ("TMUS", "T-Mobile", "US_MEDIA", "網際網路與媒體"),
    ("VZ", "Verizon 威瑞森", "US_MEDIA", "網際網路與媒體"),
    ("T", "AT&T", "US_MEDIA", "網際網路與媒體"),
    ("CMCSA", "Comcast 康卡斯特", "US_MEDIA", "網際網路與媒體"),
    ("SPOT", "Spotify", "US_MEDIA", "網際網路與媒體"),
    ("RBLX", "Roblox", "US_MEDIA", "網際網路與媒體"),
    # Consumer Discretionary / Retail / Auto
    ("TSLA", "Tesla 特斯拉", "US_RETAIL", "電商與非必需消費"),
    ("HD", "Home Depot 家得寶", "US_RETAIL", "電商與非必需消費"),
    ("LOW", "Lowe's 勞氏", "US_RETAIL", "電商與非必需消費"),
    ("MCD", "McDonald's 麥當勞", "US_RETAIL", "電商與非必需消費"),
    ("SBUX", "Starbucks 星巴克", "US_RETAIL", "電商與非必需消費"),
    ("NKE", "Nike 耐吉", "US_RETAIL", "電商與非必需消費"),
    ("BKNG", "Booking Holdings", "US_RETAIL", "電商與非必需消費"),
    ("ABNB", "Airbnb", "US_RETAIL", "電商與非必需消費"),
    ("UBER", "Uber", "US_RETAIL", "電商與非必需消費"),
    ("TJX", "TJX Companies", "US_RETAIL", "電商與非必需消費"),
    ("CMG", "Chipotle", "US_RETAIL", "電商與非必需消費"),
    ("MELI", "MercadoLibre", "US_RETAIL", "電商與非必需消費"),
    ("RCL", "Royal Caribbean", "US_RETAIL", "電商與非必需消費"),
    ("GM", "General Motors", "US_RETAIL", "電商與非必需消費"),
    ("F", "Ford 福特", "US_RETAIL", "電商與非必需消費"),
    # Consumer Staples
    ("WMT", "Walmart 沃爾瑪", "US_STAPLES", "必需消費與零售"),
    ("COST", "Costco 好市多", "US_STAPLES", "必需消費與零售"),
    ("PG", "Procter & Gamble 寶僑", "US_STAPLES", "必需消費與零售"),
    ("KO", "Coca-Cola 可口可樂", "US_STAPLES", "必需消費與零售"),
    ("PEP", "PepsiCo 百事可樂", "US_STAPLES", "必需消費與零售"),
    ("PM", "Philip Morris", "US_STAPLES", "必需消費與零售"),
    ("MO", "Altria", "US_STAPLES", "必需消費與零售"),
    ("TGT", "Target 目標百貨", "US_STAPLES", "必需消費與零售"),
    ("MDLZ", "Mondelez", "US_STAPLES", "必需消費與零售"),
    ("CL", "Colgate-Palmolive", "US_STAPLES", "必需消費與零售"),
    # Financials & Payments
    ("JPM", "JPMorgan Chase 摩根大通", "US_FIN", "銀行與金融支付"),
    ("BAC", "Bank of America 美國銀行", "US_FIN", "銀行與金融支付"),
    ("WFC", "Wells Fargo 富國銀行", "US_FIN", "銀行與金融支付"),
    ("GS", "Goldman Sachs 高盛", "US_FIN", "銀行與金融支付"),
    ("MS", "Morgan Stanley 摩根士丹利", "US_FIN", "銀行與金融支付"),
    ("C", "Citigroup 花旗", "US_FIN", "銀行與金融支付"),
    ("BLK", "BlackRock 貝萊德", "US_FIN", "銀行與金融支付"),
    ("SCHW", "Charles Schwab 嘉信", "US_FIN", "銀行與金融支付"),
    ("V", "Visa", "US_FIN", "銀行與金融支付"),
    ("MA", "Mastercard 萬事達卡", "US_FIN", "銀行與金融支付"),
    ("AXP", "American Express 美國運通", "US_FIN", "銀行與金融支付"),
    ("PYPL", "PayPal", "US_FIN", "銀行與金融支付"),
    ("COIN", "Coinbase", "US_FIN", "銀行與金融支付"),
    ("MSTR", "MicroStrategy", "US_FIN", "銀行與金融支付"),
    ("BRK-B", "Berkshire Hathaway 波克夏", "US_FIN", "銀行與金融支付"),
    ("PGR", "Progressive", "US_FIN", "銀行與金融支付"),
    ("CB", "Chubb", "US_FIN", "銀行與金融支付"),
    ("BX", "Blackstone 黑石", "US_FIN", "銀行與金融支付"),
    ("KKR", "KKR", "US_FIN", "銀行與金融支付"),
    # Health Care / Pharma / Biotech
    ("LLY", "Eli Lilly 禮來", "US_HEALTH", "生技醫療與製藥"),
    ("UNH", "UnitedHealth 聯合健康", "US_HEALTH", "生技醫療與製藥"),
    ("JNJ", "Johnson & Johnson 嬌生", "US_HEALTH", "生技醫療與製藥"),
    ("ABBV", "AbbVie 艾伯維", "US_HEALTH", "生技醫療與製藥"),
    ("MRK", "Merck 默沙東", "US_HEALTH", "生技醫療與製藥"),
    ("PFE", "Pfizer 輝瑞", "US_HEALTH", "生技醫療與製藥"),
    ("AMGN", "Amgen 安進", "US_HEALTH", "生技醫療與製藥"),
    ("GILD", "Gilead 吉利德", "US_HEALTH", "生技醫療與製藥"),
    ("VRTX", "Vertex 福泰製藥", "US_HEALTH", "生技醫療與製藥"),
    ("REGN", "Regeneron 再生元", "US_HEALTH", "生技醫療與製藥"),
    ("ISRG", "Intuitive Surgical 直覺外科", "US_HEALTH", "生技醫療與製藥"),
    ("BSX", "Boston Scientific", "US_HEALTH", "生技醫療與製藥"),
    ("SYK", "Stryker", "US_HEALTH", "生技醫療與製藥"),
    ("TMO", "Thermo Fisher 賽默飛", "US_HEALTH", "生技醫療與製藥"),
    ("DHR", "Danaher 丹納赫", "US_HEALTH", "生技醫療與製藥"),
    ("ABT", "Abbott 亞培", "US_HEALTH", "生技醫療與製藥"),
    ("BMY", "Bristol Myers Squibb", "US_HEALTH", "生技醫療與製藥"),
    ("NVO", "Novo Nordisk 諾和諾德", "US_HEALTH", "生技醫療與製藥"),
    # Industrials / Aerospace / Power Equipment
    ("GE", "GE Aerospace 奇異航太", "US_IND", "工業自動化與航太"),
    ("CAT", "Caterpillar 卡特彼勒", "US_IND", "工業自動化與航太"),
    ("DE", "Deere 強鹿", "US_IND", "工業自動化與航太"),
    ("HON", "Honeywell 漢威聯合", "US_IND", "工業自動化與航太"),
    ("UNP", "Union Pacific", "US_IND", "工業自動化與航太"),
    ("UPS", "UPS", "US_IND", "工業自動化與航太"),
    ("BA", "Boeing 波音", "US_IND", "工業自動化與航太"),
    ("RTX", "RTX 雷神", "US_IND", "工業自動化與航太"),
    ("LMT", "Lockheed Martin 洛克希德", "US_IND", "工業自動化與航太"),
    ("NOC", "Northrop Grumman", "US_IND", "工業自動化與航太"),
    ("GD", "General Dynamics", "US_IND", "工業自動化與航太"),
    ("ETN", "Eaton 伊頓", "US_IND", "工業自動化與航太"),
    ("PWR", "Quanta Services", "US_IND", "工業自動化與航太"),
    ("URI", "United Rentals", "US_IND", "工業自動化與航太"),
    ("PH", "Parker-Hannifin", "US_IND", "工業自動化與航太"),
    ("EMR", "Emerson Electric", "US_IND", "工業自動化與航太"),
    ("GEV", "GE Vernova", "US_IND", "工業自動化與航太"),
    ("AXON", "Axon Enterprise", "US_IND", "工業自動化與航太"),
    # Energy
    ("XOM", "ExxonMobil 埃克森美孚", "US_ENERGY", "能源石油與天然氣"),
    ("CVX", "Chevron 雪佛龍", "US_ENERGY", "能源石油與天然氣"),
    ("COP", "ConocoPhillips 康菲", "US_ENERGY", "能源石油與天然氣"),
    ("SLB", "SLB 斯倫貝謝", "US_ENERGY", "能源石油與天然氣"),
    ("EOG", "EOG Resources", "US_ENERGY", "能源石油與天然氣"),
    ("OXY", "Occidental 西方石油", "US_ENERGY", "能源石油與天然氣"),
    ("MPC", "Marathon Petroleum", "US_ENERGY", "能源石油與天然氣"),
    ("PSX", "Phillips 66", "US_ENERGY", "能源石油與天然氣"),
    ("VLO", "Valero Energy", "US_ENERGY", "能源石油與天然氣"),
    ("WMB", "Williams Companies", "US_ENERGY", "能源石油與天然氣"),
    # Utilities / AI Power & Materials
    ("NEE", "NextEra Energy", "US_UTIL", "電力公用與原物料"),
    ("CEG", "Constellation Energy", "US_UTIL", "電力公用與原物料"),
    ("VST", "Vistra", "US_UTIL", "電力公用與原物料"),
    ("SO", "Southern Company", "US_UTIL", "電力公用與原物料"),
    ("DUK", "Duke Energy", "US_UTIL", "電力公用與原物料"),
    ("LIN", "Linde 林德氣體", "US_UTIL", "電力公用與原物料"),
    ("FCX", "Freeport-McMoRan", "US_UTIL", "電力公用與原物料"),
    ("NEM", "Newmont 紐蒙特黃金", "US_UTIL", "電力公用與原物料"),
    ("SHW", "Sherwin-Williams", "US_UTIL", "電力公用與原物料"),
    ("APD", "Air Products", "US_UTIL", "電力公用與原物料"),
]

_GICS_SECTOR_MAP_ZH: dict[str, tuple[str, str]] = {
    "Information Technology": ("US_TECH", "資訊科技"),
    "Health Care": ("US_HEALTH", "生技醫療與製藥"),
    "Financials": ("US_FIN", "銀行與金融支付"),
    "Consumer Discretionary": ("US_RETAIL", "電商與非必需消費"),
    "Communication Services": ("US_MEDIA", "網際網路與媒體"),
    "Industrials": ("US_IND", "工業自動化與航太"),
    "Consumer Staples": ("US_STAPLES", "必需消費與零售"),
    "Energy": ("US_ENERGY", "能源石油與天然氣"),
    "Utilities": ("US_UTIL", "電力公用與原物料"),
    "Materials": ("US_UTIL", "電力公用與原物料"),
    "Real Estate": ("US_REIT", "不動產與 REITs"),
}


def normalize_us_symbol(symbol: str) -> str:
    """Normalize a US ticker symbol (strip spaces/exchange prefix, convert '.' share class to Yahoo '-')."""
    clean = symbol.strip().upper()
    if ":" in clean:
        clean = clean.split(":", 1)[-1]
    if clean in ("BRK.B", "BF.B"):
        clean = clean.replace(".", "-")
    return clean


def fetch_us_sector_map(cache_ttl_seconds: int = 86400 * 7) -> dict[str, dict[str, str]]:
    """Return GICS sector map for US equities matching TW sector_map schema."""
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if _US_SECTOR_CACHE.exists() and (time.time() - _US_SECTOR_CACHE.stat().st_mtime) < cache_ttl_seconds:
        try:
            data = json.loads(_US_SECTOR_CACHE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and len(data) >= 150:
                return data
        except Exception:
            pass

    sector_map: dict[str, dict[str, str]] = {}
    try:
        resp = requests.get(_SP500_CSV_URL, timeout=10)
        resp.raise_for_status()
        df = pd.read_csv(io.StringIO(resp.text))
        for _, row in df.iterrows():
            sym = normalize_us_symbol(str(row.get("Symbol", "")))
            if not sym:
                continue
            gics_sec = str(row.get("GICS Sector", "")).strip()
            gics_sub = str(row.get("GICS Sub-Industry", "")).strip()
            if "Semiconductor" in gics_sub:
                code, name = "US_SEMI", "半導體與設備"
            elif "Software" in gics_sub or "IT Consulting" in gics_sub:
                code, name = "US_SOFT", "軟體與雲端服務"
            elif "Hardware" in gics_sub or "Communications Equipment" in gics_sub or "Electronic" in gics_sub:
                code, name = "US_HARD", "科技硬體與網通"
            else:
                code, name = _GICS_SECTOR_MAP_ZH.get(gics_sec, ("US_OTHER", gics_sec or "美股核心"))
            sector_map[sym] = {"code": code, "name": name, "company": str(row.get("Security", sym)).strip()}
    except Exception:
        pass

    # Overlay curated high-beta / Nasdaq names with crisp bilingual labels
    for sym, comp_name, code, sec_name in _CURATED_US_UNIVERSE:
        sector_map[sym] = {"code": code, "name": sec_name, "company": comp_name}

    try:
        _US_SECTOR_CACHE.write_text(json.dumps(sector_map, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return sector_map


def fetch_us_universe(top_n: int = 160) -> list[dict[str, str]]:
    """Return active liquid US equity universe (up to top_n symbols)."""
    sec_map = fetch_us_sector_map()
    items: list[dict[str, str]] = []
    seen: set[str] = set()
    for sym, name, _, _ in _CURATED_US_UNIVERSE:
        if sym in seen:
            continue
        seen.add(sym)
        items.append({"symbol": sym, "name": name, "market": "US"})
    for sym, info in sec_map.items():
        if len(items) >= top_n:
            break
        if sym in seen:
            continue
        seen.add(sym)
        items.append({"symbol": sym, "name": info.get("company", sym), "market": "US"})
    return items[:top_n]


def _normalize_yf_df(raw: pd.DataFrame) -> pd.DataFrame:
    if raw is None or raw.empty:
        return pd.DataFrame()
    df = raw.copy()
    if isinstance(df.columns, pd.MultiIndex):
        lvl0 = df.columns.get_level_values(0)
        lvl1 = df.columns.get_level_values(1) if df.columns.nlevels > 1 else lvl0
        df.columns = lvl1 if "Close" in lvl1 and "Close" not in lvl0 else lvl0
    cols = [c for c in ("Open", "High", "Low", "Close", "Volume") if c in df.columns]
    if len(cols) < 5:
        return pd.DataFrame()
    df = df[cols].copy()
    df.index = pd.to_datetime(df.index).tz_localize(None)
    df.index.name = "Date"
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    df = df[df["Close"] > 0].sort_index()
    df = df[~df.index.duplicated(keep="last")]
    return df


def fetch_us_stock_history(symbol: str, years: int = 2, cache_ttl_seconds: int = 3600) -> pd.DataFrame:
    """Fetch adjusted US equity daily OHLCV via Yahoo Finance with local parquet cache."""
    _US_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    sym = normalize_us_symbol(symbol)
    cache_path = _US_CACHE_DIR / f"{sym}_{years}y.parquet"
    if cache_path.exists() and (time.time() - cache_path.stat().st_mtime) < cache_ttl_seconds:
        try:
            df = pd.read_parquet(cache_path)
            if not df.empty:
                return df
        except Exception:
            pass

    end_dt = datetime.now() + timedelta(days=1)
    start_dt = end_dt - timedelta(days=int(years * 365 + 45))
    try:
        raw = yf.download(
            sym,
            start=start_dt.strftime("%Y-%m-%d"),
            end=end_dt.strftime("%Y-%m-%d"),
            auto_adjust=True,
            progress=False,
            threads=False,
        )
        df = _normalize_yf_df(raw)
        if not df.empty:
            df.to_parquet(cache_path)
            return df
    except Exception:
        pass

    if cache_path.exists():
        try:
            return pd.read_parquet(cache_path)
        except Exception:
            pass
    # Fallback to any cached larger-horizon US or macro parquet (e.g., TQQQ/QLD/QQQ/SPY cache)
    fallback_candidates = [
        _CACHE_DIR / "macro" / f"{sym}.parquet",
        *sorted(_US_CACHE_DIR.glob(f"{sym}_*y.parquet"), reverse=True),
    ]
    for fb in fallback_candidates:
        if fb.exists():
            try:
                fb_df = pd.read_parquet(fb)
                if not fb_df.empty:
                    fb_df.index = pd.to_datetime(fb_df.index).tz_localize(None)
                    sliced = fb_df[fb_df.index >= pd.Timestamp(start_dt.date())]
                    return sliced if len(sliced) >= 30 else fb_df
            except Exception:
                continue
    return pd.DataFrame()


def _latest_completed_us_trade_date() -> pd.Timestamp:
    """Return the most recent completed US market trading date (handles weekends cleanly)."""
    now = datetime.now()
    # Subtract 1 day if before ~06:00 local (Taipei) / US close, then walk back off Sat/Sun
    d = now.date()
    if d.weekday() == 5:  # Saturday -> Friday
        d = d - timedelta(days=1)
    elif d.weekday() == 6:  # Sunday -> Friday
        d = d - timedelta(days=2)
    elif now.hour < 6:
        d = d - timedelta(days=1)
        if d.weekday() == 6:
            d = d - timedelta(days=2)
        elif d.weekday() == 5:
            d = d - timedelta(days=1)
    return pd.Timestamp(d)


def _read_best_cached_us_parquet(sym: str, years: int, *, max_age_seconds: Optional[float] = None) -> Optional[pd.DataFrame]:
    """Read exact `{sym}_{years}y.parquet` or slice a longer cached parquet (e.g. `7y`) cleanly."""
    now_ts = time.time()
    latest_td = _latest_completed_us_trade_date()
    candidate_years = [years] + [y for y in (7, 5, 3, 2, 1) if y > years]
    if max_age_seconds is None:
        candidate_years += [y for y in (5, 3, 2, 1) if y not in candidate_years]
    target_bars = int(years * 252 + 45)
    for cy in candidate_years:
        p = _US_CACHE_DIR / f"{sym}_{cy}y.parquet"
        if not p.exists():
            continue
        age_ok = max_age_seconds is None or (now_ts - p.stat().st_mtime) < max_age_seconds
        try:
            df = pd.read_parquet(p)
            if df.empty:
                continue
            last_bar = pd.Timestamp(df.index.max()).normalize()
            if age_ok or last_bar >= latest_td:
                return df.tail(target_bars).copy() if cy > years else df
        except Exception:
            continue
    return None


def fetch_us_universe_histories(
    universe: list[dict[str, str]] | list[str],
    years: int = 2,
    cache_ttl_seconds: int = 21600,
) -> dict[str, pd.DataFrame]:
    """Batch-fetch US universe OHLCV histories cleanly using cached parquets + chunked yf.download."""
    _US_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    syms = [normalize_us_symbol(u["symbol"] if isinstance(u, dict) else u) for u in universe]
    results: dict[str, pd.DataFrame] = {}
    missing: list[str] = []

    for sym in syms:
        cached = _read_best_cached_us_parquet(sym, years, max_age_seconds=cache_ttl_seconds)
        if cached is not None:
            results[sym] = cached
            continue
        missing.append(sym)

    if missing:
        end_dt = datetime.now() + timedelta(days=1)
        start_dt = end_dt - timedelta(days=int(years * 365 + 45))
        for i in range(0, len(missing), 60):
            chunk = missing[i : i + 60]
            try:
                bulk = yf.download(
                    chunk,
                    start=start_dt.strftime("%Y-%m-%d"),
                    end=end_dt.strftime("%Y-%m-%d"),
                    group_by="ticker",
                    auto_adjust=True,
                    progress=False,
                    threads=True,
                )
                for sym in chunk:
                    try:
                        sub = bulk[sym] if (isinstance(bulk.columns, pd.MultiIndex) and sym in bulk.columns.get_level_values(0)) else bulk
                        df = _normalize_yf_df(sub)
                        if not df.empty:
                            df.to_parquet(_US_CACHE_DIR / f"{sym}_{years}y.parquet")
                            results[sym] = df
                    except Exception:
                        pass
            except Exception:
                pass

    # Fallback to any stale/longer cache on disk if Yahoo throttled or offline
    for sym in syms:
        if sym not in results:
            stale = _read_best_cached_us_parquet(sym, years, max_age_seconds=None)
            if stale is not None:
                results[sym] = stale
    return results


def _fetch_yahoo_chart_quote(sym: str, sec_map: dict[str, dict[str, str]]) -> Optional[RealtimeQuote]:
    try:
        r = requests.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=1d",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=5,
        )
        r.raise_for_status()
        res = (r.json().get("chart", {}).get("result") or [None])[0]
        if not res:
            return None
        meta = res.get("meta", {})
        px = meta.get("regularMarketPrice")
        quotes = (res.get("indicators", {}).get("quote") or [{}])[0]
        opens = [x for x in (quotes.get("open") or []) if x is not None]
        highs = [x for x in (quotes.get("high") or []) if x is not None]
        lows = [x for x in (quotes.get("low") or []) if x is not None]
        closes = [x for x in (quotes.get("close") or []) if x is not None]
        vols = [x for x in (quotes.get("volume") or []) if x is not None]
        if px is None or float(px) <= 0:
            return None
        px_f = float(px)
        prev_c = meta.get("previousClose") or (closes[-2] if len(closes) >= 2 else meta.get("chartPreviousClose"))
        prev_f = float(prev_c) if prev_c else (opens[-1] if opens else px_f)
        chg = px_f - prev_f
        chg_pct = (chg / prev_f * 100.0) if prev_f > 0 else 0.0
        ts_val = meta.get("regularMarketTime")
        ts_str = datetime.fromtimestamp(int(ts_val)).strftime("%Y-%m-%d %H:%M:%S") if ts_val else datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return RealtimeQuote(
            symbol=sym,
            name=sec_map.get(sym, {}).get("company", sym),
            market="US",
            price=round(px_f, 2),
            prev_close=round(prev_f, 2),
            open=round(float(opens[-1]) if opens else px_f, 2),
            high=round(float(meta.get("regularMarketDayHigh") or (highs[-1] if highs else px_f)), 2),
            low=round(float(meta.get("regularMarketDayLow") or (lows[-1] if lows else px_f)), 2),
            volume_shares=int(meta.get("regularMarketVolume") or (vols[-1] if vols else 0)),
            change=round(chg, 2),
            change_pct=round(chg_pct, 2),
            best_bids=[],
            best_asks=[],
            timestamp=ts_str,
            is_delayed_or_closed=False,
        )
    except Exception:
        return None


def fetch_us_realtime_quotes(symbols: Iterable[str]) -> list[RealtimeQuote]:
    """Fetch latest US quotes (intraday/close) via Yahoo v8 chart meta with yf.download fallback."""
    sec_map = fetch_us_sector_map()
    now_ts = time.time()
    wanted = [normalize_us_symbol(s) for s in symbols if normalize_us_symbol(s)]
    results: dict[str, RealtimeQuote] = {}
    uncached: list[str] = []

    for sym in wanted:
        c = _US_QUOTE_CACHE.get(sym)
        if c and (now_ts - c[0]) < _US_QUOTE_TTL:
            results[sym] = c[1]
        else:
            uncached.append(sym)

    if uncached and len(uncached) <= 15:
        still_missing = []
        for sym in uncached:
            q = _fetch_yahoo_chart_quote(sym, sec_map)
            if q is not None:
                results[sym] = q
                _US_QUOTE_CACHE[sym] = (now_ts, q)
            else:
                still_missing.append(sym)
        uncached = still_missing

    if uncached:
        try:
            bulk = yf.download(
                uncached,
                period="5d",
                interval="1d",
                group_by="ticker",
                auto_adjust=False,
                progress=False,
                threads=True,
            )
            for sym in uncached:
                try:
                    sub = bulk[sym] if (isinstance(bulk.columns, pd.MultiIndex) and sym in bulk.columns.get_level_values(0)) else bulk
                    df = _normalize_yf_df(sub)
                    if df.empty:
                        continue
                    last = df.iloc[-1]
                    prev_c = float(df["Close"].iloc[-2]) if len(df) >= 2 else float(last["Open"])
                    px = float(last["Close"])
                    chg = px - prev_c
                    chg_pct = (chg / prev_c * 100.0) if prev_c > 0 else 0.0
                    comp = sec_map.get(sym, {}).get("company", sym)
                    q = RealtimeQuote(
                        symbol=sym,
                        name=comp,
                        market="US",
                        price=round(px, 2),
                        prev_close=round(prev_c, 2),
                        open=round(float(last["Open"]), 2),
                        high=round(float(last["High"]), 2),
                        low=round(float(last["Low"]), 2),
                        volume_shares=int(last["Volume"]),
                        change=round(chg, 2),
                        change_pct=round(chg_pct, 2),
                        best_bids=[],
                        best_asks=[],
                        timestamp=df.index[-1].strftime("%Y-%m-%d"),
                        is_delayed_or_closed=False,
                    )
                    results[sym] = q
                    _US_QUOTE_CACHE[sym] = (now_ts, q)
                except Exception:
                    pass
        except Exception:
            pass

    return [results[s] for s in wanted if s in results]


def fetch_us_market_snapshot(limit: int = 120) -> pd.DataFrame:
    """Build full US core universe latest close/turnover/change snapshot DataFrame."""
    uni = fetch_us_universe(top_n=min(limit, 180))
    hist_map = fetch_us_universe_histories(uni, years=1, cache_ttl_seconds=3600)
    sec_map = fetch_us_sector_map()
    rows = []
    for u in uni:
        sym = u["symbol"]
        df = hist_map.get(sym)
        if df is None or len(df) < 2:
            continue
        last, prev = df.iloc[-1], df.iloc[-2]
        c = float(last["Close"])
        pc = float(prev["Close"])
        chg = c - pc
        vol = float(last["Volume"])
        rows.append(
            {
                "symbol": sym,
                "name": u.get("name", sym),
                "sector": sec_map.get(sym, {}).get("name", "美股核心"),
                "market": "US",
                "date": df.index[-1].strftime("%Y-%m-%d"),
                "open": round(float(last["Open"]), 2),
                "high": round(float(last["High"]), 2),
                "low": round(float(last["Low"]), 2),
                "close": round(c, 2),
                "change": round(chg, 2),
                "change_pct": round((chg / pc * 100.0) if pc > 0 else 0.0, 2),
                "volume": int(vol),
                "turnover": round(c * vol, 0),
            }
        )
    df_out = pd.DataFrame(rows)
    if not df_out.empty:
        df_out = df_out.sort_values("turnover", ascending=False).reset_index(drop=True)
    return df_out


def fetch_us_earnings_blackout(symbols: Iterable[str], within_days: int = 4, ref_date: Optional[str] = None) -> dict[str, dict]:
    """Check whether upcoming US earnings fall within `within_days` calendar days (cached 24h)."""
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    now_ts = time.time()
    cache: dict[str, dict] = {}
    if _US_EARNINGS_CACHE.exists():
        try:
            cache = json.loads(_US_EARNINGS_CACHE.read_text(encoding="utf-8"))
        except Exception:
            cache = {}

    ref_dt = pd.Timestamp(ref_date or datetime.now().strftime("%Y-%m-%d")).normalize()
    out: dict[str, dict] = {}
    updated = False

    for raw in symbols:
        sym = normalize_us_symbol(raw)
        entry = cache.get(sym)
        if not entry or (now_ts - float(entry.get("ts", 0))) > 86400:
            next_dt_str = None
            try:
                ed = yf.Ticker(sym).get_earnings_dates(limit=4)
                if ed is not None and not ed.empty:
                    idx_dates = pd.to_datetime(ed.index).tz_localize(None).normalize()
                    upcoming = [d for d in idx_dates if d >= ref_dt]
                    if upcoming:
                        next_dt_str = min(upcoming).strftime("%Y-%m-%d")
            except Exception:
                pass
            entry = {"ts": now_ts, "next_earnings": next_dt_str}
            cache[sym] = entry
            updated = True

        next_s = entry.get("next_earnings")
        days_until = None
        blackout = False
        if next_s:
            try:
                days_until = int((pd.Timestamp(next_s) - ref_dt).days)
                blackout = 0 <= days_until <= within_days
            except Exception:
                pass
        out[sym] = {"next_earnings": next_s, "days_until": days_until, "blackout": blackout}

    if updated:
        try:
            _US_EARNINGS_CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    return out
