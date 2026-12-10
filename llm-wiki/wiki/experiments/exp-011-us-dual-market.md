# Experiment 011 — US Equities Dual-Market Strategy Calibration & One-Shot OOS (Trial #18)

Related: [[index]], [[exp-009-wave-compound-c0]], [[winrate-vs-payoff-duality]], [[wilson-lower-bound]]
Raw Artifact: `llm-wiki/raw/run_014_us_is_audit.json` (**Trial #18**, `178–180` liquid US equities, S&P 500 + Nasdaq 100 + GICS sectors, `0` tax + `5 bps/side` slippage = `0.10%` round-trip)

## 1. Structural Microstructure Changes (Taiwan $\rightarrow$ US)
1. **Transaction Cost & Volatility Floor**: US `0%` securities tax reduces friction from Taiwan's `0.771%` to `~0.10%`; lowering the minimum volatility gate from `ATR% >= 2.2%` to **`ATR% >= 1.5%`** avoids excluding compounding mega/large-cap leaders (`NVDA`, `MSFT`, `AAPL`, `COST`).
2. **Rejection of `CMF_20` Proxy**: Unlike Taiwan's true fund-identity `Trust_20D > 0` flow, price-derived Chaikin Money Flow (`CMF_20 > 0`) penalized red OU pullback candles (`IS CAGR +25.2% -> +16.0%`, `PF 1.67 -> 1.39`, `2023 -12.38%`), so **`CMF_20` was rejected**.
3. **Earnings Blackout Guard**: Live US paper trading (`paper_trader.py`) checks `yfinance` upcoming earnings dates and blocks new entries within `<= 4` calendar days before earnings to prevent unhedged overnight gap-downs.

## 2. Controlled `2019–2023` In-Sample Ablation (`178` US Stocks)
| Variant | Trades ($n$) | WR | PF | CAGR | Total | MDD | Sharpe | `2022` Fed Bear | Verdict |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `US_V0_Defensive (5×InvATR)` | 288 | 68.4% | 1.18 | +4.4% | +19.7% | -16.9% | 0.43 | -6.3% | Rejected |
| **`US_C0_Wave (ATR>=1.5%, Brd>=40%)`** | **78** | 43.6% | **1.67** | **+25.2%** | **+155.3%** | -26.3% | **1.02** | **+5.56%** | **`PROMOTED`** |
| `US_C1_Wave (CMF_20 > 0.02)` | 76 | 39.5% | 1.39 | +16.0% | +85.7% | -30.4% | 0.72 | +3.63% | Rejected |
| `US_C2_Wave (CMF_20 > 0.00)` | 79 | 38.0% | 1.42 | +17.1% | +93.3% | -26.3% | 0.75 | +3.62% | Rejected |
| `US_C0_a020 (ATR>=2.0%, Brd>=40%)` | 75 | 46.7% | 1.59 | +21.3% | +123.0% | -22.4% | 0.90 | -0.24% | Inferior |
| `US_C0_a022 (ATR>=2.2%, Brd>=40%)` | 74 | 44.6% | 1.25 | +12.0% | +62.0% | -27.5% | 0.58 | -3.19% | Inferior |

## 3. One-Shot Sealed Out-of-Sample (`2024-01-01 ~ 2026-12-09`) & `2026` YTD Replay
- **One-Shot US OOS (`2024–2026`, `100,000 USD`)**: **`$220,807` (`+120.81%`, CAGR `+30.96%`)**, `n = 65`, **WR `50.77%`**, **PF `2.58`**, **Sharpe `1.15`**, **MDD `-24.02%`** (`2024: +6.50%`, `2025: +20.87%`, `2026: +71.54%`).
- **US 2026 YTD Replay (`10,000 USD`)**: **`$15,210` (`+52.10%`)**, `n = 24`, **WR `58.33%`**, **PF `3.47`**, **Sharpe `1.69`**, **MDD `-9.13%`**.
- **Deployment**: Full dual-market (`tw` vs `us`) switcher deployed across `quant_engine` (`us_market.py`, `replay.py`, `paper_trader.py`, `api.py`) and all `openstock-web` routes (`/quant`, `/paper-trade`, `/replay-2026`, `/dashboard`, `/watchlist`, `/stocks/[symbol]`, Sidebar/TabBar/Search).
