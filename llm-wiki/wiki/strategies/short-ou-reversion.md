# Strategy: Short-Term OU Mean Reversion (`short`)

- **Status**: `CONDITIONAL` (Passes Win Rate `66.98%`, OOS `68.24%`, Wilson LB `61.52%`; misses universe-wide PF gate `1.19 < 1.25` unless filtered by stock)
- **Implementation**: `quant_engine/strategies.py` (`HORIZON_SPECS["short"]`, `Sig_short`)
- **Related**: [[winrate-vs-payoff-duality]], [[taiwan-microstructure]], [[breakeven-ratchet]], [[exp-001-baseline]], [[exp-002-ablation]], [[exp-006-all100-hot-sector]], [[exp-007-plateau-and-portfolio]], [[exp-008-pit-chips-kelly-wf]]

## Mathematical Specification
- **Entry (T close $\rightarrow$ T+1 Open)**:
  1. Slow drift positive: $C > \text{EMA}_{20} > \text{EMA}_{60}$
  2. Path efficiency filter (added in v2): $\text{ER}_{20} \ge 0.20$
  3. **Causal PIT Top-100 + Hot-Sector + Volatility + Trust Accumulation + Bear-Leader Guard (Trials #10–#15 / [[exp-008-pit-chips-kelly-wf]])**: dynamic Point-in-Time 20d turnover rank $\le 100$ (`Pit_Top100`), TWSE/TPEx industry-group 20d/60d momentum percentile $\ge 65\%$ (`Sector_Rank >= 0.65`), $\text{ATR}_{14} / C \ge 2.2\%$, and 20-day Investment Trust net accumulation (`Trust_20D_Ratio > 0`); when market breadth drops below `55%`, additionally require `Ret60_Rank >= 0.65 & Vol_Surge >= 1.15`.
  4. Short-term OU oversold: $Z_5 \le -0.75 \;\lor\; \text{RSI}_3 \le 35$
  5. Buyer absorption: `Stabilized` ($C \ge O$ or close in upper $45\%$ of bar range)
- **Exit**:
  - Stop-loss: $2.0 \times \text{ATR}$ (`2.4` in v1)
  - [[breakeven-ratchet]] trigger: $+0.9 \times \text{ATR}$
  - Profit target: $+1.9 \times \text{ATR}$ OR mean reversion $C \ge \text{EMA}_{10}$ with $C \ge 1.008 \cdot P_{\text{entry}}$ (hold $\ge 2$d)
  - Time stop: `10` trading days

## Empirical Track Record (40 Liquid TW Stocks, 3y)
| Run | Trades | Win Rate | OOS Win Rate | Wilson LB | Profit Factor | Avg Hold |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| [[exp-001-baseline]] | 364 | 58.79% | 62.88% | 54.50% | 1.11 | 3.6d |
| [[exp-002-ablation]] | 215 | **66.98%** | **68.24%** | **61.52%** | **1.19** | 4.3d |

## Open Optimization Hypothesis
- Universe-wide PF `1.19` implies `short` still suffers occasional gap-through stop losses on lower-beta stocks; restricting `short` to high-liquidity semi/AI leaders (e.g. `2454`, `2383`, `3081` in [[top-qualified-tw]]) yields PF $> 3.0$.
