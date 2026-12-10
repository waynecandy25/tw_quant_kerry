# Wilson Score 95% Lower Bound (Anti-Fluke Screening)

Related: [[winrate-vs-payoff-duality]], [[short-ou-reversion]], [[medium-pullback-trend]], [[long-structural-trend]]

## Why Raw Win Rate Lies in Universe Screening
Screening $M \ge 40$ stocks across 3 horizons tests $3M$ hypotheses simultaneously (multiple comparisons trap). A stock with $2/2$ winning trades shows $100\%$ raw win rate, yet its true probability $p$ could easily be $0.40$.

## Formula
For $k$ winning trades out of $n$ total trades and one-sided $z = 1.645$ (~95% confidence):
$$p_{\text{LB}} = \frac{\hat{p} + \frac{z^2}{2n} - z\sqrt{\frac{\hat{p}(1-\hat{p})}{n} + \frac{z^2}{4n^2}}}{1 + \frac{z^2}{n}}, \quad \hat{p} = \frac{k}{n}$$

- $2/2 \rightarrow p_{\text{LB}} = 42.5\%$ (rejected by `wilson_lb >= 48%` gate).
- $16/25 \ (64\%) \rightarrow p_{\text{LB}} = 47.6\%$.
- $22/32 \ (68.8\%) \rightarrow p_{\text{LB}} = 54.1\%$ (high statistical confidence).
