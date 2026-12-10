# Breakeven Ratchet Invariant

Related: [[taiwan-microstructure]], [[winrate-vs-payoff-duality]]

## Mechanism
Once an open position reaches unrealized profit $\ge \theta_{\text{ratchet}} \times \text{ATR}_{\text{entry}}$:
$$\text{stop}_{\text{new}} = \max\Big(\text{stop}_{\text{old}},\; P_{\text{entry}} \cdot (1 + f_{\text{buy}} + f_{\text{sell}} + 0.002)\Big)$$

## Why It Lifts True Win Rate
- Any trade that achieves a favorable excursion of $\theta_{\text{ratchet}} \times \text{ATR}$ is mathematically prevented from closing below round-trip transaction costs (barring an unfillable limit-down gap in [[taiwan-microstructure]]).
- Crucially, unlike a tight take-profit cap, the ratchet **leaves the right tail uncapped** when combined with a trailing Chandelier stop (`medium` / `long` horizons).
