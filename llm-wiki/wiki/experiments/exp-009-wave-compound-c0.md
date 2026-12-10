# Experiment 009 — Uncapped Wave Compounding `C0` (`3×33%` Regime Chandelier Trail) vs. Capped Defensive `V0` (Trial #16)

Related: [[index]], [[exp-008-pit-chips-kelly-wf]], [[winrate-vs-payoff-duality]], [[short-ou-reversion]], [[taiwan-microstructure]]
Raw Artifact: `llm-wiki/raw/run_012_wave_rider_is.json` (**Trial #16**)

## 1. Root-Cause Diagnosis of Low Return in `V0` (`+5.91%` in 2026)
1. **Right-Tail Truncation (`EMA10_REVERT` & `+2.0 ATR`)**: Winning trades were cut after 2–4 days at `+2% to +9%`, while gap-down tail losses (`-23% to -27%`) remained uncapped.
2. **Low Capital Utilization (`18.9%`)**: `Inv-ATR 0.8%` sized each position at `10%–18%` across 5 slots, leaving `81%` of capital idle in cash.

## 2. Controlled `2019–2023` In-Sample Ablation (209 Stocks + FinMind Chips, `0.771%` Conservative Costs)
Keeping the **exact same causal pullback entry** (`PIT Top-100 + Hot Sector >= 65% + ATR% >= 2.2% + Trust_20D > 0 + Breadth < 55% Leader`):

| Architecture | Trades ($n$) | WR | PF | CAGR | 4.5y Total | MDD | Sharpe | Yearly (`2019 / 2020 / 2021 / 2022 / 2023`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `V0. Defensive Cap (5×InvATR)` | 196 | 73.0% | 1.66 | +9.3% | +48.8% | -6.7% | 1.04 | `+3.2 / +4.2 / +7.9 / +7.7 / +18.3%` |
| `E. Split 50/50 (4×25%)` | 209 | 67.9% | 1.93 | +17.5% | +105.3% | -15.8% | 1.10 | `+12.3 / +5.5 / +22.2 / +2.7 / +37.8%` |
| `D. Split 50/50 (3×33%)` | 173 | 66.5% | **2.13** | +19.8% | +123.3% | -23.1% | 1.09 | `+8.4 / -0.2 / +22.7 / +7.5 / +55.8%` |
| **`C0. Wave Compound (3×33%, 3.2/2.2 ATR, 60d)`** | **75** | 45.3% | **2.12** | **+34.1%** | **+270.5%** | -36.7% | **1.18** | **`+14.5 / +47.7 / +23.2 / +2.6 / +57.9%`** |
| `C1. Wave Compound (max_hold=120d)` | 69 | 46.4% | 1.65 | +17.4% | +104.4% | -33.8% | 0.75 | `2021` drops to `-25.0%` |

## 3. One-Shot Causal 2026 YTD Verification (`2026-01-02 ~ 2026-12-08`, `100,000` NTD, `odd_lot=True`)
- **`C0. Wave Compound (3×33%, 3.2/2.2 ATR, 60d)`**: **`195,225` NTD (`+95.2%`)**, `n = 22`, **`59.1%` WR**, **`2.65` PF**, **`1.75` Sharpe**, `MDD = -36.3%`. Captured full waves in `6515 穎崴 (+121.0%, 45d)`, `2059 川湖 (+53.9%, 40d)`, and `6510 精測 (+51.1%, 38d)`.
- **`V0. Defensive Cap`**: `105,911` NTD (`+5.91%`), `n = 76`, `67.11%` WR, `1.19` PF, `MDD = -8.50%`.

## 4. Mathematical Honesty & Deployment
- Without leverage, doubling (`>= +100%`) every single year is impossible in flat/bear regimes (`2022` returned `+2.6%`), and riding full multi-month waves carries **`-36%` Max Drawdown** vs **`-6% to -8.5%`** in defensive mode.
- Both `wave_compound` (`C0`, default) and `defensive_short` (`V0`) are now selectable in `/replay-2026` and `/paper-trade`.
