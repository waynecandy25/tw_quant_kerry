# Experiment 010 — Bear-Pocket 1-Slot Leader (`Breadth 20%–40%`) Stress Audit (Trial #17 — `REJECTED`)

Related: [[index]], [[exp-009-wave-compound-c0]], [[exp-006-all100-hot-sector]], [[wilson-lower-bound]], [[taiwan-microstructure]]
Raw Artifact: `llm-wiki/raw/run_013_bear_pocket_is.json` (**Trial #17**, `2019-07-01 ~ 2023-12-31` In-Sample, `211` stocks + FinMind 7y chips, `0.771%` conservative costs)

## 1. Hypothesis Tested
When market breadth sits in `20%–40%` (such as `2026-12-09` at `25.0%`), could opening **at most 1 narrow slot (`33%` or `20%`)** strictly for ultra-strong institutional leaders (`Ret60_Rank >= 0.65/0.80/0.90`, `Vol_Surge >= 1.15–1.30`, `Sector_Rank >= 0.65–0.80`, `Trust_20D > 0`, `Efficiency_20 >= 0.20–0.25`, OU pullback) capture decoupled sector leaders without damaging `2022` bear survival or portfolio MDD?

## 2. Controlled Results (`2019–2023` In-Sample, `1,089` Trading Days; `237` Days `< 40%` Breadth)

| Variant | Trades ($n$) | WR | PF | CAGR | Total | MDD | Sharpe | `2022` Bear | Pocket ($n$ / WR / LB / PnL) | Verdict |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| **`C0. Baseline (Breadth >= 40%)`** | **75** | **45.3%** | **2.12** | +34.0% | +268.8% | -36.8% | 1.18 | **+3.59%** | `0` | **`KEEP`** |
| `B1. 30–40% 1×33% (Ret60>=80%, Vol>=1.2)` | 79 | 44.3% | 2.11 | +34.8% | +278.0% | -34.9% | 1.18 | +0.91% | `6` / `33.3%` / `11.7%` / `+24,678` | `REJECTED` |
| `B2. 25–40% 1×33% (Ret60>=80%, Vol>=1.2)` | 79 | 44.3% | 2.11 | +34.8% | +278.0% | -34.9% | 1.18 | +0.91% | `6` / `33.3%` / `11.7%` / `+24,678` | `REJECTED` |
| `B3. 25–40% 1×20% (1.8 ATR Trail)` | 79 | 44.3% | 2.14 | +34.9% | +279.5% | -34.1% | 1.19 | +1.25% | `6` / `33.3%` / `11.7%` / `+36,989` | `REJECTED` |
| `B4. 20–40% 1×33% (Top 10% Ret60>=90%)` | 78 | 44.9% | 2.18 | +36.3% | +297.9% | **-37.9%** | 1.22 | +11.30% | `5` / `40.0%` / `14.3%` / `+113,690` | `REJECTED` (1-trade fluke) |
| `B5. 30–40% 1×33% (Std Leader 65%)` | 79 | 44.3% | 2.11 | +34.8% | +278.0% | -34.9% | 1.18 | +0.91% | `6` / `33.3%` / `11.7%` / `+24,678` | `REJECTED` |
| `B6. 25–40% 1×33% (Std Leader 65%)` | 81 | 43.2% | 2.12 | +36.2% | +296.4% | -30.4% | 1.21 | **-0.49%** | `7` / `42.9%` / `18.6%` / `+317,853` | `REJECTED` (2022 negative) |

## 3. Why All 6 Bear-Pocket Variants Were Rejected (Anti-Illusion Audit)
1. **Severe Small-Sample Trap (`n = 5–7` over 4.5 years)**: Across `237` weak-breadth trading days (`< 40%`), strict leader + institutional + OU pullback triggers only occurred `5–7` times in 4.5 years, with raw pocket WR **`33.3%–42.9%`** and [[wilson-lower-bound]] **`11.7%–18.6%`**.
2. **Systematic `2022` Bear Degradation**: In the actual `2022` bear market, `B1/B2/B3/B5` went **`0/3`** on pocket entries (`3036 -1.81%`, `1590 -0.06%`, `3491 -0.77%`), dragging `2022` return down from **`+3.59%` to `+0.91% / +1.25%`**; `B6` turned `2022` negative (`-0.49%`).
3. **Single-Outlier Illusion in `B4` & `B6`**: `B4` (`n=5`) owed `+202,710` (`>100%` of its net pocket PnL) to a single biotech outlier (`6446` on `2022-05-26`) while worsening overall MDD (`-36.8% -> -37.9%`); `B6` owed `+231,259` to one `2021-10` dip (`6531`), a bull-market year.
4. **Conclusion**: Keep the `40%` `Breadth` safety gate intact in `strategies.py` and `paper_trader.py`. Neither `2024–2025` Sealed OOS nor `2026` was touched for these rejected variants.
