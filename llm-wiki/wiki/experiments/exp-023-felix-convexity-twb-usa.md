# Experiment 023: Felix 4-Axis Dead-Money Elimination & Convexity Upgrade (`TW-B` + `US-A`)

- **Date**: `2026-12-13`
- **Status**: **`PROMOTED & DEPLOYED (BOTH MARKETS)`** — Per explicit user approval (`"都要升級. 台股選ＴＷ - Ｂ"`), deployed **TW `TW-B` (`25% Wave 3S + 40% MedBias45_ATR2.5 3S + 35% B5_2S`, 8 slots)** and **US `US-A` (`Wave_3S` with `ATR >= 1.8%` + `WinHold 120d` for leaders `>= +15%` above `EMA20`)**.
- **Constraint**: **100% 1x Cash Equities ONLY**, strict `T` close $\rightarrow$ `T+1` open causality, 7-Gate Outside-Judge Audit across 60+ vectorized configurations.

## 1. Capital-Days Forensics (Dead-Money Audit)
- **TW `MedBias45_3S`**: Had zero `ATR%` floor, allowing low-vol financial/defensive stocks (`18` financial dead-money trades) to waste `22.8%–38.1%` of capital-days (`MFE < +6%`).
- **US `Wave_3S`**: `25.2%` of capital-days spent on `MFE < +6%` (`36.3%` in flat `-5%~+5%` band), while `60d` hard time-exit truncated multi-month mega-winners above `EMA20`.

## 2. Rejected Routes
- **Route B (Rank-Tilted Sizing & 60% Confirm-and-Pyramid)**: Failed on both TW & US (`US Pyr60% +197%`, `TW Wave Pyr60% +130%`).
- **Route D (`StructDecay` Early Exit below EMA20)**: Failed on both TW & US (`US +296%–+539%`, `TW B5 +1014%`).
- **US Defensive Sector Exclusion & `ATR >= 2.3%`**: Excluded AI power infrastructure (`CEG/VST`) and mega-cap tech leaders (`MSFT/GOOGL`), dropping US return to `+437%–+638%`.

## 3. Promoted 7-Gate Champions

### Taiwan (`258`-Stock Live Universe, `2020–2026`)
| Config | 7y Total | CAGR | PF | Sharpe | MDD | IS | OOS | 2022 | `1.5x` Cost | `2026` Fresh (MDD) | Dead-Money CD |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Prev `34W/33M/33B` | `+1195.6%` | `44.6%` | `2.57` | `1.62` | `-22.6%` | `+192.2%` | `+343.4%` | `+4.3%` | `+915.3%` | `+56.3% (-22.6%)` | `17.2%` |
| **`TW-B` (`25W/40M[ATR2.5]/35B`)** | **`+1586.6%`** | **`50.2%`** | **`2.59`** | **`1.72`** | `-28.7%` | **`+209.9%`** | **`+444.2%`** | **`+1.7%`** | **`+1214.1%`** | **`+64.7% (-20.4%)`** | **`16.4%`** |

### US (`180`-Stock Universe, `2020–2026`)
| Config | 7y Total | CAGR | WR | PF | Sharpe | MDD | Calmar | IS | OOS | 2022 | `1.5x` Cost | `2026` Fresh (MDD) | Flat CD |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Prev `ATR1.5, 60d` | `+899.5%` | `39.3%` | `51.4%` | `3.33` | `1.36` | `-23.4%` | `1.68` | `+217.0%` | `+215.2%` | `-6.1%` | `+874.7%` | `+99.7% (-12.4%)` | `36.3%` |
| **`US-A` (`ATR1.8 + WinHold 120d`)** | **`+1011.0%`** | **`41.4%`** | **`52.9%`** | **`3.65`** | **`1.39`** | **`-23.4%`** | **`1.77`** | **`+245.2%`** | **`+221.8%`** | **`-4.5%`** | **`+985.4%`** | **`+101.8% (-12.4%)`** | **`32.7%`** |
