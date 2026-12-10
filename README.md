# TW & US Quantitative Trading System + OpenStock Web

Dual-market (**Taiwan Equities + US Equities**) quantitative research, strict In-Sample / Sealed Out-of-Sample auditing, 2026 causal chronological replay, and 10-day live paper-trading system backed by an automated Karpathy-style **LLM Wiki** (`llm-wiki/`).

## Architecture

- **`quant_engine/`**: FastAPI/Starlette REST engine (`api.py`), multi-horizon causal strategies (`strategies.py`), execution backtester with ±10% limit-up/down rules (`backtester.py`), US market & GICS sector + earnings blackout adapter (`us_market.py`), TWSE/TPEx/FinMind data sources (`data_sources.py`), PIT Top-100 & Ledoit-Wolf shrinkage risk module (`portfolio_optimizer.py`), strict audit & statistical significance suite (`rigorous_audit.py`), 2026 YTD causal replay (`replay.py`), and auto-scheduled 10-day paper trader (`paper_trader.py`).
- **`openstock-web/`**: Next.js 15 + React + Lightweight Charts frontend with global `🇹🇼 台股 | 🇺🇸 美股` market scope switcher (`/paper-trade`, `/quant`, `/replay-2026`, `/stocks/[symbol]`, `/dashboard`, `/watchlist`).
- **`tests/`**: Unit & invariant suite (`test_quant_engine.py`, `21/21` tests passing).
- **`llm-wiki/`**: Compiled knowledge base (`wiki/`), immutable raw backtest artifacts (`raw/`), and live paper-trading state & daily snapshots (`paper_trading/`).

## Verified Strategy & Backtest Results

### 1. Core Strategy Governance (`C0` Wave-Compound, 3×33% Uncapped Chandelier Trail)
- **Entry (`Sig_short`)**: `Breadth >= 40%`, `Close > EMA_20 > EMA_60` (`EMA_20_Slope > 0`), `PIT_Top100` dollar turnover, `Sector_Rank >= 0.65`, `ATR% >= 2.2%` (`1.5%` US), `ER_20 >= 0.20`, `(Z_5 <= -0.75 | RSI_3 <= 35)`, `Stabilized`, plus Bear-Leader defense (`Breadth < 55%` requires `Ret60_Rank >= 0.65 & Vol_Surge >= 1.15`) and TW `Trust_20D > 0` / US 4-day pre-earnings blackout.
- **Exits**: Close-confirmed Chandelier trailing stop (`3.2 ATR` when breadth ≥ 55% else `2.2 ATR`), `+1.2 ATR` breakeven ratchet, intraday `-3.0 ATR` catastrophe guard, `60d` max hold.

### 2. Taiwan Equities Verification
- **Strict 2024–2026 Sealed OOS (Trial #8, `40` stocks, `0.771%` conservative round-trip cost)**:
  - `short` OU Reversion: **`64.61%` Win Rate** (`178` trades, Wilson LB `58.53%`, binomial `p = 6e-5`, PF `1.19`). See [`llm-wiki/raw/sealed_oos_lock.json`](llm-wiki/raw/sealed_oos_lock.json).
- **2019–2023 IS (`C0` Wave-Compound, Trial #16)**:
  - `+34.1%` CAGR (`+270.5%` total, PF `2.12`, Sharpe `1.18`, `2022 +2.6%`, MDD `-36.7%`). See [`llm-wiki/wiki/experiments/exp-009-wave-compound-c0.md`](llm-wiki/wiki/experiments/exp-009-wave-compound-c0.md).
- **2026 YTD Causal Replay (`100,000 NTD`, odd lots)**:
  - **`195,225 NTD` (`+95.23%`)**, `22` trades, `59.09%` WR, PF `2.65`, Sharpe `1.75`, MDD `-36.33%`.

### 3. US Equities Verification (`180` Liquid Symbols, `10bps` RT Slippage, `0` Tax)
- **2019–2023 Strictly In-Sample (`C0` 3×33%)**:
  - **`41.42%` CAGR**, `68` trades, `50.0%` WR, PF `2.19`, Sharpe `1.39`, MDD `-21.25%`, `t-stat = +2.46`.
- **2024–2026 Sealed OOS (Trial #19, `us_sealed_oos_lock.json`)**:
  - **`+93.69%` Total (`25.24%` CAGR)**, `65` trades, `50.77%` WR, PF `2.30`, Sharpe `1.03`, MDD `-23.03%`, **`t-stat = 2.036` (`p = 0.02295`)**, Bootstrap 95% CI `[+0.341%, +8.97%]`. See [`llm-wiki/raw/us_sealed_oos_lock.json`](llm-wiki/raw/us_sealed_oos_lock.json).
- **2026 YTD Causal Replay (`10,000 USD`)**:
  - **`$15,210` (`+52.10%`)**, `24` trades, `58.33%` WR, PF `3.47`, Sharpe `1.69`, MDD `-9.13%`.

### 4. Latest Automated Verification
- Python Unit & Invariant Suite: `python -m unittest discover -s tests -p 'test_*.py' -v` -> **`21/21 OK`** (`0.799s`).
- LLM Wiki Integrity Linter (`lint_wiki()`): **Healthy (`0` broken links / unindexed pages)**.
- Frontend Checks: `tsc --noEmit` (`0` errors) & `next build --turbopack` (`34/34` routes built).

Full experiment catalog and raw JSON logs are indexed in [`llm-wiki/wiki/index.md`](llm-wiki/wiki/index.md).

## Running Locally

```bash
# 1. Python REST API (with DST-aware post-close & intraday paper-trading scheduler)
uvicorn quant_engine.api:app --host 127.0.0.1 --port 8000

# 2. Next.js Frontend
npm --prefix openstock-web run build
npm --prefix openstock-web run start -- --hostname 127.0.0.1 --port 3000
```
