# Win-Rate vs. Payoff Ratio Duality

Related: [[taiwan-microstructure]], [[breakeven-ratchet]], [[wilson-lower-bound]]

## Mathematical Decomposition

Expected return per trade:
$$E[R] = p \cdot \bar{W} - (1 - p) \cdot \bar{L} - c$$
where $p$ is win rate, $\bar{W}$ average win, $\bar{L}$ average loss, and $c \approx 0.48\%$ is round-trip friction in [[taiwan-microstructure]].

## Regime Geometry Comparison
1. **Pure Trend Breakout (Right-Skewed)**:
   - Chases multi-week highs with tight Chandelier trailing stops.
   - Structural win rate $p \approx 35\%\text{–}45\%$; relies on $b = \bar{W}/\bar{L} \ge 2.5$.
   - Violates a hard $p \ge 50\%$ target unless stops are widened or entries are timed on pullbacks.
2. **Drift-Aligned Ornstein-Uhlenbeck Pullback (High-Win-Rate Core)**:
   - Require slow drift $\mu > 0$ ($C > \text{EMA}_{20} > \text{EMA}_{60}$ or $\text{SMA}_{120}$ slope $> 0$).
   - Enter only on short-term negative excursion ($Z_5 \le -0.75$ or $\text{RSI}_3 \le 35$) + buyer absorption (`Stabilized`).
   - Exit on mean-reversion (`EMA_10`) or asymmetric ATR target, protected by [[breakeven-ratchet]].
   - Shifts $p$ structurally above $50\%$ while keeping $b \approx 1.0\text{–}1.5$ so Profit Factor stays $> 1.25$.
