# Taiwan Market Microstructure Invariants

Related: [[winrate-vs-payoff-duality]], [[short-ou-reversion]], [[medium-pullback-trend]], [[long-structural-trend]]

## 1. Fixed Friction Floor
- **Buy commission**: `0.1425% × fee_discount` (typically `0.28` $\rightarrow$ `0.0399%`).
- **Sell commission + Securities Transaction Tax**: `0.1425% × fee_discount + 0.30%` ($\approx 0.3399\%$).
- **Total round-trip cost (with 5 bps/side slippage)**: $\approx 0.48\%$.
- **Implication**: Any trade closed with gross return $< 0.5\%$ is a net loss. High-frequency noise scalping gets destroyed by the `0.30%` tax unless expected gross payoff comfortably clears `1.0%–2.0%+`.

## 2. ±10% Daily Price Limit Locks
- Stocks hitting **limit-up (`+10%`, `Open == High == Low`)** cannot be entered at next-day open; backtests assuming fills on locked limit-up bars create phantom alpha.
- Stocks hitting **limit-down (`-10%`, `Open == Low == High`)** cannot exit at stop price; exit must defer to the next tradable bar, creating gap-down tail losses.

## 3. Causal Execution Rule
- Signals generated from day $T$ close (`Close`, `Volume`, `ATR`, `Hurst`) execute strictly at **day $T+1$ `Open`**.
- Adjusted prices (`auto_adjust=True` / FinMind `TaiwanStockPriceAdj`) are mandatory so ex-dividend drops never trigger false stop-losses.
