# Experiment 005 — Hot-Sector / Non-Top40 (Ranks 41–100) vs. Top-40 Baseline (2019–2023 In-Sample)

Related: [[index]], [[exp-004-sealed-oos]], [[taiwan-microstructure]], [[winrate-vs-payoff-duality]], [[wilson-lower-bound]], [[short-ou-reversion]], [[medium-pullback-trend]], [[long-structural-trend]]
Raw Artifacts: `llm-wiki/raw/run_005_hot_sector_is.json`, `llm-wiki/raw/trial_registry.json` (**Trial #9**)

## 1. Research Question & Causal Constraints
Does abandoning the Top-40 most liquid Taiwan stocks (`Rank 1–40`) in favor of mid-cap or "hot-sector" momentum stocks (`Rank 41–100`, or causal `Ret60_Rank >= 0.65` + `Vol_Surge >= 1.15`) improve win rate or Profit Factor?

To avoid backtest hallucination:
1. **Sealed OOS `2024–2026` (`sealed_oos_lock.json`) was untouched.** All tests below run strictly inside **`2019-01-01 ~ 2023-12-31` In-Sample**.
2. **"Hot stocks" are defined causally at day $t$** via cross-sectional 60-day return percentile (`Ret60_Rank`), 10d/60d volume surge (`Vol_Surge`), and volatility (`ATR%`), never via ex-post 2024–2026 theme labels (AI/CPO/heavy electric).
3. **Two cost tiers** under [[taiwan-microstructure]]: `CONSERVATIVE_COSTS` (`15 bps/side`, `0.771%` round-trip) and `MIDCAP_STRESS_COSTS` (`25 bps/side`, `0.971%` round-trip) for thinner mid-cap order books.
4. **Universe survivorship caveat**: `fetch_liquid_tw_universe(100)` reflects current top-100 liquidity (creating a mild favorable tailwind for 2019–2023 mid-cap survivors such as `3231`, `3324`, `3715`, `6446`).

## 2. Controlled Results (`2019–2023` In-Sample, `98` Valid Stocks: `40` Top-40, `58` Rank 41–100)

| Variant | Syms | Trades ($n$) | WR | Wilson LB | PF | Avg Net | Binomial $p$ | 2020 COVID (WR/PF) | 2022 Bear (WR/PF) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `A. Top 40 Baseline (Short)` | 40 | 253 | **65.22%** | 60.15% | **1.20** | +0.32% | 0.00000 | 59.1% / 1.90 | 56.2% / 0.59 |
| `B. Non-Top40 Rank 41-100 (Short)` | 58 | 386 | 60.88% | 56.73% | 1.01 | +0.00% | 0.00001 | 69.7% / 0.93 | 48.7% / 0.59 |
| `C. Non-Top40 + Hot Ret60>=65% (Short)` | 58 | 197 | 63.96% | 58.18% | 1.10 | +0.20% | 0.00005 | 63.6% / 0.73 | 50.0% / 0.71 |
| `D. Non-Top40 + Hot + Vol>=1.15 (Short)` | 58 | 123 | 65.04% | 57.71% | 1.11 | +0.22% | 0.00054 | 60.0% / 0.65 | 60.0% / 0.91 |
| `E. All 100 + Hot + Vol>=1.15 (Short)` | 98 | 208 | 65.38% | 59.79% | 1.09 | +0.18% | 0.00001 | 63.6% / 1.01 | **66.7% / 1.38** |
| `F. All 100 + ATR%>=2.2% (Short)` | 98 | 440 | **66.14%** | **62.34%** | 1.14 | +0.25% | 0.00000 | 63.6% / 1.04 | 62.9% / 0.80 |
| `G. Non-Top40 + ATR%>=2.2% (Short)` | 58 | 227 | 65.20% | 59.85% | 1.06 | +0.12% | 0.00000 | 56.2% / 0.63 | 63.6% / 0.86 |
| `H. Non-Top40 Stress 25bps (Short)` | 58 | 385 | 58.70% | 54.53% | **0.90** | **-0.20%** | 0.00037 | 66.7% / 0.81 | 47.5% / 0.49 |
| `I. Non-Top40 Hot Stress 25bps (Short)` | 58 | 196 | 63.78% | 57.98% | 1.01 | +0.01% | 0.00007 | 63.6% / 0.66 | 50.0% / 0.64 |
| `J. Top 40 (Medium)` | 40 | 362 | 39.23% | 35.10% | 1.18 | +0.78% | 0.99999 | 66.7% / 10.11 | 11.1% / 0.07 |
| `K. Non-Top40 Rank 41-100 (Medium)` | 58 | 527 | 40.80% | 37.33% | 0.94 | -0.16% | 0.99999 | 50.0% / 3.17 | 27.9% / 0.33 |
| `L. Non-Top40 + Hot Ret60>=65% (Medium)` | 58 | 267 | 40.82% | 35.99% | 0.85 | -0.55% | 0.99892 | 52.6% / 3.45 | 30.9% / 0.39 |
| `M. Top 40 (Long)` | 40 | 350 | 32.29% | 28.32% | 1.05 | +0.64% | 1.00000 | 51.9% / 3.78 | 11.5% / 0.02 |
| `N. Non-Top40 Rank 41-100 (Long)` | 58 | 492 | 35.16% | 31.71% | 1.21 | +1.16% | 1.00000 | 39.0% / 3.70 | 25.8% / 0.17 |
| `O. Non-Top40 + Hot Ret60>=65% (Long)` | 58 | 292 | 33.56% | 29.19% | 1.19 | +1.27% | 1.00000 | 41.4% / 3.82 | 29.2% / 0.25 |

Supplementary Top-39 pure ablation (`2019–2023`, `15 bps/side`):
- `Baseline (All Top-39)`: `n=254`, WR `66.54%`, PF `1.27`
- `Hot Momentum (Ret60 Top 40%)`: `n=157`, WR `68.15%`, PF `1.17`
- `Extreme Hot (Ret60 Top 25%)`: `n=112`, WR `68.75%`, PF `1.08`
- `High Volatility (ATR% >= 2.2%)`: `n=213`, WR **`68.54%`**, PF **`1.30`**
- `Non-Hot Cool (Ret60 < 60%)`: `n=103`, WR `64.08%`, PF `1.39`

## 3. Mathematical Interpretation & Verdict (`REJECTED` as Wholesale Replacement)
1. **Unfiltered `Rank 41–100` hurts both WR and PF**: Short-term WR drops from `65.22%` to `60.88%`, PF collapses from `1.20` to `1.01` (`0.90` at realistic `25 bps` mid-cap slippage), despite favorable survivor selection.
2. **Causal Hot-Sector filtering repairs WR, not PF**: Requiring `Ret60_Rank >= 0.65` + `Vol_Surge >= 1.15` restores `Short` WR to `65.04%`–`65.38%` and sharply improves **2022 Bear survival (`66.7%` WR, `1.38` PF on `E`)**, yet still trails `Top 40` on overall PF (`1.09–1.11` vs `1.20`) because overextended hot stocks suffer sharper breakdown tails when narrative hype ends.
3. **Volatility (`ATR% >= 2.2%`) beats Momentum Chasing for OU Mean-Reversion**: Filtering out slow low-beta financials/telecoms (`ATR% < 2.2%`) inside liquid names raises both WR (`66.54% -> 68.54%`) and PF (`1.27 -> 1.30`) by ensuring rebounds cover Taiwan's `0.771%` conservative cost floor without adding crowded crash risk.
4. **Medium/Long Horizons remain < 50% WR regardless of universe**: `Non-Top40` raises `Long` average trade payoff (`+0.64% -> +1.16%`, PF `1.05 -> 1.21`), but WR remains `33.56%–40.82%` and 2022 bear WR is `25.8%–30.9%`.
