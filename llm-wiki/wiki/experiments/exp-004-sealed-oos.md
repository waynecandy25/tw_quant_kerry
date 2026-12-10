# Experiment 004: Strict In-Sample (2019–2023) & One-Shot Sealed OOS (2024–2026)

- **Raw Sources**:
  - `llm-wiki/raw/trial_registry.json` (Cumulative Trial Counter: **8 total trials**)
  - `llm-wiki/raw/trial_007_is_2019_2023_short_only_v4.json` (Frozen In-Sample + 2020/2022 Bad Weather)
  - `llm-wiki/raw/sealed_oos_lock.json` (**ONE-SHOT Sealed OOS**, `config_hash = ffbea5bc6cf6`, locked permanently)
- **Conservative Costs**: `0.1425% × 0.60` buy + `0.30%` tax + `15 bps`/side slippage & spread ($\approx 0.771\%$ round-trip).
- **Related**: [[taiwan-microstructure]], [[short-ou-reversion]], [[medium-pullback-trend]], [[long-structural-trend]], [[exp-003-walkforward]]

## 1. Cumulative Trial Audit (Anti-Cherry-Picking)
1. `run_001_baseline` (3y exploratory)
2. `run_002_optimized` (3y ablation v2)
3. `run_003_walkforward` (3y rolling OOS)
4. `is_2019_2023_conservative` (IS 2019–2023 first 0.77% cost check)
5. `is_2019_2023_breadth_logic_v2` (added causal `Market_Breadth >= 40%` + `+1.6%` friction cover)
6. `is_2019_2023_macro_riskoff_v3` (added macro risk-off exit for medium/long)
7. `is_2019_2023_short_only_v4` (frozen IS portfolio restricted to validated `short` horizon)
8. **`sealed_oos_2024_present`** (**ONE-SHOT Sealed OOS on 2024–2026, NEVER re-tuned after execution**)

## 2. Frozen In-Sample (`2019–2023`) vs. Bad Weather vs. Sealed OOS (`2024–2026`)
| Horizon | IS 2019–2023 (`n=39`) | 2020 COVID | 2022 Bear | **Sealed OOS 2024–2026 (`n=40`)** | Binomial p (OOS) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`short` (OU 回歸)** | **66.54% WR**, PF 1.27 (`n=254`) | 58.82%, PF 1.50 | 61.11%, PF 0.78 | **64.61% WR**, PF **1.19** (`n=178`) | **0.00006** |
| `medium` (回踩續攻) | 40.46% WR, PF 1.29 (`n=351`) | 72.73%, PF 21.37 | 8.00%, PF 0.10 | 49.63% WR, PF 1.79 (`n=270`) | 0.572 |
| `long` (結構棘輪) | 33.53% WR, PF 1.19 (`n=334`) | 21.43%, PF 0.46 | 8.70%, PF 0.05 | 48.71% WR, PF 2.92 (`n=271`) | 0.686 |

## 3. Crucial Finding: Galton Regression to the Mean on Stock-Level Picking
- On **Sealed OOS `2024–2026`**, trading the broad `short` universe uniformly achieved **`64.61%` Win Rate ($n=178, p=0.00006$)** and **`1.19` Profit Factor** even under `0.77%` conservative costs.
- Conversely, the ticker-picking `oos_walkforward_portfolio` (picking Top 20 past high-WR tickers quarterly based on small per-stock counts) degraded to **`56.47%` WR, PF `0.91`, CAGR `-3.2%`**.
- **Lesson**: Individual stock past win-rate ranking over 4–10 trades suffers severe Galton mean-reversion. The genuine statistical edge lives in the **broad market-breadth-filtered `short` OU setup itself** (`66.54%` IS $\rightarrow$ `64.61%` Sealed OOS), NOT in chasing yesterday's lucky top-ranked tickers.
