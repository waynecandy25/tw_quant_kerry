# Experiment 021: Felix 4-Axis Parabolic Breakout & Anti-Exhaustion Audit (2454 MediaTek Forensics -> TW Tri-Engine 1x)

- **Date**: `2026-12-13`
- **Status**: **`PROMOTED & DEPLOYED (TW TRI-ENGINE 1x)`** — Per explicit user approval (`"好 請提換台股三引勤"`), deployed **TW `tri_engine` (`34% Wave + 33% MedQuant_Bias45 + 33% B5_Brd55` Breakout)** as TW default (`max_positions=9`) + Dual-Track Pullback/Breakout UI diagnostic card; US stays on `wave_compound` (`100% Wave_3S`).
- **Constraint**: **100% 1x Cash Equities ONLY**, strict `T` close $\rightarrow$ `T+1` open causality, `2020–2023 IS` vs `2024–2026 OOS`, 7-Gate Outside-Judge Audit.
- **Total Trials Logged**: `56` causal configurations across 3 rounds (`parabolic_breakout_round1.py`, `parabolic_breakout_round2_audit.py`, `parabolic_breakout_round3_final.py`).

## 1. MediaTek (`2454`) April 2026 Forensic Findings & Surge Census
- **Why live pullback engines missed `2454` (`2026-04-08 -> 2026-05-11`, `1565.6 -> 3857.0`, `+146.4%`)**:
  - Throughout the entire 18-day main thrust (`04/15 -> 05/11`), `RSI_3` stayed `74.5–98.9` and `Z_5` stayed `+0.62 ~ +1.70` — zero pullback ever occurred until `05/13` (`3474.2`, `+58%` above `EMA60`), when `MedQuant` finally fired on the post-top reversal (`RSI_3=43.9`).
  - Meanwhile, on **`2026-04-21` (`Close 2077.6`)**, `2454` triggered **every single `B5` Breakout condition**: `Close > High_60_Prev (1963.3)`, `Close > EMA20 > EMA60`, `Dist_52W_High = 0.0%`, `Vol_Ratio_20 = 1.79x`, `ADX = 27.8`, `Sector_Rank = 73%`, **`Trust_5D_Ratio = +5.12%`** (vs lagging `Trust_20D`), `Bias_60 = +25.9%`, `Breadth = 84.0%`, next-day open gap `+1.44%`.
- **2020–2026 `+40%` 25-day Surge Census**: `1,544` TW surges (`2.7%` zero-pullback) and `501` US surges (`3.0%` zero-pullback).

## 2. Verified TW Breakthroughs (Pending User Approval)
1. **Anti-Exhaustion Guard (`MedQuant` `Bias_60 <= 45%`)**:
   - Blocks knife-catching after parabolic blow-offs (`> +45%` above `EMA60`, like `2454` on `05/13`).
   - Broad zero-cliff plateau across `35% / 40% / 45% / 50%` (all beating `None` `+1080.2% / Sh 1.43`): `Bias60 <= 45%` jumps TW 50/50 Dual to **`+1313.8%` (`46.4% CAGR`, `PF 2.03`, `Sh 1.54`, `MDD -33.0%`, `IS +319.5%`, `OOS +237.0%`, `2022 +0.2%`, `2026 Fresh +128.6% / Sh 2.19`)**.
2. **`B5_Hybrid_BO52W_Insti` (`Brd >= 55%`, `Vol >= 1.4x`, `Gap <= 7%`, `NoFastFail`, `EMA20` winner veto)**:
   - Standalone 100% 1x Breakout sleeve achieves **`+1335.8%` (`46.8% CAGR`, `PF 3.74`, `Sh 1.55`, `MDD -24.9%`, `IS +198.3%`, `OOS +381.3%`, `2025 +95.8%`, `2026 +135.5%`)**.
   - **Broad Zero-Cliff Plateau**: `Brd 40%–55%` (`43.2%–46.8% CAGR, PF 2.96–3.74, Sh 1.40–1.55, OOS +362.7%–+493.2%`) and `Vol 1.2–1.6` (`40.4%–46.8% CAGR, PF 3.32–3.74, Sh 1.42–1.55`).
   - In 2026, `B5_Brd55` captured `3167 +192.0%` (`02/11 -> 05/21`), `2492 +131.4%` (`05/12 -> 07/14`), and `3264 +38.6%` (`04/10 -> 07/07`) — which is why its 3 slots were already full on `04/21` when `2454` signaled!
3. **Grandmaster TW Tri-Engine (`34% Wave + 33% MedQuant_Bias45 + 33% B5_Brd55`)**:

| TW 1x Cash Architecture (`2020–2026`) | 7y Total | CAGR | PF | Sharpe | MDD | Calmar | IS | OOS | 2022 | `2026 Fresh (Sh/MDD)` | Bootstrap 95% CI (`Sh 2.5%`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Live `TW 50W + 50MedB40` | `+1080.2%` | `42.7%` | `1.85` | `1.43` | `-32.6%` | `1.31` | `+310.8%` | `+187.3%` | `+0.2%` | `+118.4% (2.07/-27.2%)` | `[+13.2%, +86.1%] (0.58)` |
| `TW 50W + 50MedBias45` | `+1313.8%` | `46.4%` | `2.03` | `1.54` | `-33.0%` | `1.41` | **`+319.5%`** | `+237.0%` | **`+0.2%`** | **`+128.6% (2.19/-27.1%)`** | `[+17.1%, +90.9%] (0.72)` |
| **`TW Tri 34W + 33MedB45 + 33B5_55`** | **`+1400.2%`** | **`47.7%`** | **`2.31`** | **`1.74`** | **`-23.3%`** | **`2.05`** | `+284.9%` | **`+289.8%`** | `-2.2%` | **`+118.7% (2.35/-23.5%)`** | **`[+19.6%, +88.7%] (0.92)`** |

- **Rejected Architectures**:
  - **TW Unified Idle-Cash Router** (`+343.9% / Sh 0.96`): Unisolated slots let lower-PF setups crowd out multi-bagger winners; sleeve isolation dominates.
  - **US Breakout Sleeves (`B1–B5`)**: All 6 US breakout variants lagged badly (`5.6%–11.8% CAGR, Sh 0.40–0.70`) vs `US_100Wave3S` (`39.3% CAGR, PF 3.33, Sh 1.36`). Rejected for US; keep `US_100Wave3S` untouched.
