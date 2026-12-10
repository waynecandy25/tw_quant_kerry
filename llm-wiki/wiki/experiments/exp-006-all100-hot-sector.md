# Experiment 006 — All-100 Liquid Universe + True Industry Hot-Sector & ATR% Filter (2019–2023 IS)

Related: [[index]], [[exp-005-hot-sector-vs-top40]], [[short-ou-reversion]], [[taiwan-microstructure]], [[wilson-lower-bound]]
Raw Artifacts: `llm-wiki/raw/run_006_all100_true_sector_is.json`, `llm-wiki/raw/trial_registry.json` (**Trial #10**)

## 1. Hypothesis
Following [[exp-005-hot-sector-vs-top40]], excluding `Top 40` hurt risk-adjusted payoff (`PF 1.01` vs `1.20`). However, **keeping BOTH `Top 40` and `Rank 41–100`** (`98` valid liquid stocks) while gating trades strictly by **TWSE/TPEx industry-group causal momentum** (`Sector_Rank >= 0.65`, computed from 20d/60d sector average returns across >= 3 member stocks) AND **volatility floor** (`ATR% >= 2.2%` to clear [[taiwan-microstructure]] `0.771%` conservative costs) should capture both mega-cap and mid-cap leaders of active institutional themes without chasing overextended single-stock spikes.

## 2. Controlled Results (`2019–2023` In-Sample, `CONSERVATIVE_COSTS`, `15 bps/side`)
Valid TWSE/TPEx industry sectors (`>= 3` members): `05` 電機機械 (`4`), `17` 金融保險 (`6`), `24` 半導體 (`28`), `25` 電腦週邊 (`9`), `26` 光電 (`5`), `27` 通信網路 (`9`), `28` 電子零組件 (`20`), `30` 資訊服務 (`3`), `31` 其他電子 (`5`).

| Variant | Horizon | Trades ($n$) | WR | Wilson LB | PF | Avg Net | $p$-value | 2020 COVID | 2022 Bear |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `1. Top 40 Only (Baseline)` | `short` | 253 | 65.22% | 60.15% | 1.20 | +0.32% | 0.00000 | 59.1% / 1.90 | 56.2% / 0.59 |
| `2. All 98 Liquid (No Filter)` | `short` | 639 | 62.60% | 59.40% | 1.08 | +0.13% | 0.00000 | 65.5% / 1.16 | 50.9% / 0.59 |
| `3. All 98 + Stock Ret60>=65%` | `short` | 355 | 65.35% | 61.10% | 1.12 | +0.25% | 0.00000 | 63.6% / 1.00 | 56.1% / 0.84 |
| `4. All 98 + Hot Sector >=65%` | `short` | 393 | 64.38% | 60.32% | 1.17 | +0.28% | 0.00000 | 59.3% / 1.01 | 52.9% / 0.63 |
| `5. All 98 + Hot Sector>=65% & Stock>=50%` | `short` | 322 | 65.84% | 61.38% | 1.19 | +0.32% | 0.00000 | 68.4% / 1.16 | 48.4% / 0.61 |
| **`6. All 98 + Hot Sector>=65% & ATR%>=2.2%`** | `short` | **306** | **66.67%** | **62.10%** | **1.21** | **+0.39%** | **0.00000** | **61.9% / 1.05** | **57.1% / 0.67** |
| `7. All 98 + ATR%>=2.2%` | `short` | 440 | 66.14% | 62.34% | 1.14 | +0.25% | 0.00000 | 63.6% / 1.04 | 62.9% / 0.80 |
| `8. All 98 + Hybrid (ATR>=2.2%, Bear=>Hot+Vol)` | `short` | 427 | 65.81% | 61.94% | 1.13 | +0.24% | 0.00000 | 63.6% / 1.04 | 57.7% / 0.74 |
| `9. All 98 + Hot Sector>=65%` | `medium` | 543 | 41.80% | 38.37% | 1.25 | +0.75% | 0.99994 | 53.6% / 3.12 | 19.6% / 0.21 |
| `10. All 98 + Hot Sector>=65%` | `long` | 555 | 34.77% | 31.53% | 1.15 | +0.95% | 1.00000 | 47.8% / 3.81 | 19.3% / 0.14 |

## 3. Bear-Defense Leader Tightening (Trial #11 — `run_007_hybrid_bear_leader_is.json`)
Adding automatic bear/choppy-market tightening (**when `Breadth < 0.55`, additionally require `Ret60_Rank >= 0.65 & Vol_Surge >= 1.15`**) on top of `Sector_Rank >= 0.65 & ATR% >= 2.2%` across all 98 liquid stocks (`2019–2023` IS, conservative `0.771%` cost):
- **Overall (`n = 289`)**: **`67.82%` WR** (`196` wins), **`63.15%` Wilson LB**, **`1.346` PF** (clears `1.25` Promotion Gate), **`+0.65%` Avg Net**, $p = 0.0$.
- **2020 COVID (`n = 22`)**: **`63.64%` WR**, **`1.097` PF**, `+0.10%` Avg.
- **2022 Bear (`n = 17`)**: **`64.71%` WR**, **`1.082` PF**, **`+0.34%` Avg** (positive net return during the 2022 bear market!).

## 4. Verdict (`PROMOTED_IS` -> Deployed to `short` Screener & 10-Day Paper Trader)
- Combining `Sector_Rank >= 0.65 & ATR% >= 2.2% & (Breadth >= 0.55 | (Ret60_Rank >= 0.65 & Vol_Surge >= 1.15))` dominates `Top 40 Baseline` in WR (`67.82%` vs `65.22%`), Wilson LB (`63.15%` vs `60.15%`), PF (`1.35` vs `1.20`), Avg Net PnL (`+0.65%` vs `+0.32%`), and 2022 Bear PF (`1.08` vs `0.59`).
- Critically, individual stock `Ret60 >= 65%` without sector grouping (Variant `3`) degrades PF to `1.12`, confirming the causal mechanism: **industry-group institutional rotation** in bull markets + **volume-backed individual leaders** in weak breadth (`< 55%`).
- Note: Sealed OOS `2024–2026` remains locked (`sealed_oos_lock.json`); this improvement is evaluated forward in the live 10-day paper-trading challenge (`paper_trader.py`).
