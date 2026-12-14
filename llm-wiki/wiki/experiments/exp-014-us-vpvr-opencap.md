# Experiment 014 (Trials #21–#23): US 3-Batch Trader Ablation — `+7.0%` Open Cap Fix & `VPVR POC` Support Bonus (`PROMOTED US ONLY`)

- **Date**: `2026-12-12`
- **Status**: **`PROMOTED (US ONLY)`** (`Open <= +7.0%` + `C3b_VPVR_Bonus`) | **`TW UNCHANGED`**
- **Cross-references**: [[exp-011-us-dual-market]], [[exp-012-lw-sizing-reject]], [[exp-013-us-a1-be09]]

## 1. Live vs Backtest Discrepancy Found: `max_entry_price` (`+3.5%` vs `+7.0%`)
`replay.py` and the 7-year causal simulator enforced no upper T+1 Open gap limit, while `paper_trader.py` carried Taiwan's `Close * 1.035` (`+3.5%`) open cap into zero-limit US equities:

| T+1 Open Cap (`US A1_BE0.9`, `Sec<=2`) | Total Return | CAGR | WR | PF | Sharpe | MDD | `IS 20–23` | `OOS 24–26` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `Open <= +3.5%` (Previous Live) | `+241.8%` | `19.4%` | `46.7%` | `2.11` | `0.92` | `-24.5%` | `+78.3%` | `+91.7%` |
| `Open <= +5.0%` | `+423.5%` | `26.9%` | `49.3%` | `2.26` | `1.11` | `-22.0%` | — | — |
| **`Open <= +7.0%`** (matches Uncapped) | **`+622.9%`** | **`33.0%`** | **`50.0%`** | **`2.75`** | **`1.23`** | **`-22.0%`** | **`+201.3%`** | **`+139.9%`** |

## 2. Batch 1–3 Strictly Causal Ablation Results (`2020–2026`, `20–23 IS` / `24–26 OOS`)
- **Batch 1 (Hard Protective Gates — All Rejected)**:
  - `B1_GapGuard`: `+525.6%` (`30.2%` CAGR, `Sh 1.17`)
  - `B2_ShockCool`: `+505.1%` (`29.6%` CAGR, `Sh 1.16`, `OOS +99.8%`)
  - `B3a_BroadTech2`: `+509.7%` (`29.7%` CAGR, `Sh 1.15`)
  - `B3b_CorrCap65`: `+525.6%` (`30.2%` CAGR, `Sh 1.16`, `2024 -16.0%`)
  - `B4a_VolParity`: `+207.1%` (`17.5%` CAGR, `Sh 1.09`, `MDD -20.1%`)
  - `B4b_MaxAtr65`: `+199.6%` (`17.1%` CAGR, `Sh 0.87`)
- **Batch 2 (Regime / Ratchet / VPVR / Keltner)**:
  - **`C3b_VPVR_Bonus` (`+15` rank score when `0 <= (Close - POC_90) / ATR <= 1.8`)**: **`+669.2%` Total, `34.1%` CAGR, `50.7%` WR, `2.82` PF, `1.25` Sharpe, `-21.1%` MDD (`IS +213.9%`, `OOS +145.0%`)** — **PROMOTED** (strictly beats baseline across all 6 dimensions in both IS and OOS).
  - `VPVR+KC_Climax` (`4.5 ATR` blow-off tighten `3.2 -> 2.0 ATR`): `+679.2%`, `34.4%` CAGR, `49.7%` WR, `2.68` PF, `1.27` Sharpe, `-21.1%` MDD (`OOS +141.5%`, kept as future option).
  - Rejected: `C3a_VPVR_Gate` (`+71.6%`), `C1_MidRatchet15` (`+248.8%`), `C2a_Breadth10` (`+333.2%`), `C2b_SpyRegime` (`+466.5%`), `C4a_KC_NoChase` (`+562.1%`), `C4c_VCP_Bull` (`+417.4%`).
- **Batch 3 (Expanded `511` S&P 500 + Nasdaq Universe — Rejected)**:
  - `Exp511_PIT100/150/200/300/511` dropped to `+244.0% / +135.1% / +171.6% / +175.4% / +279.2%` (`Sh 0.58–0.87`) due to low-beta S&P 500 dilution of breadth and sector ranks. Kept the `180`-stock core momentum universe.

## 3. Production Changes Applied (US Only)
1. `strategies.py`: Added causal 90-day Volume Profile POC (`compute_causal_vpvr_poc`, `compute_vpvr_poc_dist_series`) and unified ranking helper `score_wave_candidate`.
2. `paper_trader.py`: Added `_max_entry_mult` (`1.07` US vs `1.035` TW) and wired `VPVR POC` `+15` ranking bonus (`is_us and is_wave_mode`).
3. `replay.py` & `ai_optimizer.py`: Aligned US candidate scoring with `VPVR_Bonus` and T+1 Open `<= +7.0%` guard.
