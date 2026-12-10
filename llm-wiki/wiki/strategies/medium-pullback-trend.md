# Strategy: Medium-Term Pullback Trend (`medium`)

- **Status**: `CONDITIONAL` (Passes Win Rate `50.16%`, OOS `59.52%`, PF `1.73`; Wilson LB `45.58%` slightly under `48%` gate)
- **Implementation**: `quant_engine/strategies.py` (`HORIZON_SPECS["medium"]`, `Sig_medium`)
- **Related**: [[winrate-vs-payoff-duality]], [[breakeven-ratchet]], [[wilson-lower-bound]], [[exp-001-baseline]], [[exp-002-ablation]]

## Mathematical Specification
- **Entry (T close $\rightarrow$ T+1 Open)**:
  1. $\text{EMA}_{20} > \text{EMA}_{60}$ and $\text{SMA}_{120}$ rising (`SMA_120_Slope > 0`)
  2. Persistence: DFA-1 Hurst $\ge 0.48$
  3. Pullback into $\text{EMA}_{20}$ value zone (`Low <= 1.018 * EMA_20` & `Close >= 0.98 * EMA_20`)
  4. Timing filter (added in v2): $Z_5 \le -0.35 \;\lor\; \text{RSI}_3 \le 45$ + `Stabilized`
- **Exit**:
  - Stop / Chandelier trail: $2.5 \times \text{ATR}$ (`2.6` in v1)
  - [[breakeven-ratchet]] trigger: $+1.0 \times \text{ATR}$ (`1.2` in v1)
  - Profit target: $+3.2 \times \text{ATR}$ or time stop `28` days

## Empirical Track Record (40 Liquid TW Stocks, 3y)
| Run | Trades | Win Rate | OOS Win Rate | Wilson LB | Profit Factor | Avg Hold |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| [[exp-001-baseline]] | 556 | 47.84% | 53.12% | 44.38% | 1.62 | 13.3d |
| [[exp-002-ablation]] | 321 | **50.16%** | **59.52%** | **45.58%** | **1.73** | 12.6d |
