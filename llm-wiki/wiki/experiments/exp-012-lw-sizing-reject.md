# Experiment 012: Ledoit-Wolf Sizing, Dual-Engine & Policy Gate (Rejected Strategy Changes)

## Governance Rule (User Mandate, 2026-12-10)
- **Strict Promotion Gate**: Never deploy or swap a strategy rule change unless rigorous backtest performance (CAGR, Sharpe, Profit Factor, Statistical t-stat) demonstrably **beats** the current production strategy (`C0` `3×33%`).
- **Human-in-the-Loop Approval**: Present full side-by-side In-Sample + OOS + YTD numbers to the user first and wait for explicit approval before replacing live strategy logic.

## Tested Variants vs Baseline (`C0` `3×33%`, Uncapped Chandelier Trail)

### 1. US 2019–2023 Strictly In-Sample (`178` symbols, zero `>= 2024` peeking)
| Variant | Trades | Win Rate | PF | CAGR | MDD | Sharpe | t-stat |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Baseline `C0` (`3×33%`, fixed slot)** | `68` | `50.0%` | `2.19` | **`41.42%`** | `-21.25%` | **`1.39`** | **`+2.46`** |
| Quiet Pullback (`Vol<=1.3`, `Pit150`, `Sector>=60`) | `85` | `43.5%` | `1.49` | `21.26%` | `-34.33%` | `0.84` | `+1.40` |
| 20D High Breakout + `Hurst>=0.50` | `70` | `31.4%` | `0.82` | `-1.80%` | `-40.20%` | `0.02` | `-0.52` |
| `C0 + LW Marginal Corr+Vol Sizing` (`42%` target vol) | `70` | `50.0%` | **`2.29`** | `34.40%` | **`-18.12%`** | `1.38` | `+2.30` |

### 2. 2026 YTD Causal Replay (`2026-01-01 ~ 2026-12-10`)
| Market (Capital) | Baseline `C0` (`33%`) | `LW` Sizing (`42%` target vol) | Verdict |
| :--- | :--- | :--- | :--- |
| **TW (`100k NTD`, `22` trades)** | **`195,225` (`+95.23%`), Sharpe `1.75`, PF `2.65`, MDD `-36.33%`** | `165,880` (`+65.88%`), Sharpe `1.65`, PF `2.63`, MDD **`-30.46%`** | Baseline wins return & Sharpe |
| **US (`10k USD`, `24` trades)** | **`$15,210` (`+52.10%`), Sharpe `1.69`, PF `3.47`, MDD `-9.13%`** | `$13,816` (`+38.16%`), Sharpe `1.55`, PF `3.11`, MDD `-9.28%` | Baseline wins all metrics |

## Decision
- **Kept Baseline `C0` (`3×33%`) unchanged** in `paper_trader.py` and `replay.py` (reverted `LW` order-sizing downweight).
- **Retained Infrastructure-Only Upgrades**:
  - `compute_lw_portfolio_risk_metrics` (monitoring only, in [[exp-008-pit-chips-kelly-wf]])
  - `compute_trade_statistical_audit` (`t-stat`, deterministic Bootstrap 95% CI, Wilson LB, Binomial p-value, BH/Bonferroni FDR)
  - Automatic DST-aware post-close & intraday scheduler (`get_auto_schedule_info`, `run_scheduled_paper_tick`)
  - Daily snapshot buy/current price tracking & sub-second US live quote updates.

Related: [[index]], [[exp-009-wave-compound-c0]], [[exp-011-us-dual-market]], [[short-ou-reversion]].
