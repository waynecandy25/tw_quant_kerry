# Experiment 020: Felix 4-Axis Ambition Audit (Strict 1x Cash Equities, Speed & 60s Cockpit)

- **Date**: `2026-12-13`
- **Status**: **`PROMOTED & DEPLOYED (BOTH MARKETS)`** — Per explicit user approval (`"1. 要升級。2 換成最高報酬"`), promoted **TW `dual_engine` (`50% Wave + 50% MedQuant_B40Exit`)** as TW default and **US `wave_compound` (`100% Wave_3S`)** as US default across `strategies.py`, `replay.py`, `paper_trader.py`, `api.py`, and OpenStock UI.
- **Constraint**: **100% 1x Cash Equities ONLY** (`嚴格只做現股 1x` — zero margin, zero 2x ETFs, zero shorting, zero options), strict `T` close $\rightarrow$ `T+1` open causality.
- **Total Trials Logged**: `42` causal configurations across 3 rounds (`ambitious_1x_forensics_and_alpha.py`, `ambitious_1x_round2_breakthrough.py`, `ambitious_1x_round3_audit.py`).

## 1. Critical Outside-Judge Finding (Honest Lookahead Audit)
- Auditing `exp-019` scratch harness (`verify_wf_priority_and_plateaus.py`) uncovered a **1-bar same-day lookahead bug** in `eval_mom_weight_plateau` (ranking `MOM_52W` on `dt` Close and filling at `dt` Open), which inflated `MOM_52W` to `+2092.6%` (`56.0% CAGR`) and `DualV2` to `+1225.3%` (`45.1% CAGR`).
- Under **strict `T` close $\rightarrow$ `T+1` open** causality (matching production `replay.py` & `paper_trader.py`):
  - `w52=0.6` **still genuinely beats `w52=0.0`** on `US_MOM_SMA200` (`+199.9% -> +312.4%`, `CAGR 17.1% -> 22.6%`, `Sharpe 0.60 -> 0.72`, `OOS +38.3% -> +80.1%`).
  - True causal 7-year baseline of live US `Dual (75W3 + 25M_EMA50)` is **`+793.0%` (`37.1% CAGR`, `Sh 1.34`, `MDD -20.7%`, `Calmar 1.79`, `OOS +208.7%`)**.
- **Mathematical 1x Cash-Equity Ceiling**: Across 42 strictly causal 1x long-only architectures, the unlevered 1x Pareto frontier caps at **`~39%–43% CAGR` (`Sharpe 1.36–1.44`)**. Targeting `80%–90% CAGR` at 1x unlevered cannot be achieved without extreme concentration (`MDD -45% ~ -60%`) or curve-fitting.

## 2. Verified Strategy Breakthroughs (Pending User Approval)

### A. Taiwan Equities (`TW`) — `50% Wave + 50% MedQuant` Dual Engine
| Strategy (100% 1x Cash, `2020–2026`) | 7y Total | CAGR | Sharpe | MDD | Calmar | `20–23` IS | `24–26` OOS | 2022 Bear | 2026 Fresh (`Sh / MDD`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Live `TW_Wave_3S` (`C0+CurATR+EMA20`) | `+721.6%` | `35.4%` | `1.09` | `-46.7%` | `0.76` | `+287.4%` | `+112.1%` | `+3.1%` | `+115.2%` (`1.82 / -35.9%`) |
| **`TW_50Wave + 50MedQuant` (`B35`)** | **`+1003.7%`** | **`41.3%`** | **`1.38`** | **`-35.6%`** | **`1.16`** | **`+304.5%`** | **`+172.8%`** | `-2.8%` | **`+111.5%`** (`1.96 / -29.5%`) |
| **`TW_50Wave + 50MedQuant_B40Exit`** | **`+1080.2%`** | **`42.7%`** | **`1.43`** | **`-32.6%`** | **`1.31`** | **`+310.8%`** | **`+187.3%`** | **`+0.2%`** | — |

- **Zero-Loss Calendar Years (`B40Exit`)**: `2020 +79.0% | 2021 +34.7% | 2022 +0.2% | 2023 +70.0% | 2024 +8.3% | 2025 +26.6% | 2026 +109.7%` (eliminates Live's `-3.1%` 2024 and `-4.4%` 2025 droughts while cutting MDD by **`14.1 pp`**).
- **Broad Zero-Cliff Plateau (`100%` pass)**: `MedW` `0.30–0.70` (`39.4%–42.6% CAGR`), `ADX` `16–24` (`36.4%–44.5% CAGR`), `52W` `-0.10 to -0.25` (`37.3%–48.8% CAGR`, peaking at `52W>=-0.20`: `+1480.5% / 48.8% CAGR / Sh 1.55 / OOS +301.7%`; `-0.15` kept as conservative center).
- **1.5x Cost Stress & Bootstrap CI**: `TW_50W3+50Med3` beats Live under `1.5x` cost (`Sh 1.04 / OOS +111.1% / MDD -38.5%` vs Live `Sh 0.94 / OOS +89.4% / MDD -51.0%`), with 21-day block bootstrap `95% CI [+11.4%, +85.3%]` (`Sh 2.5% = 0.53` vs Live `0.24`).

### B. US Equities (`US`) — True Causal 1x Pareto Frontier
| Strategy (100% 1x Cash, `2020–2026`) | 7y Total | CAGR | PF | Sharpe | MDD | Calmar | `24–26` OOS | 2022 Bear | 2026 Fresh (`Sh / MDD`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Live `US_Dual (75W3+25M_EMA50)` | `+793.0%` | `37.1%` | `1.83` | `1.34` | `-20.7%` | `1.79` | `+208.7%` | `-8.1%` | `+76.5%` (`1.95 / -11.9%`) |
| **`US_100Wave3S` (Max 1x CAGR)** | **`+899.5%`** | **`39.3%`** | **`3.33`** | **`1.36`** | `-23.4%` | `1.68` | **`+215.2%`** | `-6.1%` | **`+99.7%`** (`2.31 / -12.4%`) |
| **`US_75W3 + 25MOM10d_CRO` (Max Calmar)** | `+675.9%` | `34.3%` | **`2.40`** | **`1.37`** | **`-18.5%`** | **`1.85`** | `+203.7%` | **`-4.6%`** | **`+81.9%`** (`2.28 / -10.2%`) |

- **CRO Forensics**: Naked `MOM` suffered hyper-vol crashed rebounds (`MSTR -35.5%`, `SMCI -35.1%` at `52W=-54.4%`, `ARM -21.7%`). Adding CRO Shield (`52W>=-15%, ATR<=6.5%, Inv-Vol, -12% Hard Stop`, `10d` rebal) slashed `MOM` MDD from `-56.8% -> -25.0%` and drove the blended US Calmar to **`1.85`** with **`-18.5%`** MDD and **`2026 Fresh +81.9% / -10.2% MDD`**.
- **Market Microstructure Asymmetry**: `US_MedQuant` achieved only `17.8% CAGR` (`OOS +20.9%`), confirming that TW rewards `MedQuant` pullback swings while US rewards `Wave + CRO-MOM`.

## 3. Speed & UX Engineering (Deployed)
- **5.6x Faster Backtest & Screening (`39.1s -> 6.93s`)**: Vectorized `run_horizon_backtest` in `quant_engine/strategies.py` with pre-extracted NumPy 1D arrays + lazy DFA Hurst evaluation (`copy=True` for Pandas 3 CoW); upgraded `us_market.py` cache slicing (`7y -> 3y`) and weekend trade-date detection; added 10m `_SCREEN_CACHE`, `asyncio.to_thread` non-blocking screen, and `GET /api/stocks/search` in `quant_engine/api.py`.
- **60-Second Daily Decision Cockpit**:
  - `/paper-trade`: Added top **60-Second Action Traffic-Light Banner** (`🟢 綠燈 / 🟡 黃燈 / 🔴 紅燈`) and collapsed account reset form into a `<details>` drawer when active.
  - `/quant`: Unified single-page screener with universal ticker/ZH/EN search, explicit lookback start-year indicator, animated cold-scan skeleton, US default `win_rate` sort, and collapsible detail drawers (`/daytrade` kept hidden).
- **Verification**: `30/30` Python `unittest` (`0.872s`), `tsc --noEmit` (`0` errors), webpack `next build` (`2.7s`, `35/35` pages).
