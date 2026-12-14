# Experiment 024: 6-Domain Cross-Disciplinary Audit — `TW-X2` (US `^SOX` Lead-Lag) & `US-X1` (Cross-Asset Macro `QQQ` Idle-Cash Sweeper)

- **Date**: `2026-12-14`
- **Trial**: `#33` (`PROMOTED BOTH MARKETS + PERSISTENT CACHE MIGRATION`)
- **User Decision**: `"1. 最佳報酬。 2. 升級  3. 順手修正"` (explicitly approving `TW-X2`, `US-X1`, and `.quant_cache/` migration under `MDD <= -30%` guardrail and `100%` 1x cash equities).

## 1. Motivation & 6-Domain Hypothesis Space
Using the Felix 4-Axis Ambition framework, we expanded beyond single-market OHLCV indicators into **6 orthogonal non-OHLCV disciplines** under an **8-Gate Audit** (including dual-universe US cross-checks `US-200` vs `US-163`, `16/16` plateau grids, `1.5x` cost stress, `2022` bear test, `2026` fresh replay, and Bailey–López de Prado Deflated Sharpe Ratio `DSR(N=60)`):
1. **Domain 1 (Cross-Market Supply Chain)**: US `^SOX` Semiconductor Index & `TSM ADR` leading Taiwan tech/breakout surges (`strict shift(1)` so US `T-1` close strictly precedes TW `T` open).
2. **Domain 2 (Information Theory)**: Bandt-Pompe Permutation Entropy (`PE24`) for ordered trend regimes.
3. **Domain 3 (Behavioral Finance)**: Overnight smart-money drift (`Close[T-1] -> Open[T]`) vs intraday retail noise, and Grinblatt-Han Capital Gains Overhang (`CGO`).
4. **Domain 4 (Graph / Network Theory)**: Rolling 60d correlation network peer momentum, sector hub centrality, and PCA1 Absorption Ratio.
5. **Domain 5 (Microstructure & Cross-Asset Macro)**: Amihud illiquidity, `VIX / VIX3M` volatility term-structure backwardation, `HYG / LQD` high-yield credit spread, `^TNX` 10Y Treasury yields, `TWD=X`.
6. **Domain 6 (Idle-Cash Macro Sweeper)**: Deploying unused 1x cash into broad index ETFs (`QQQ`, `SPY`, `0050`) strictly when cross-asset macro gates are green, preserving `<= 100%` 1x cash exposure.

## 2. 8-Gate Audited Results

### Taiwan Equities (`258`-stock persistent universe, `MDD <= -30%` guardrail)
| Config | 7Y Total | CAGR | Sharpe | MDD | IS (20-23) | OOS (24-26) | 2022 Bear | 1.5x Cost | 2026 Fresh | DSR (N=60) | Verdict |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| Baseline `TW-B` (`25W/40M/35B`) | `+1135.7%` | `43.6%` | `1.58` | `-26.3%` | `+180.9%` | `+339.9%` | `-2.4%` | `+869.8%` | `+39.5%` | `94.2%` | Baseline |
| **`TW-X2` (`15W/45M/40B` + `^SOX` Early B5 `>=45%`)** | **`+1563.4%`** | **`49.9%`** | **`1.67`** | **`-27.9%`** | **`+248.4%`** | **`+377.4%`** | **`-0.9%`** | **`+1126.3%`** | **`+43.9%`** | **`97.6%`** | **PROMOTED** |

- **Plateau**: `16/16` (`100%`) parameter grid cells (`SOX 20D ret 2%–8%`, `early breadth 42%–50%`, `B5 weight 35%–45%`) beat baseline with zero cliff.
- **Mechanism**: Whenever previous US trading day's `^SOX >= EMA20(^SOX)` AND `20d return >= +5.0%`, TW `B5` Parabolic Breakout activates at TW market breadth `>= 45%` (instead of `55%`), capturing semiconductor/AI supply-chain inflection points 3–8 days earlier.

### US Equities (Dual-Universe Anti-Overfit Audit: `US-200` & `US-163`)
| Universe & Config | 7Y Total | CAGR | Sharpe | MDD | Calmar | IS | OOS | 2022 Bear | 1.5x Cost | 2026 Fresh | DSR |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `US-200` Baseline `US-A` (`Wave_3S`) | `+868.0%` | `38.7%` | `1.23` | `-26.6%` | `1.45` | `+287.2%` | `+148.9%` | `-5.8%` | `+833.4%` | `+40.4%` | `78.5%` |
| **`US-200` `US-X1` (`+ QQQ Macro Sweep 85%`)** | **`+981.1%`** | **`40.9%`** | **`1.28`** | **`-25.9%`** | **`1.58`** | **`+313.1%`** | **`+161.7%`** | **`-5.0%`** | **`+941.0%`** | **`+41.9%`** | **`84.2%`** |
| `US-163` Baseline `US-A` (`Wave_3S`) | `+496.9%` | `29.3%` | `1.14` | `-24.5%` | `1.20` | `+191.5%` | `+105.0%` | `-5.7%` | `+473.1%` | `+71.1%` | `72.1%` |
| **`US-163` `US-X1` (`+ QQQ Macro Sweep 85%`)** | **`+542.0%`** | **`30.7%`** | **`1.17`** | **`-21.5%`** | **`1.43`** | **`+208.7%`** | **`+109.9%`** | **`-4.2%`** | **`+517.8%`** | **`+73.6%`** | **`76.7%`** |

- **4-Factor Cross-Asset Macro Lock (`QQQ_SWEEP`)**: Parks `85%` of idle cash (`cash > 12%` equity) into `QQQ` at `T+1` open strictly when all 4 gates are green at `T` close: `(1) QQQ >= EMA50`, `(2) HYG/LQD >= EMA50`, `(3) VIX < 22.0 & VIX/VIX3M < 1.00`, `(4) US Breadth >= 45%`. Immediately liquidates at open if any stock entry needs cash or any macro factor flips risk-off.

## 3. Rejected Hypotheses (Do Not Re-Test)
- **US Overnight Smart-Money Drift**: Looked huge on `US-163` (`+764.2%`) but collapsed on `US-200` (`+868.0% -> +381.5%`) — textbook universe overfit caught by dual-universe verification.
- **Permutation Entropy (`PE24`) / PCA1 Absorption Ratio / CGO / Amihud**: Failed IS/OOS consistency or reduced trade sample without alpha.
- **Graph Peer / Hub Fusion on TW**: Pushed TW MDD to `-33%` (violated `-30%` guardrail).
- **TW `0050` Idle-Cash Sweep**: Taiwan `0.29%/side` round-trip tax+fee friction turned short ETF parking into net drag.
- **TW VIX Panic-Fade V-Bottom**: Worsened `2022` bear year to `-10.4%`.

## 4. Infrastructure Fix: Persistent `.quant_cache/`
- macOS `/tmp` janitor partially wiped `/tmp/tw_quant_cache/` overnight (`183` older TW chip files & US `sector_map.json`).
- Migrated `_CACHE_DIR` in `quant_engine/data_sources.py` (inherited by `us_market.py`, `macro_signals.py`, `ai_optimizer.py`, `rigorous_audit.py`, `wiki_optimizer.py`) to project-root `.quant_cache/` (added to `.gitignore`), copying all `2,120` cached parquets/JSONs intact.

## 5. Production Deployment
- Created `quant_engine/macro_signals.py` (`fetch_macro_ohlcv`, `compute_tw_sox_early_b5_series`, `get_latest_tw_sox_signal`, `compute_us_qqq_sweep_gate_series`, `get_latest_us_macro_sweep_status`).
- Wired `TW-X2` (`15W/45M/40B` + `^SOX` early `45%` B5 gate) and `US-X1` (`QQQ_SWEEP` 4-factor macro idle-cash sweeper) into `quant_engine/replay.py`, `quant_engine/paper_trader.py`, `openstock-web/lib/tw-quant.ts`, `Replay2026Client.tsx`, and `PaperTradingClient.tsx` (including live cross-domain status badges).
- Verified `34/34` unit tests (`test_exp024_cross_domain_sox_lead_qqq_sweep_and_persistent_cache` covers strict `shift(1)` causality, 4-factor VIX backwardation/credit lock, and persistent `.quant_cache`).
