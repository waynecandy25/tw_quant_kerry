# Experiment 008 — Point-in-Time Dynamic Top-100, FinMind Institutional Chips & Ledoit-Wolf Walk-Forward (Trials #14–#15)

Related: [[index]], [[exp-007-plateau-and-portfolio]], [[short-ou-reversion]], [[taiwan-microstructure]], [[wilson-lower-bound]]
Raw Artifacts: `llm-wiki/raw/run_010_pit_chips_kelly_wf.json` (**Trial #14**), `llm-wiki/raw/run_011_trust20_lw_rp_wf.json` (**Trial #15**), `llm-wiki/raw/forward_oos_lock.json`

## 1. Scope & Honest Boundaries on the 4 Hard Limits
1. **Point-in-Time (PIT) Liquidity Filter (Active Stocks)**: Expanded active pool to `220` Taiwan equities (`209` valid `2019–2023`), dynamically ranking daily 20-day turnover strictly $\le t$ (`Pit_Top100`). *Honest caveat*: free data still lacks delisted equities, so PIT eliminates forward liquidity lookahead among survivors rather than delisting bias.
2. **Real Institutional Chip Flows (`209/209` FinMind 7y + TWSE `T86` + TPEx `3insti`)**: Replaced zero-filled chip columns with real Foreign, Investment Trust (`投信`), and Dealer net flows.
3. **Rolling Walk-Forward (`2020–2023`) + Blind Forward Lock (`2026-12-09+`)**: Because `2024–2026` was consumed once in Trial #8, new upgrades were tested strictly on rolling `2020–2023` Walk-Forward OOS and hashed into `forward_oos_lock.json` for prospective blind evaluation.
4. **Statistical Optimization & Orthogonal Dual-Engine Trials**: Tested online L2 Logistic $\hat{p}$, Ledoit-Wolf shrinkage covariance (`Half-Kelly` / correlation-penalized sizing), and two complementary Engine B designs.

## 2. Empirical Results (`2020–2023` Rolling Walk-Forward, Conservative `0.771%` Costs, Cap 2/Sector, Close + `-3ATR` Stop)

| Variant | Trades ($n$) | WR | Wilson LB | PF | CAGR | Sharpe | MDD | Avg Exp | 2022 Bear | Verdict |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `T1. PIT Top-100 Engine A Only (Inv-ATR)` | 225 | 72.44% | 67.30% | 1.44 | +9.56% | 0.85 | -10.89% | 21.8% | +6.07% | `BASELINE_WF` |
| **`T2. PIT Top-100 + Trust_20D > 0 (Inv-ATR)`** | **183** | **73.77%** | **68.10%** | **1.73** | **+11.07%** | **1.09** | **-5.63%** | 17.6% | **+4.13%** | **`PROMOTED`** |
| `T3. PIT Top-100 + NoTrustDump (Inv-ATR)` | 198 | 72.73% | 67.24% | 1.56 | +10.07% | 0.95 | -6.04% | 18.5% | +3.03% | `GOOD` |
| `T4. PIT Top-100 + Trust_20D>0 + LW-CorrRisk` | 183 | 73.77% | 68.10% | 1.61 | +11.10% | 0.94 | -7.60% | 19.5% | +3.94% | `RISK_MONITOR` |
| `W3. PIT + Insti_5D > 0 (Foreign+Trust)` | 190 | 72.11% | 66.47% | 1.47 | +8.08% | 0.80 | -8.58% | 19.1% | +3.69% | `INFERIOR_TO_T2` |
| `W4. Engine A + L2 Logistic + LW Half-Kelly` | 227 | 71.37% | 66.20% | 1.33 | +10.83% | 0.67 | -16.26% | 28.8% | +9.27% | `REJECTED` ($\mu$ overfit) |
| `W5. Dual-Engine A + Bull Breakout B` | 241 (`B=170`) | 52.70% | 47.41% | 1.37 | +14.93% | 0.66 | -21.93% | 60.9% | -9.86% | `REJECTED` (WR crash) |
| `T7. Dual-OU A + Medium Pullback B` | 315 (`B=176`) | 68.89% | 64.45% | 1.23 | +11.48% | 0.53 | -19.99% | 37.4% | -4.61% | `REJECTED` (MDD 3.5×) |

## 3. Causal Discoveries & Production Integration
1. **Why Domestic Investment Trust (`Trust_20D > 0`) beats Foreign+Trust (`Insti_5D > 0`)**: Domestic mutual funds (`投信`) run persistent 20-day accumulation campaigns (`投信認養`) and defend pullbacks on hot-sector names; foreign flows often supply short-term counter-liquidity during pullbacks. Requiring `Trust_20D_Ratio > 0` raised Walk-Forward WR to **`73.77%`**, PF to **`1.73`**, Sharpe to **`1.09`**, and halved MDD (`-10.89% -> -5.63%`)!
2. **Why Both Breakout Engine B & Dual-OU Engine B Were Rejected**: Lifting capital exposure via looser trend breakouts (`W5`) or shallower medium pullbacks (`T7`) increased CAGR slightly (`+11.07% -> +11.48% / +14.93%`) at the cost of tripling MDD (`-5.63% -> -21.93%`) and turning 2022 bear market negative (`-4.61% / -9.86%`).
3. **Production Deployment**: `PIT Top-100` (`compute_pit_top100_mask`), `Trust_20D > 0` (`require_trust_acc`), TWSE `T86` + TPEx `3insti` live daily flows, Ledoit-Wolf shrinkage risk diagnostics (`compute_lw_portfolio_risk_metrics`), and `forward_oos_lock.json` are now live in `paper_trader.py`, `strategies.py`, and `/paper-trade`.
