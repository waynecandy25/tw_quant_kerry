# Top Qualified Taiwan Equities (Run 002)

Source: `llm-wiki/raw/run_002_optimized.json` | Related: [[exp-002-ablation]], [[short-ou-reversion]], [[medium-pullback-trend]], [[long-structural-trend]], [[wilson-lower-bound]]

Ranked by Out-of-Sample (OOS) $\ge 50\%$ consistency and [[wilson-lower-bound]] (95% one-sided):

| Symbol | Best Horizon | Win Rate | OOS Win Rate | Wilson LB | Trades | Profit Factor | MDD |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `2454` | `short` | 100.0% | 100.0% | 80.26% | 11 | 999.0 | -4.06% |
| `3029` | `medium` | 100.0% | 100.0% | 64.88% | 5 | 999.0 | -12.72% |
| `2330` | `short` | 88.89% | 66.67% | 62.32% | 9 | 9.33 | -5.25% |
| `3661` | `short` | 100.0% | 100.0% | 59.65% | 4 | 999.0 | -3.62% |
| `2303` | `short` | 87.50% | 100.0% | 58.88% | 8 | 6.93 | -4.83% |
| `3491` | `short` | 87.50% | 75.00% | 58.88% | 8 | 1.85 | -15.32% |
| `8046` | `long` | 85.71% | 100.0% | 54.77% | 7 | 18.26 | -37.72% |

## Structural Observation
- Liquid semiconductor & networking leaders (`2454`, `2330`, `3661`, `2303`) exhibit strong short-term mean reversion around rising `EMA_20`/`EMA_60` drifts, making [[short-ou-reversion]] extraordinarily clean (`MDD < 6%`).
- High-beta cyclical/substrate names (`8046`) require [[long-structural-trend]]'s wide `3.2 ATR` buffer and [[breakeven-ratchet]] rather than tight short stops.
