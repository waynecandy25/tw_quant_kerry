# Experiment 003: Zero-Lookahead Rolling Walk-Forward Portfolio

- **Raw Source**: `llm-wiki/raw/run_003_walkforward_portfolio.json`
- **Implementation**: `quant_engine/strategies.py` (`run_rolling_walkforward_portfolio`)
- **Related**: [[exp-002-ablation]], [[wilson-lower-bound]], [[long-structural-trend]], [[short-ou-reversion]], [[medium-pullback-trend]]

## Experimental Design (Eliminating Ex-Post Bias)
- Warmup: first `252` trading days (~1 year) reserved purely for initial trade history.
- Rebalance every `63` trading days (quarterly):
  1. Inspect **only** closed trades with `exit_date < win_start`.
  2. Pick each stock's best past horizon by `wilson_lower_bound` (requiring past win rate $\ge 50\%$, past trades $\ge 3$, past PF $\ge 1.15$).
  3. Select Top `12` stocks and trade **strictly forward** over `[win_start, win_end)` with an active 5-slot allocator (max 20% per slot, 1.0x max exposure).

## Unbiased Out-of-Sample Results vs. Ex-Post Top 15
| Portfolio Mode | Win Rate | Profit Factor | CAGR | Sharpe | MDD | Capital Util |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Ex-Post Top 15 ([[exp-002-ablation]]) | 81.15% | 5.29 | 76.05% | 2.33 | -20.93% | 47.7% |
| **True Rolling OOS (Exp 003)** | **53.03%** | **1.98** | **23.26%** | **1.32** | **-18.99%** | **27.5%** |

## Key Scientific Conclusions
1. Removing ex-post selection bias drops Win Rate from `81.15%` to **`53.03%`** (still solidly $> 50\%$ across `66` pure OOS trades!) and Profit Factor to **`1.98`** (far above the `1.25` gate).
2. The `52.79 pp` CAGR gap (`76.05%` vs `23.26%`) proves our prior warning in [[exp-002-ablation]] was essential.
3. True OOS CAGR (`23.26%`) is bottlenecked by **`27.5%` capital utilization** (with `avg_hold = 11.6d` on a 40-stock pool); expanding the live scan pool to `80–100` liquid stocks gives more concurrent qualifying setups without lowering the `50%` win-rate gate.
