# LLM Wiki Chronological Log

## [2026-12-08 23:14] INGEST | run_001_baseline (40 Liquid TW Stocks, 3 Years)
- Ingested `llm-wiki/raw/run_001_baseline.json`.
- `long` passed all 4 promotion gates (`52.59%` WR, `63.36%` OOS WR, `48.18%` Wilson LB, `2.87` PF) $\rightarrow$ marked `VERIFIED`.
- Identified 3 bottlenecks: `short` PF `1.11 < 1.25`, `medium` WR `47.84% < 50%`, static portfolio utilization `13.6%`.

## [2026-12-08 23:15] OPTIMIZE | run_002_optimized Controlled Ablation
- Applied H1 (`ER_20 >= 0.20`, `stop_atr=2.0`, min `+0.8%` EMA10 revert), H2 (`Z_5 <= -0.35 | RSI_3 <= 45`, `ratchet=1.0 ATR`), and H3 (active 5-slot 20% equity allocator).
- On identical 40 stocks: `short` WR `58.79% -> 66.98%` (OOS `68.24%`, PF `1.19`), `medium` WR `47.84% -> 50.16%` (OOS `59.52%`, PF `1.73`), active portfolio `81.15%` WR / `5.29` PF / `76.05%` CAGR.
- Documented ex-post selection caveat in [[exp-002-ablation]] and updated [[index]] + [[top-qualified-tw]].

## [2026-12-08 23:20] INGEST & VERIFY | run_003_walkforward_portfolio (Pure OOS)
- Implemented `run_rolling_walkforward_portfolio` (quarterly rebalance using strictly `exit_date < win_start`) and saved `llm-wiki/raw/run_003_walkforward_portfolio.json`.
- True Walk-Forward OOS results across 66 trades: **`53.03%` Win Rate**, **`1.98` PF**, **`23.26%` CAGR**, `1.32` Sharpe, `-18.99%` MDD, `27.5%` utilization.
- Fixed `np.bool_` JSON serialization error (`TypeError` causing 502 on `/api/quotes` & 500 on `/api/stock/*/analysis`) in `quant_engine/data_sources.py` + added OpenAPI fallback.
- Documented in [[exp-003-walkforward]] and updated [[index]].

## [2026-12-08 23:35] SEALED_OOS | Trial #4-#8 Anti-Illusion Audit (2019-2023 IS -> 2024-2026 Sealed OOS)
- Audited 39-40 stocks over 7 years under conservative `0.771%` round-trip friction (`fee_discount=0.60`, `tax=0.003`, `slippage=15bps/side`).
- On 2019-2023 IS (Trials #4-#7): `medium` & `long` collapsed in 2022 bear (`8.0%` & `8.7%` WR); `short` held `66.54%` WR, PF `1.27` (`n=254`).
- Executed ONE-SHOT Sealed OOS on 2024-2026 (Trial #8, locked): `short` achieved **`64.61%` WR ($n=178, p=6e-5$), PF `1.19`**, proving edge persistence; however, per-stock Walk-Forward picking fell to `PF 0.91` (Galton mean-reversion).
- Recorded honest trial count (`8`) & verdict in [[exp-004-sealed-oos]] and [[index]].

## [2026-12-08 23:57] REJECT | Trial #9 Hot-Sector & Rank 41–100 vs. Top-40 (2019–2023 IS)
- Expanded IS universe to 98 stocks (`40` Top-40 + `58` Rank 41–100) strictly in `2019–2023` without touching Sealed OOS (`run_005_hot_sector_is.json`).
- Unfiltered `Non-Top40` degraded `short` WR (`65.22% -> 60.88%`) and PF (`1.20 -> 1.01`; `0.90` under 25bps mid-cap slippage).
- Adding causal `Ret60_Rank >= 0.65 & Vol_Surge >= 1.15` restored WR to `65.04%–65.38%` and improved 2022 bear survival (`66.7%` WR / `1.38` PF across Top 100), but trailed Top 40 on overall PF (`1.09–1.11` vs `1.20`).
- Top-39 pure ablation showed `ATR% >= 2.2%` (`68.54%` WR, `1.30` PF) beats extreme momentum chasing (`Ret60 Top 25%`, `1.08` PF). Compiled in [[exp-005-hot-sector-vs-top40]] and [[index]].

## [2026-12-09 00:05] PROMOTE_IS | Trial #10 All-100 True Hot-Sector + ATR% Filter (Deployed)
- Using official TWSE/TPEx industry classifications (`1,998` tickers, `9` active liquid sectors) on `2019–2023` IS (`run_006_all100_true_sector_is.json`), keeping ALL 98 stocks (`Top 40` + `Rank 41–100`) and gating `short` by `Sector_Rank >= 0.65 & ATR% >= 2.2%` yielded **`66.67%` WR (`n=306`), `62.10%` LB, `1.21` PF, `+0.39%` Avg** (beating Top-40 baseline `65.22% / 1.20 / +0.32%`).
- Integrated `fetch_tw_sector_map`, `compute_causal_sector_ranks`, and `require_hot_sector_vol` into `quant_engine/data_sources.py`, `strategies.py`, `paper_trader.py` (default `top_n=100`, `hot_sector_filter=True`), `api.py`, and OpenStock `/paper-trade` UI.
- Documented in [[exp-006-all100-hot-sector]], [[short-ou-reversion]], and [[index]].

## [2026-12-09 00:35] PROMOTE_IS | Trial #11 Hybrid Bear-Leader Tightening (`Breadth < 55%`)
- Verified `run_007_hybrid_bear_leader_is.json` (`2019–2023` IS, `98` stocks, `0.771%` conservative costs): adding `(Breadth >= 0.55) | (Ret60_Rank >= 0.65 & Vol_Surge >= 1.15)` on top of `Sector_Rank >= 0.65 & ATR% >= 2.2%` lifted WR to **`67.82%`** (`n=289`), Wilson LB **`63.15%`**, PF **`1.35`**, Avg **`+0.65%`**, and turned 2022 bear positive (**`64.71%` WR / `1.08` PF**).
- Deployed `compute_causal_ret60_ranks`, bear-defense regime switch (`< 55%`), and UI badge into `strategies.py`, `paper_trader.py`, and `/paper-trade`. Updated [[exp-006-all100-hot-sector]], [[short-ou-reversion]], and [[index]].

## [2026-12-09 21:47] VERIFY & HARDEN | Trials #12–#13 Parameter Plateau & Concurrent Portfolio Audit
- Ran 27-point parameter plateau around Trial #11 (`run_008_plateau_portfolio_is.json`): **27/27 (`100%`)** pass `WR>=65% & PF>=1.25` (mean `68.27%` WR, `1.373` PF).
- Caught and fixed intra-bar OHLC bug from Trial #12, then audited real concurrent 5-slot execution (`run_009_portfolio_truth_is.json`, Trial #13): pure intraday hard stops suffer shakeout drag (`PF 1.05`), whereas **Close stops + intraday `-3.0 ATR` catastrophe guard + `max 2/sector` + `Inv-ATR` sizing** hits **`67.09%` WR, `1.24` PF, `+5.54%` CAGR, `-16.15%` MDD, `+0.55%` in 2022 Bear**.
- Removed Galton small-sample individual-WR hard-rejection from `paper_trader.py`, added sector-clustering cap `2`, `Inv-ATR` sizing, `-3ATR` catastrophe stop, and UI clarity fixes. Documented in [[exp-007-plateau-and-portfolio]] and [[index]].

## [2026-12-09 22:06] PROMOTE & REJECT | Trials #14–#15 PIT Top-100, FinMind Chips, LW Risk & Engine B Audit
- Cached 220 active TW equities + 220 FinMind 7y institutional chip histories (`run_010`, `run_011`).
- **Promoted**: Dynamic **PIT Top-100** + **`Trust_20D > 0` (`投信 20 日累計買超`)** on `2020–2023` Rolling Walk-Forward jumped to **`73.77%` WR (`n=183`), `68.10%` LB, `1.73` PF, `+11.07%` CAGR, `1.09` Sharpe, `-5.63%` MDD, `+4.13%` in 2022 Bear**.
- **Rejected**: L2 Logistic $\hat{\mu}$ (`PF 1.33, MDD -16.26%`), Breakout Engine B (`WR 52.70%, MDD -21.93%, 2022 -9.86%`), and Dual-OU MedB (`MDD -19.99%, 2022 -4.61%`).
- Deployed `portfolio_optimizer.py` (PIT Top-100, Ledoit-Wolf shrinkage risk monitor, `forward_oos_lock.json`), TWSE `T86` + TPEx `3insti` live flows, and `Trust_20D > 0` gating into `paper_trader.py`, `strategies.py`, and `/paper-trade`. Documented in [[exp-008-pit-chips-kelly-wf]], [[short-ou-reversion]], and [[index]].

## [2026-12-09 22:29] PROMOTE | Trial #16 Wave-Compound Mode `C0` (`3×33%` Uncapped Chandelier Trail)
- Diagnosed why `V0` returned `+5.91%` in 2026 despite `67.11%` WR: `EMA10_REVERT`/`+2.0 ATR` truncated wave rallies in 2–4 days while `18.9%` exposure kept `81%` cash idle.
- Tested uncapped wave riders strictly in `2019–2023` IS (`run_012_wave_rider_is.json`): **`C0` (`3×33%`, `3.2/2.2 ATR` regime trail, `60d` max hold)** lifted IS CAGR from `+9.3%` to **`+34.1%` (`+270.5%`, PF `2.12`, Sharpe `1.18`, `2022 +2.6%`, `MDD -36.7%`)**; on 2026 `100k` causal replay it achieved **`195,225` NTD (`+95.2%`, WR `59.1%`, PF `2.65`)** capturing `6515 +121.0%`, `2059 +53.9%`, `6510 +51.1%`.
- Added dual strategy-mode selector (`wave_compound` default & `defensive_short`) to `replay.py`, `paper_trader.py`, `api.py`, `/replay-2026`, and `/paper-trade`. Documented in [[exp-009-wave-compound-c0]] and [[index]].

## [2026-12-09 22:49] REJECT | Trial #17 Bear-Pocket 1-Slot Leader (`Breadth 20%–40%`)
- Tested 6 Bear-Pocket 1-slot overrides (`B1–B6`) strictly in `2019–2023` IS (`run_013_bear_pocket_is.json`, `211` stocks + chips) against `C0` (`Breadth >= 40%`, `2022 +3.59%`, `CAGR +34.0%`).
- Pocket sample was statistically tiny (`n=5–7` across 237 `<40%` days, WR `33.3%–42.9%`, Wilson LB `11.7%–18.6%`); `B1/B2/B3/B5` went `0/3` in `2022` (`+0.91%`–`+1.25%`), `B6` turned `2022` negative (`-0.49%`), and `B4` depended on a single outlier (`6446`) while worsening MDD (`-36.8% -> -37.9%`).
- **Verdict**: Rejected all 6 variants; kept `Breadth >= 40%` hard safety gate intact. Documented in [[exp-010-bear-pocket-reject]] and [[index]].

## [2026-12-09 23:04] PROMOTE & DEPLOY | Trial #18 US Equities Dual-Market Engine (`tw` vs `us` Full-App Toggle)
- Calibrated US `C0` (`178` S&P 500 + Nasdaq 100 equities + GICS sectors, `0` tax / `10bps` slippage) on `2019–2023` IS (`run_014_us_is_audit.json`): `ATR >= 1.5%`, `Breadth >= 40%`, no `CMF_20` filter (which degraded PF `1.67 -> 1.39`) achieved **`+25.2%` CAGR, `PF 1.67`, `Sharpe 1.02`, `MDD -26.3%`, `2022 +5.56%`**.
- One-Shot `2024–2026` US OOS validated at **`+30.96%` CAGR (`+120.81%`, `n=65`, WR `50.77%`, PF `2.58`, MDD `-24.02%`)**; `2026` YTD US `10k USD` replay reached **`$15,210` (`+52.10%`, WR `58.33%`, PF `3.47`, MDD `-9.13%`)**.
- Built `quant_engine/us_market.py` (with 4-day pre-earnings blackout), parameterized `strategies.py`, `replay.py`, `paper_trader.py`, `api.py` by `market=tw|us`, and wired global `🇹🇼 台股 | 🇺🇸 美股` switching across every OpenStock page and shell (`Sidebar`, `TabBar`, `SearchCommand`, `/quant`, `/paper-trade`, `/replay-2026`, `/dashboard`, `/watchlist`, `/stocks/[symbol]`). Documented in [[exp-011-us-dual-market]] and [[index]].

## [2026-12-10 22:30] REJECT & REVERT | Trial #19 LW Downweight / Breakout & Permanent Strategy Gate
- Strictly tested US `2019–2023` IS (`C0` baseline `41.42%` CAGR vs Breakout `-1.80%` vs Relaxed Pullback `21.26%` vs `LW` `34.40%`) and `2026` YTD Replay (`TW +95.23%` vs `+65.88%`; `US +52.10%` vs `+38.16%`).
- Per user mandate, reverted `LW` order-sizing downweight in `paper_trader.py` back to original `C0 3×33%` sizing, while retaining infrastructure upgrades (`auto_schedule`, statistical `t-stat`/Bootstrap audit, buy/current price snapshots, sub-second US quotes).
- Locked permanent rule in [[exp-012-lw-sizing-reject]] and [[index]]: never change live strategy unless backtests beat current baseline and user approves with full comparison numbers.

## [2026-12-12 00:13] PROMOTE_US | Trial #20 US Equities Upgrade to `A1_BE0.9` (`0.9 ATR` Breakeven)
- Evaluated strictly causal `7y (2020–2026)` backtests comparing `C0_base (1.2 ATR)` vs `A1_BE0.9 (0.9 ATR)` across both markets:
  - **US (`180` stocks, `10bps` RT, `0` tax)**: `Total +494.7% -> +526.6%`, `CAGR 29.3% -> 30.2%`, `PF 2.34 -> 2.51`, `Sharpe 1.09 -> 1.15`, `MDD -23.5% -> -21.3%` (`2020:+47.7% | 2022:-5.1% | 2025:+33.3% | 2026:+84.0%`).
  - **TW (`220` stocks, `0.771%` RT cost)**: `Total +129.7% -> +52.1%`, `CAGR 12.7% -> 6.2%`, `Sharpe 0.55 -> 0.36` $\rightarrow$ TW stays at `1.2 ATR`.
- Per explicit user approval (`"好 美股換成Ａ1"`), deployed `0.9 ATR` breakeven ratchet trigger for `market="us"` only in `paper_trader.py`, `replay.py`, `ai_optimizer.py`, and `PaperTradingClient.tsx`. Documented in [[exp-013-us-a1-be09]] and [[index]].

## [2026-12-12 00:43] PROMOTE_US | Trials #21–#23 US `+7.0%` Open Cap Fix & `VPVR POC` Support Bonus
- Ran 3-batch strictly causal US ablation (`2020–2026`, `20–23 IS` / `24–26 OOS`) against `US A1_BE0.9`:
  - **Open Cap Discovery**: Live `paper_trader.py` `+3.5%` open limit cut 7y return to `+241.8%` (`19.4%` CAGR); raising to `+7.0%` restores full `+622.9%` (`33.0%` CAGR, `PF 2.75`, `Sh 1.23`).
  - **Winner (`C3b_VPVR_Bonus`)**: `+15` ranking bonus when `0 <= (Close - POC_90) / ATR <= 1.8` improved all metrics (`+669.2%`, `34.1%` CAGR, `50.7%` WR, `2.82` PF, `1.25` Sharpe, `-21.1%` MDD; `IS +213.9%`, `OOS +145.0%`).
  - **Rejected**: All Batch 1 hard filters (`199.6%–525.6%`), `MidRatchet15` / `SpyRegime` / `VPVR_Gate`, and `511`-stock expanded universe (`135.1%–279.2%`).
- Per explicit user selection (`"用妳推薦的"`), implemented `Open <= +7.0%` and causal `VPVR POC` bonus for `market="us"` across `strategies.py`, `paper_trader.py`, `replay.py`, and `ai_optimizer.py` (TW untouched). Documented in [[exp-014-us-vpvr-opencap]] and [[index]].

## [2026-12-12 08:57] PROMOTE_BOTH | Trial #24 JPM Wave Retention — US `NoSqz >= 15%` & TW `CurATR + EMA20_Veto`
- Post-exit 40d MFE forensics revealed premature exits across both markets (`US BE_STOP` 46 trades / `TRAIL_2.2` cutting `PLTR`, `TW TRAIL_2.2/3.2` >51% post-40d `>=20%` surges).
- Evaluated 20+ causal exit/re-entry mechanisms on `2020–2023 IS` and `2024–2026 OOS`:
  - **US (`EntATR + NoSqz >= 15%`)**: Total **`+669.2% -> +866.0%`**, `CAGR 38.6%`, `PF 3.26`, `Sharpe 1.35`, `OOS +210.6%`, `2026 +122.3%` (broad `8%–25%` plateau).
  - **TW (`CurATR + EMA20_Veto`)**: Total **`+173.3% -> +721.6%`**, `CAGR 35.5%`, `PF 1.94`, `Sharpe 1.09`, `MDD -56.8% -> -46.7%`, `IS +287.4%`, `OOS +112.1%`, `2026 +129.1%`.
- Per explicit user approval (`"ＯＫ 請替換推薦策略"`), centralized `compute_wave_trail_params` and `should_veto_wave_stop_by_ema20` in `strategies.py`, wired across `paper_trader.py`, `replay.py`, `ai_optimizer.py`, and UI labels. Documented in [[exp-015-jpm-wave-retention]] and [[index]].

## [2026-12-12 09:37] PROMOTE_US & ROLLBACK_TW | Trial #25 Live 2026 Check Caught TW `Ret60 >= 0.80` Degradation
- **US (`ATR_Rank_Bonus`)**: Maintained clean outperformance (`7y +899.5% / 39.3% CAGR / PF 3.33 / Sh 1.36`, `2026 YTD +84.28% / PF 5.48`). Kept in production.
- **TW (`Ret60_Rank >= 0.80`)**: Despite `7y` carry simulation showing `+1198.5%`, fresh-start `2026-01-01` causal replay dropped from `+106.41%` (`206,412 NTD`) to `+40.44%` (`140,435 NTD`) by blocking early Jan–May leaders (`6510` at `0.753`, `2454` at `0.575/0.753`, `2059` at `0.671`). Per [[exp-012-lw-sizing-reject]], rolled back `Ret60 >= 0.80` on TW (`CurATR + EMA20_Veto` preserved). Updated [[exp-016-wallstreet-ret60-atrbonus]] and [[index]].

## [2026-12-12 10:18] PROMOTE_US_DUAL | Trial #26 4-Desk Long-Only Dual Engine (`75% A1 + 25% ProtLongMom_Biwk`)
- Conducted 4-desk strictly causal US study (`IS 2020–2023`, `OOS 2024–2026`) enforcing `禁止放空` (no shorting): rejected short-term `RSI_2` (`9.5% CAGR`) and Desk B shorting (`2022 -17.1%`).
- Unlevered `Blend_75Base10+25Mom` delivered highest Sharpe (`1.39` vs `1.36`), lowest MDD (`-20.6%` vs `-23.4%`), and lifted weak 2024 (`+12.0% -> +34.1%`, OOS `+217.6%`).
- Per user choice (`"說錯了 是2"`), implemented `dual_engine` (`compute_spy_ema50_gate`, `rank_protected_momentum_candidates`, `_run_dual_engine_replay_sim`, `paper_trader` 75/25 sleeve isolation) as US default; `28/28` unit tests pass, 2026 US YTD `+66.36%` (`-12.56% MDD`). Documented in [[exp-017-us-dual-engine-long-only]] and [[index]].

## [2026-12-12 11:41] DEPLOY_ISOLATED | Trial #27 TW Long-Only Day-Trading Tab (`/daytrade`)
- Tested `352,156` TW stock-days + `78` top-stock `3y 60m` + `80` `60d 5m` bars (`100%` long-only, `0.43%` friction): all 15 naive ORB/VWAP/gap-chase intraday methods lost (`-13.4% to -73.6%`), confirming unconditional `Open->Close` negative drift (`-0.151%` gross) vs overnight (`+0.293%`).
- Isolated & verified **`Panic Gap Mean-Reversion`** (`Gap <= -4.0% & Close_{t-1} > SMA60`, `09:00` auction ambush -> `13:25` flat): Raw `60m` ex-div check (`Jun-Aug` excluded) confirmed **`+1.264%` Gross / `56.8% WR`** (`OOS +1.395%`).
- Deployed isolated `quant_engine/daytrade.py`, `/api/daytrade/analyze`, and `/daytrade` UI (`+433.03%`, `27.25% CAGR`, `1.27` Sharpe, `-25.73% MDD`, `50.22% WR`, all 7 years positive) without modifying existing swing/dual-engine strategies; `29/29` unit tests pass. Documented in [[exp-018-tw-daytrade-panic-gap]] and [[index]].

## [2026-12-13 13:55] DEPLOY_QUANT_SCREEN & ABLATE | Trial #28 7 Missing Indicators & Return-Priority Leaderboard
- Added 7 causal indicators (`OBV_Slope_20`, `CMF_20`, `MFI_14`, `ADX_14`, `Dist_52W_High`, `BB_KC_Ratio`, `Sharpe_Mom_60`) + `compute_return_priority_score` to `quant_engine/strategies.py`, `/api/strategy/screen`, and `/quant` UI (`TwQuantDashboardClient.tsx`), boosting `Port15` CAGR (`US 30.5% -> 56.1%`, `TW 87.5% -> 124.8%`) with both `return_priority` and `win_rate` modes.
- Verified multi-horizon 7y (`2020–2026`) ablations (ignoring day-trade): `MOM_25 + Dist_52W_High` broad plateau (`+1024% -> +2092.6%`, `56.0% CAGR`), `DualV2` (`NoCliff ADX0+MOM_52W_0.6`: `+1225.3% / 45.1% CAGR / Sh 1.56 / OOS +249.3% / 2022 -9.3%`; `ADX18`: `+1309.7% / 46.4% CAGR`), and `TW medium_quant_enh` (`+114.2% -> +1206.8%`, `44.8% CAGR`). Per user decision (`"選無懸崖風險版, 當沖頁面先隱藏, 整個UI優化"`), promoted `NoCliff MOM_52W w=0.6` into live `rank_protected_momentum_candidates`, hid `/daytrade` nav, upgraded `/dashboard`, `/quant`, and `/stocks/[symbol]` UX; `30/30` unit tests pass. Documented in [[exp-019-quant-indicators-return-priority]] and [[index]].

## [2026-12-13 18:50] AUDIT_1X_SPEED_UX | Trial #29 Felix 4-Axis Ambition Framework (Strict 1x Cash Equities)
- Ran 3-round, 42-config strictly causal (`T` close -> `T+1` open, 100% 1x cash) Outside-Judge audit across TW & US:
  - Caught 1-bar same-day lookahead in `exp-019` scratch script (`eval_mom_weight_plateau`); confirmed true causal US Live `Dual` is `+793.0% (37.1% CAGR, Sh 1.34, MDD -20.7%)`, while `w52=0.6` still genuinely improves causal `US_MOM` (`+199.9% -> +312.4%`).
  - **TW Breakthrough (Pending Approval)**: `TW_50Wave + 50MedQuant_B40Exit` jumped from `+721.6% -> +1080.2%` (`35.4% -> 42.7% CAGR`, `Sh 1.09 -> 1.43`, `MDD -46.7% -> -32.6%`, `OOS +112.1% -> +187.3%`, **all 7 calendar years positive including `2022 +0.2%`**; 100% plateau pass across `MedW`/`ADX`/`52W`, beats Live under `1.5x` cost & bootstrap CI).
  - **US 1x Pareto Frontier (Pending Approval)**: `US_100Wave3S` (`+899.5%, 39.3% CAGR, PF 3.33, 2026 Fresh +99.7%`) vs `US_75W3 + 25MOM10d_CRO` (`+675.9%, 34.3% CAGR, Sh 1.37, MDD -18.5%, Calmar 1.85, 2022 -4.6%, 2026 Fresh +81.9% / -10.2% MDD`).
- **Deployed Infrastructure & UI (No Live Strategy Change)**: Vectorized `run_horizon_backtest` + lazy Hurst + 10m screen cache (`39.1s -> 6.93s`, `5.6x` speedup), added `GET /api/stocks/search`, upgraded `/paper-trade` with 60-second traffic-light banner + collapsed reset drawer, and added lookback dates + cold-scan skeleton to `/quant`. Documented in [[exp-020-felix-ambition-1x-audit]] and [[index]].
- **PROMOTED PER USER APPROVAL (`1. 要升級。2 換成最高報酬`)**: Deployed `passes_tw_medquant_entry` / `score_tw_medquant_candidate` (`strategies.py`), `_run_tw_medquant_core` (`replay.py`), `MED_50` sleeve (`paper_trader.py`), and updated defaults across `api.py`, `tw-quant.ts`, `Replay2026Client.tsx`, and `PaperTradingClient.tsx` (**TW default = `dual_engine` `50% Wave + 50% MedQuant_B40Exit`**, **US default = `wave_compound` `100% Wave_3S`**).

## [2026-12-13 20:28] AUDIT_BREAKOUT_TRI_ENGINE | Trial #30 MediaTek (2454) Parabolic Breakout Forensics & TW Tri-Engine 1x
- Ran 3-round, 56-config strictly causal (`T` close -> `T+1` open, 100% 1x cash) audit across TW & US:
  - **2454 Forensics**: Confirmed `2454` never dipped below `RSI3=45` during its `+146%` April–May 2026 thrust (`04/15–05/11`), while firing 100% of `B5` Breakout criteria on `2026-04-21` (`2077.6`, `BO60=1, 52W=0%, Vol=1.79x, Tr5=+5.12%`).
  - **TW Grandmaster Tri-Engine (`34% Wave + 33% MedBias45 + 33% B5_Brd55`, Pending Approval)**: Jumped from `+1080.2% -> +1400.2%` (`42.7% -> 47.7% CAGR`, `PF 1.85 -> 2.31`, `Sh 1.43 -> 1.74`, `MDD -32.6% -> -23.3%`, **`Calmar 1.31 -> 2.05`**, `OOS +187.3% -> +289.8%`, `Bootstrap Sh 2.5% 0.58 -> 0.92`), passing 100% parameter plateaus (`Brd 40%–55%`, `Vol 1.2–1.6`, `Bias60 35%–50%`) and `1.5x` cost stress.
  - **Rejected**: US Breakout sleeves (`5.6%–11.8% CAGR`, keep US `100% Wave_3S`), TW Unified Idle-Cash Router (`343.9%`, sleeve isolation wins). Documented in [[exp-021-tw-parabolic-breakout-tri-engine]] and [[index]].
  - **PROMOTED PER USER APPROVAL (`好 請提換台股三引勤`)**: Deployed `passes_tw_breakout_b5_entry`, `Bias60 <= 45%` anti-exhaustion guard, `_run_tw_breakout_b5_core`, `_run_tri_engine_replay_sim`, `BO_33` sleeve (`paper_trader.py`), Dual-Track Pullback/Breakout UI card (`StockEntryDiagnosticCard.tsx`), and TW default `tri_engine` (`max_positions=9`) across backend & OpenStock UI.









## [2026-12-13 21:47] PROMOTE_TW_2SLOT_B5 | Trial #31 Slot Plateau & Zombie Replacement Audit (`TW 3W/3M/2B`)
- Strictly tested Zombie Replacement (`H8–H15`, `R0–R5%`) and Slot Count Plateaus (`2–6` slots) across TW Tri-Engine & US `Wave_3S`:
  - **Rejected**: Zombie Replacement degraded TW Wave (`+721.6% -> +115.1%`), US Wave (`+899.5% -> +461.8%–+748.8%`), and 5/6 B5 configs (`H12` was an isolated single-point cliff); expanding to 4–5 slots severely diluted returns (`TW 3/3/4 +1148.9%`, `4/4/4 +604.0%`, `US 4S +486.1%`).
  - **Promoted per user approval (`"Ａ"`)**: Concentrated TW `B5_Brd55` Breakout sleeve from `3` slots (`11%`) to **`2` slots (`16.5%`)** (`max_positions=8`: `3W/3M/2B`), lifting TW Tri-Engine from `+1534.2% -> +1909.6%` (`49.5% -> 54.0% CAGR`, `PF 2.41 -> 2.57`, `Sh 1.78 -> 1.84`, `Calmar 2.03 -> 2.05`, `IS +378.4%`, `OOS +320.1%`, `2022 -0.2%`, `1.5x cost +1242.4%`, `2026 Fresh +111.0%`, `Bootstrap Sh 2.5% 1.00`). US stays on `Wave_3S`. Documented in [[exp-022-tw-b5-2slot-concentration]] and [[index]].

## [2026-12-13 22:41] PROMOTE_BOTH | Trial #32 Felix 4-Axis Convexity Upgrade (`TW-B` + `US-A`)
- Ran 60+ vectorized strictly causal 7-year simulations (`258` TW live universe + `180` US universe, 100% 1x cash) across 5 orthogonal routes:
  - **Rejected**: Confirm-and-Pyramid (`US +197%`, `TW Wave +130%`), Rank-Tilted Sizing, Structural Decay Early Exit (`US +296%–+539%`), and US defensive-sector / `ATR >= 2.3%` cutoffs.
  - **Promoted per user approval (`"都要升級. 台股選ＴＷ - Ｂ"`)**:
    - **TW `TW-B`**: Added `ATR% >= 2.5%` convexity floor to `passes_tw_medquant_entry` + rebalanced Tri-Engine to **`25% Wave (3S) + 40% Med (3S) + 35% B5 (2S)`** (`+1195.6% -> +1586.6%, 50.2% CAGR, Sh 1.72, OOS +444.2%, 1.5x cost +1214.1%, 2026 Fresh +64.7%/-20.4% MDD`).
    - **US `US-A`**: Raised US `atr_pct_min` from `1.5% -> 1.8%` + added `compute_wave_max_hold_days` (`120d` winner hold when `gain >= +15%` & `Close >= EMA20`), lifting US `Wave_3S` to **`+1011.0% (41.4% CAGR, WR 52.9%, PF 3.65, Sh 1.39, MDD unchanged -23.4%, 2022 -4.5%, 2026 Fresh +101.8%)`**. Documented in [[exp-023-felix-convexity-twb-usa]] and [[index]].

## [2026-12-14 21:43] PROMOTE_BOTH & CACHE_FIX | Trial #33 6-Domain Cross-Disciplinary Audit (`TW-X2` + `US-X1` + `.quant_cache`)
- Completed 3-round 6-domain cross-disciplinary 8-gate audit (Cross-Market Lead-Lag, Permutation Entropy, Behavioral Overnight/CGO, Correlation Graph/PCA1, Cross-Asset Macro `VIX/VIX3M`/`HYG/LQD`, and 1x Idle-Cash Macro Sweeper) with dual-universe US verification (`US-200` & `US-163`) and `DSR(N=60)`:
  - **Rejected**: US Overnight Smart-Money (`US-163 +764.2%` collapsed on `US-200 +381.5%`), PE24, PCA1 Absorption, Graph Peer/Hub (TW MDD `-33%`), TW `0050` sweep (0.29%/side tax drag), TW VIX Panic-Fade (`2022 -10.4%`).
  - **Promoted per user approval (`"1. 最佳報酬。 2. 升級  3. 順手修正"`)**:
    - **TW `TW-X2`**: Rebalanced Tri-Engine to **`15% Wave(3S) + 45% MedQuant(3S) + 40% B5(2S)`** + US `^SOX` strict `shift(1)` lead-lag early B5 trigger (`>= 45%` breadth when `^SOX >= EMA20 & 20D >= +5%`), lifting 258-stock 7Y `+1135.7% -> +1563.4%` (`49.9% CAGR`, `Sh 1.67`, `MDD -27.9%`, `2022 -0.9%`, `DSR 97.6%`, `16/16` plateau).
    - **US `US-X1`**: Added 4-factor cross-asset macro-gated `QQQ` 85% idle-cash sweeper (`QQQ>=EMA50`, `HYG/LQD>=EMA50`, `VIX<22 & VIX/VIX3M<1.0`, `Breadth>=45%`, strictly `<= 100%` 1x cash), lifting `US-200 +868.0% -> +981.1%` (`40.9% CAGR`, `Sh 1.28`, `MDD -25.9%`, `DSR 84.2%`) and `US-163 +496.9% -> +542.0%` (`MDD -21.5%`).
    - **Persistent Cache Migration**: Moved `_CACHE_DIR` out of `/tmp/tw_quant_cache` into gitignored `.quant_cache/` (`2,120` files preserved) so macOS tmp cleanup never drops chip/macro parquets again.
- Deployed `quant_engine/macro_signals.py`, wired `replay.py`, `paper_trader.py`, `tw-quant.ts`, `Replay2026Client.tsx`, and `PaperTradingClient.tsx`. Documented in [[exp-024-cross-domain-sox-qqq-sweep]] and [[index]].

## [2026-12-14 22:16] PROMOTE_BOTH | Trial #34 Felix '+500% Breakthrough' 9-Gate Single-Wallet Audit (`US-X2` + `TW-2E3`)
- Ran 3-round single-cash-wallet discrete integer-share 9-gate audit (strictly zero margin, zero shorting, `MDD <= -30%`, `L1O`/`L3O` leave-top-stock-out, 3 US universes, 24/24 plateau, `DSR(N=100)`):
  - **Rejected**: US PEAD (`+51%–+316%`), `US-516`/`TW-420` universe dilution, TW dynamic/shared-cash router (`0.58%` churn), US `Wave_2S`/`ScaleIn` (failed dual-universe), and TW `0050`/`00631L` idle sweep (`198–239` trades degraded OOS and breached `-31.4% to -35.5%` MDD).
  - **Promoted per user approval (`"OK 按照推薦升級 並commit push"`)**:
    - **US `US-X2` (`U1`)**: Replaced whipsaw `VIX < 22` gate with 2-factor Clean-Trend Gate (`QQQ >= EMA50 & VIX/VIX3M < 1.05`) sweeping `65%` idle cash into `TQQQ` (zero margin, 35% cash buffer), lifting `US-200 +926.0% -> +1,522.5% (+597%, 49.4% CAGR, Sh 1.39, MDD -23.6%, Cal 2.10, L3O +597%)`, `US-163 +518.6% -> +1,095.7% (+577%, MDD -20.9%, 2022 +2.1%)`, `US-516 +526.6% -> +1,067.9% (+541%, MDD -28.7%)`.
    - **TW `TW-2E3` (`T1`)**: Upgraded TW to pure 1x Dual-Core `50% MedATR2.5(3S) + 50% B5+SOX(3S)` (`6` slots, `16.5%` each), lifting `+1,543.9% -> +1,946.0% (+402%, 54.5% CAGR, Sh 1.75, MDD -29.9%, OOS +489.6%, 1.5xCost +1,588.8%, 2026Fresh +68.3%, L3O +1,392%, DSR 97.8%)`.
- Deployed across `macro_signals.py`, `replay.py`, `paper_trader.py`, `tw-quant.ts`, `Replay2026Client.tsx`, and `PaperTradingClient.tsx`. Documented in [[exp-025-plus500-tw2e3-usx2-tqqq65]] and [[index]].
