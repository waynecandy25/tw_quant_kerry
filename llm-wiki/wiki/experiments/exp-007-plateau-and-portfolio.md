# Experiment 007 — Parameter Plateau Verification & Concurrent Portfolio Execution Truth (Trials #12–#13)

Related: [[index]], [[exp-006-all100-hot-sector]], [[exp-004-sealed-oos]], [[short-ou-reversion]], [[taiwan-microstructure]]
Raw Artifacts: `llm-wiki/raw/run_008_plateau_portfolio_is.json` (**Trial #12**), `llm-wiki/raw/run_009_portfolio_truth_is.json` (**Trial #13**)

## 1. 3×3×3 Parameter Plateau Audit (`2019–2023` IS, 98 Stocks, Conservative `0.771%` Costs)
Sweeping `Sector_Rank` $\{0.60, 0.65, 0.70\}$ × `ATR%` $\{2.0\%, 2.2\%, 2.4\%\}$ × `Breadth` $\{0.50, 0.55, 0.60\}$ across all `27` neighborhood grid cells:
- **Plateau Pass Rate (`WR >= 65% & PF >= 1.25`)**: **`27 / 27` (`100.0%`)**
- **Plateau Mean**: $n = 275.6$, **WR `68.27%`**, **PF `1.373`** (min `1.272`, max `1.520`), Avg Net `+0.69%`.
- **Verdict**: Zero brittle cliff; the signal logic occupies a smooth, broad positive plateau.

## 2. Concurrent 5-Slot Portfolio Execution Truth (Uncovering Two Real-World Effects)
Note on Trial #12 (`run_008`): initial concurrent loop contained a same-bar OHLC ordering bug (updating `max_high` before testing `low <= trail_stop` plus a tight `1.2 ATR` trail), producing artificial `PF 0.74`. After isolating and fixing the intra-bar bug in Trial #13 (`run_009`), we discovered two genuine structural truths:

1. **Intraday Noise Stop vs. Close-Confirmed Stop + `-3.0 ATR` Catastrophe Guard**:
   - Pure intraday low hard-stops (`intraday_no_12`) get wicked out by intraday shakeouts: `PF` drops from `1.25` to **`1.05`**, CAGR drops from `+6.53%` to **`+1.56%`**.
   - **Solution (`Close + 3ATR Catastrophe`)**: evaluate normal `2.0 ATR` stops and breakeven ratchets on daily **Close** (`T+1 Open` execution), while maintaining a hard intraday **`-3.0 ATR` catastrophe stop** against sudden black-swan crashes.
2. **Sector Clustering Cap (`max 2 / sector`) + Inverse-ATR Risk Parity (`Inv-ATR`, 0.8% risk target clamped `10%–25%`)**:
   - `1. Close-T1 | Cap 5 | Equal (Uncapped)`: `n=246`, WR `66.67%`, PF `1.20`, CAGR `+5.51%`, Sharpe `0.49`, MDD `-20.41%`
   - `2. Close-T1 | Cap 2 | Equal`: `n=234`, WR **`67.09%`**, PF **`1.25`**, CAGR **`+6.53%`**, Sharpe **`0.58`**, MDD `-19.61%`
   - **`4. Close + 3ATR Catastrophe | Cap 2 | Inv-ATR`**: `n=234`, WR **`67.09%`**, Wilson LB **`61.87%`**, PF **`1.24`**, CAGR **`+5.54%`**, Sharpe **`0.56`**, **MDD `-16.15%`** (reduces max drawdown by 21% vs uncapped equal-weight), **2022 Bear `+0.55%` / MDD `-3.73%`**.

## 3. Production Changes Applied to `paper_trader.py` & `/paper-trade`
1. Removed the self-contradictory Galton small-sample individual-WR hard-rejection (`if n_tr >= 3 and wr < 50.0: continue`), replacing ranking with pure causal structural score (`Sector_Rank`, `-Z_5`, `Efficiency_20`, `Ret60_Rank`).
2. Enforced `max_per_sector = 2` across live positions and `buy_watchlist`.
3. Switched position sizing from equal-weight to `Inv-ATR` risk parity (`clip(0.008 / ATR_Pct, 0.10, 0.25)`).
4. Switched normal exit evaluation to daily Close (`eval_price`) while keeping intraday `-3.0 ATR` `catastrophe_stop` protection (`CATASTROPHE_STOP_3ATR`).
5. Fixed `/paper-trade` empty-list UX to distinguish market-breadth lock (`< 40%`) from zero structural signals and added an under-500k odd-lot warning.
