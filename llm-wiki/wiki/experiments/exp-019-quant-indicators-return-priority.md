# EXP-019: 7 Missing Quantitative Indicators & Return-Priority Leaderboard Validation (`US & TW`, Ignoring Day-Trade)

**Status**: `INDICATORS & PRIORITY LEADERBOARD + NOCLIFF DUALV2 (MOM_52W w=0.6) DEPLOYED` | `/daytrade` HIDDEN FROM NAV | UI OPTIMIZED  
**Audit Method**: Causal `2020–2023` IS vs `2024–2026` OOS + Plateau Sweep (`ADX_14`, `Dist_52W_High`) + 3Y Multi-Horizon Screen (`Port15` & Rolling Walk-Forward). `100%` Long-Only (`禁止放空`).
**User Approval**: Explicitly approved `"選無懸崖風險版, 另外當沖頁面可以先隱藏 我想先針對短中長期選股進行優化 請順便幫我把整個ＵＩ進行優化"`. Promoted `MOM_52W w=0.6` (`Dist_52W_High * 0.6`) into `rank_protected_momentum_candidates` (`DualV2 NoCliff`: `Tot +1225.3% / 45.1% CAGR / Sh 1.56 / OOS +249.3% / 2022 -9.3%`), kept `Wave_Compound` free of `ADX` threshold cliffs, penalized broken downtrends in `compute_return_priority_score`, hid `/daytrade` navigation, fixed US/TW `/dashboard` switching, and upgraded `/quant` & `/stocks/[symbol]` UI.

## 1. Added Missing Quantitative Indicators (`quant_engine/strategies.py`)

Added 7 strictly causal technical/volume-flow indicators to `compute_horizon_features` (plus `DI_Spread`, `Ret60`, `Ret20`, `SMA_200`), exposed across `/api/strategy/screen` and `/quant` UI:
1. `OBV_Slope_20`: 20-day On-Balance Volume slope normalized by 20-day average volume.
2. `CMF_20`: 20-day Chaikin Money Flow accumulation/distribution pressure (`[-1, +1]`).
3. `MFI_14`: 14-day Volume-Weighted Money Flow Index (`[0, 100]`).
4. `ADX_14` & `DI_Spread`: 14-day Wilder trend-strength intensity and directional spread (`+DI - -DI`).
5. `Dist_52W_High`: Causal distance below rolling 252-day high (`Close / max(High, 252) - 1`).
6. `BB_KC_Ratio`: Bollinger Band / Keltner Channel width squeeze ratio (`< 1.0` = volatility coil).
7. `Sharpe_Mom_60`: Volatility-normalized 60-day momentum (`Ret60 / (Std20 * sqrt(60))`).

## 2. Empirical Ablation Findings (`2020–2026` Causal 7-Year Backtests)

### A. Short-Term `Wave_Compound` (`ADX_14` Plateau Discovery)
- Adding ranking bonuses (`CMF`, `OBV`, `MFI`, `Sharpe_Mom`, `Dist_52W_High`) to US `Wave_Compound` **degraded** returns (`+899.5% -> +650.7%..+793.4%`) because short-term OU pullback strategies require oversold dips rather than extended-leader chasing.
- **`ADX_14` Trend-Strength Gate (`task-3677` & `task-3689`)**:
  - **US Wave**: Baseline `+899.5%` (`39.3% CAGR`, WR `51.4%`, PF `3.33`, Sh `1.36`) $\rightarrow$ `ADX >= 16`: `+970.0%` (`40.7% CAGR`, Sh `1.39`) $\rightarrow$ **`ADX >= 18` Plateau**: **`+986.9%` (`41.0% CAGR`, WR `52.5%`, PF `3.41`, Sh `1.41`, MDD `-20.9%`, IS `+250.4%`, OOS `+210.2%`)** $\rightarrow$ **`ADX >= 20` Peak**: **`+1239.5%` (`45.3% CAGR`, WR `56.2%`, PF `4.12`, Sh `1.52`)**, **WARNING — steep cliff at `ADX >= 22`** (`+402.8%`, OOS `+47.9%`) and `ADX >= 24` (`+297.5%`).
  - **TW Wave**: Baseline `+721.6%` (`35.4% CAGR`, WR `45.5%`, PF `1.94`, Sh `1.09`) $\rightarrow$ `ADX >= 18` `+721.6%` $\rightarrow$ **`ADX >= 20` Peak**: **`+802.1%` (`37.3% CAGR`, WR `46.6%`, PF `2.03`, Sh `1.13`, IS `+287.4%`, OOS `+132.8%`)**, also cliffing at `ADX >= 22` (`+664.5%`).

### B. US `MOM_25` (`ProtLongMom_Biwk`) `Dist_52W_High` Plateau (`task-3677` & `task-3729`)
- **Robust Broad Plateau** across `w = 0.4 .. 1.0`:
  - `w = 0.0` (Base): `+1024.0%` (`41.7% CAGR`, Sh `1.08`, IS `+309.2%`, OOS `+174.7%`).
  - `w = 0.4`: `+1660.2%` (`51.1% CAGR`, Sh `1.25`, IS `+360.9%`, OOS `+281.9%`).
  - **`w = 0.6` (Sweet Spot)**: **`+2092.6%` (`56.0% CAGR`, Sh `1.34`, IS `+475.6%`, OOS `+280.9%`)**.
  - `w = 0.8`: `+1869.6%` (`53.6% CAGR`, Sh `1.33`, IS `+517.2%`, OOS `+219.1%`).
  - `w = 1.0`: `+1833.1%` (`53.2% CAGR`, Sh `1.33`, IS `+414.7%`, OOS `+275.5%`, MDD `-39.9%`).
- **US `Dual Engine V2` (`75% Wave + 25% MOM_52W`)**:
  - Live `DualV1`: `+1024.6%` (`41.7% CAGR`, Sh `1.46`, MDD `-21.6%`, IS `+248.2%`, OOS `+223.0%`).
  - **`DualV2 (ADX >= 18 Plateau + MOM_52W_0.6)`**: **`+1309.7%` (`46.4% CAGR`, Sh `1.60`, MDD `-22.4%`, IS `+308.6%`, OOS `+245.0%`)**.
  - **`DualV2 (ADX >= 20 Peak + MOM_52W_0.8)`**: **`+1499.9%` (`49.1% CAGR`, Sh `1.68`, MDD `-22.4%`, IS `+335.1%`, OOS `+267.7%`)**.

### C. Medium-Term Horizon Repair (`TW`, `task-3677`)
- **`TW medium_quant_enh`** (`Pit_Top100 + Close > EMA20 > EMA60 + ADX >= 20 + CMF > 0 + Dist_52W_High >= -0.15 + RSI3 <= 45`, uncapped `2.5 ATR` trail): fixes broken `TW medium_orig` (`+114.2% / 11.6% CAGR / Sh=0.52 / MDD=-64.2% / IS=-20.9%`) to **`+1206.8%` (`44.8% CAGR`, Sh `1.33`, PF `1.74`, MDD `-36.3%`, IS `+311.1%`, OOS `+217.9%`)**. Same tight filter reduced US `medium` (`+340.9% -> +187.0%`), so it is market-specific to TW.

## 3. Return-Priority Stock Leaderboard Validation (`screen_high_winrate_stocks`)

- Implemented `compute_return_priority_score` (blending `cagr_pct`, `total_return_pct`, `profit_factor`, `oos_win_rate_pct`, `sharpe`, plus causal `Ret60`, `Sharpe_Mom_60`, `CMF_20`, `ADX_14`, `Dist_52W_High`, and a `-15` broken-downtrend penalty).
- **3-Year Screen Comparison (`task-3901`)**:
  - **`Port15` (Top-15 Ranked Basket)**: US jumped `+123.29% (30.54% CAGR, PF 3.71)` $\rightarrow$ **`+282.32% (56.05% CAGR, PF 5.86, Sh 2.51)`**; TW jumped `+607.11% (87.47% CAGR)` $\rightarrow$ **`+1143.86% (124.78% CAGR, PF 3.89, Sh 2.89, MDD -19.74%)`**.
  - **Rolling Walk-Forward (`WalkFd`) Caveat**: Over 6y US (`task-3796`, 42d rebalance + `live_ok` momentum filter), `return_priority` surged `+10.3% -> +164.3%` (`1.6% -> 17.2% CAGR`, `PF 1.07 -> 2.10`), whereas over shorter 3y windows (`task-3901`), quarterly stock-level return-chasing still faces Galton mean-reversion (`US 2.73% vs 4.95% CAGR`, `TW 25.53% vs 40.81% CAGR`). Both modes (`return_priority` & `win_rate`) are exposed cleanly in `/quant`.
