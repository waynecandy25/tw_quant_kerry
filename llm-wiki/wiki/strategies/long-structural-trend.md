# Strategy: Long-Term Structural Trend with Ratchet (`long`)

- **Status**: `BULL-ONLY / DEMOTED` (Passed 3y 2023–2026 bull screen `52.59%` WR, but failed 2019–2023 full-cycle audit at **`33.53%` WR** and `8.7%` WR in 2022 bear; Sealed OOS 2024–2026 = **`48.71%` WR, PF `2.92`** — classic low-winrate right-skewed trend system, NOT $\ge 50\%$ win-rate all-weather).
- **Implementation**: `quant_engine/strategies.py` (`HORIZON_SPECS["long"]`, `Sig_long`)
- **Related**: [[taiwan-microstructure]], [[breakeven-ratchet]], [[wilson-lower-bound]], [[exp-001-baseline]], [[exp-002-ablation]], [[exp-004-sealed-oos]]

## Mathematical Specification
- **Entry (T close $\rightarrow$ T+1 Open)**:
  1. Structural bull regime: $C > \text{SMA}_{120}$ and $\text{EMA}_{60} > \text{SMA}_{120}$
  2. Fractal persistence: DFA-1 Hurst $\ge 0.52$
  3. Non-overbought entry: $C > \text{EMA}_{20}$ and $\text{RSI}_3 \le 60$
- **Exit**:
  - Wide initial structural stop: $3.2 \times \text{ATR}$
  - [[breakeven-ratchet]] trigger: $+1.5 \times \text{ATR}$ (locks profit above `0.48%` round-trip friction)
  - Chandelier trail: $3.0 \times \text{ATR}$ (uncapped right tail), time stop `75` days

## Empirical Track Record (40 Liquid TW Stocks, 3y)
| Run | Trades | Win Rate | OOS Win Rate | Wilson LB | Profit Factor | Avg Hold |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| [[exp-001-baseline]] | 348 | 52.59% | 63.36% | 48.18% | 2.87 | 29.7d |
| [[exp-002-ablation]] | 348 | 52.59% | 63.36% | 48.18% | 2.87 | 29.7d |

## Why It Works in Taiwan Equities
- Wide `3.2 ATR` initial stop avoids intraday noise shakeouts while [[breakeven-ratchet]] prevents winners from reverting below fees + `0.3%` tax, capturing institutional multi-month trends (`avg_hold = 29.7d`).
