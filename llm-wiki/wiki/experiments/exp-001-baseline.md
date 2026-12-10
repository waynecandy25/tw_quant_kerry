# Experiment 001: Baseline Multi-Horizon Universe Screen

- **Raw Source**: `llm-wiki/raw/run_001_baseline.json`
- **Universe**: Top 40 liquid TWSE/TPEx 4-digit stocks (3 years, T+1 Open fills, `0.3%` tax, $\pm 10\%$ limit locks)
- **Related**: [[short-ou-reversion]], [[medium-pullback-trend]], [[long-structural-trend]], [[exp-002-ablation]]

## Results Summary
- `long`: Win Rate `52.59%`, OOS `63.36%`, Wilson LB `48.18%`, PF `2.87` (**passed all 4 gates**).
- `short`: Win Rate `58.79%`, OOS `62.88%`, Wilson LB `54.50%`, PF `1.11` (**failed PF $\ge 1.25$ gate** due to early `EMA_10` exits capping wins).
- `medium`: Win Rate `47.84%`, OOS `53.12%`, Wilson LB `44.38%`, PF `1.62` (**failed 50% Win Rate gate** due to over-triggering `556` noisy pullback entries).
- **Portfolio (static equal-weight Top 10)**: CAGR `21.08%`, Win Rate `78.63%`, PF `4.07`, MDD `-10.19%`, **Capital Utilization `13.6%`**.

## Key Diagnoses Feeding [[exp-002-ablation]]
1. Static equal-weight portfolio leaves `86.4%` capital idle $\rightarrow$ replace with active 5-slot allocator.
2. `short` needs efficiency filter (`ER_20 >= 0.20`), tighter stop (`2.0 ATR`), and min `+0.8%` reversion profit gate to raise PF.
3. `medium` needs short-term pullback timing (`Z_5 <= -0.35 | RSI_3 <= 45`) and earlier `1.0 ATR` ratchet.
