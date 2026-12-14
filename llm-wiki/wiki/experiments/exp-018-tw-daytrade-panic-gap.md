# EXP-018: Taiwan Long-Only Intraday Day-Trading Discovery (`Panic Gap Mean-Reversion`, `/daytrade`)

**Status**: `DEPLOYED ISOLATED PAGE /daytrade` (zero modification to existing swing/dual-engine strategies)  
**Constraints**: `100%` Long-Only (`禁止放空`), flat before close (`0` overnight hold), conservative Taiwan day-trade costs (`0.15%` halved tax + `2 × 0.0399%` `2.8折` broker fee + `10bps/side` slippage = **`0.43%` round-trip**; or **`0.33%`** at `5bps/side` call auction).

## 1. Empirical Microstructure Reality (352,156 Stock-Days + 3y `60m` + 60d `5m`)

- **Overnight vs Intraday Decomposition (`2020–2026`, `200` liquid TW equities)**:
  - Unconditional Overnight (`Close -> Next Open`): **`+0.293%` Gross** (`61.0%` WR).
  - Unconditional Intraday (`Open -> Close`): **`-0.151%` Gross** (`-0.581%` Net43, `42.0%` WR).
  - Strong Gap-Up Chase (`+2% ~ +5%` & `PC > EMA20`): **`-0.366%` Gross** (`-0.796%` Net43).
- **15 Rejected Naive Intraday Methods (`2024–2026` `60m` & `60d` `5m`)**:
  - `ORB_1H` (`-42.3%`, WR `30.4%`, PF `0.36`), `GAP_GO` (`-52.2%`, WR `31.7%`), `DIP_RECLAIM_10am` (`-73.6%`), `5m_ORB15_VWAP` (`-15.5%`), `5m_VWAP_RECLAIM_DIP` (`-32.1%`), `5m_GAP_PULLBACK_VWAP` (`-21.4%`).

## 2. Surviving Long-Only Edge: Panic Gap Mean-Reversion (`Gap <= -4.0% & Close_{t-1} > SMA60`)

- **Market Logic**: Overnight ADR/margin-call panic forces opening auction (`09:00`) below fair value on structurally healthy uptrend leaders (`Close_{t-1} > SMA_60`); liquidity providers absorb the forced discount into `13:25` close.
- **Anti-Dividend Artifact Proof (`Raw 60m`, `2024–2026`)**:
  - Daily vs Raw `60m` gap median discrepancy: **`0.196%`** across `2,683` gaps `<= -3%` (`95%` within `1%`).
  - Raw `60m` (`Gap <= -4.0% & > SMA60`): **`+1.150%` Gross** (`N=825`, WR `54.5%`, `Net43 +0.720%`); excluding `Jun–Aug` dividend season (`N=584`): **`+1.264%` Gross** (WR `56.8%`, `OOS +1.395%`).
- **Execution Sensitivity (`5m` High-Res, `2026-09-15 ~ 2026-12-11`)**:
  - Alpha is concentrated at the **`09:00` opening auction** (`+0.495%` Gross) and decays by `32bps` by `09:05` (`+0.175%`). Execution requires `08:30–08:59` pre-open limit-order ambush (`<= -4.0%`), NOT chasing after `09:05`.
- **Deployed 7-Year Chronological Portfolio (`/api/daytrade/analyze`, `Max 3 Slots`, `43bp` conservative friction)**:
  - **Baseline (`-Gap` rank)**: `+433.0%` (`$1M -> $5.33M`, `27.0% CAGR`, `1.27` Sharpe, `-25.7%` MDD, `906` trades, `50.2%` WR, `1.28` PF).
  - **Promoted Quant Upgrade (`Q7_QuantZScore_Rank`: `-Z_Gap*20 + ER20*30 + Insti5D>0*10 + RSI2<=25*8`)**: **`+515.9%` total** (**`29.7%` CAGR**, **`1.39` Sharpe**, **`-21.8%` MDD**, `906` trades, **`50.7%` WR**, **`1.35` PF**, `IS WR 53.0%` / `OOS PF 1.32`), plus optional **`Z_Gap <= -1.2 / -1.5 ATR`** volatility-normalized modes (`Sharpe 1.52–1.59`, `MDD -8.0% to -13.7%`, **`OOS WR 51.8%–53.3%`, `OOS PF 1.48–1.91`**).
