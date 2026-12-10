# Experiment 002: Controlled Ablation (v2 Strategy & Active Slot Allocator)

- **Raw Source**: `llm-wiki/raw/run_002_optimized.json`
- **Control**: Exact same 40 cached Taiwan stocks from [[exp-001-baseline]]
- **Related**: [[short-ou-reversion]], [[medium-pullback-trend]], [[long-structural-trend]], [[top-qualified-tw]]

## Ablation Results (v1 $\rightarrow$ v2)
- **`short`**:
  - Win Rate: `58.79%` $\rightarrow$ **`66.98%`** (+8.19 pp)
  - OOS Win Rate: `62.88%` $\rightarrow$ **`68.24%`** (+5.36 pp)
  - Wilson 95% LB: `54.50%` $\rightarrow$ **`61.52%`**
  - Profit Factor: `1.11` $\rightarrow$ **`1.19`** (improved, still slightly below `1.25` universe gate)
- **`medium`**:
  - Win Rate: `47.84%` $\rightarrow$ **`50.16%`** (+2.32 pp, **crossed 50%**)
  - OOS Win Rate: `53.12%` $\rightarrow$ **`59.52%`** (+6.40 pp)
  - Profit Factor: `1.62` $\rightarrow$ **`1.73`**
  - Noise reduction: `556` $\rightarrow$ `321` trades (-42.3% whipsaws)
- **`long`**: Unchanged at **`52.59%`** Win Rate, **`63.36%`** OOS, **`2.87`** PF (`VERIFIED`).
- **Active 5-Slot Portfolio (Top 15 Qualified Stocks)**:
  - Capital Utilization: `13.6%` $\rightarrow$ **`47.7%`**
  - Win Rate: `78.63%` $\rightarrow$ **`81.15%`**, Profit Factor: `4.07` $\rightarrow$ **`5.29`**
  - CAGR: `21.08%` $\rightarrow$ **`76.05%`**, Sharpe: `1.84` $\rightarrow$ **`2.33`**, Calmar: `2.07` $\rightarrow$ **`3.63`**, MDD: **`-20.93%`**.

## Critical Scientific Caveat (Anti-Self-Deception)
- `portfolio_metrics` selects the Top 15 qualified stocks *ex post* across the 3-year window. Real-time trading only knows rolling past qualification; therefore **true forward OOS CAGR will be lower than `76.05%`**. Next optimization priority: implement rolling walk-forward stock selection (`exp-003`) to measure un-biased portfolio CAGR.
