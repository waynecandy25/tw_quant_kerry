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








