# Experiment 016 (Trial #25): Wall Street Selection Upgrade — US `ATR_Rank_Bonus` (`PROMOTED`) & TW `Ret60 >= 0.80` (`ROLLED BACK ON FRESH 2026 CHECK`)

- **Date**: `2026-12-12`
- **Status**: **US `ATR_Rank_Bonus` (`PROMOTED`)** | **TW `Ret60_Rank >= 0.80` (`REJECTED / ROLLED BACK`)**
- **Cross-references**: [[exp-014-us-vpvr-opencap]], [[exp-015-jpm-wave-retention]], [[exp-012-lw-sizing-reject]]

## 1. Entry Feature Anatomy (`>=20%` Monster Waves vs `<20%` Trades)
- **US (`N=147`)**: `>=20%` winners (`n=19`) entered with mean `ATR_Pct = 5.38%` vs `3.18%` for `0–20%` mediocre trades (`RS_SPY60 +41.9%` vs `+17.9%`).
- **TW (`N=134`)**: `>=20%` winners (`n=23`) entered with mean `Ret60_Rank = 0.894` vs `0.834` (`Vol_Surge 1.66x` vs `1.47x`).

## 2. US `ATR_Rank_Bonus` (`+4.0 * clip(ATR_Pct*100, 0, 6)`) — PROMOTED
Smooth `2.0–8.0` plateau improving all 8 dimensions across IS and OOS (`+866.0% -> +899.5%`, `39.3%` CAGR, `51.4%` WR, `3.33` PF, `1.36` Sharpe, `-23.4%` MDD, `IS +217.0%`, `OOS +215.2%`), while preserving 2026 live replay (`$18,428 / +84.28%`, PF `5.48`).

## 3. Why TW `Ret60_Rank >= 0.80` Was Rolled Back (`exp-012` Discipline)
- On a continuous 7-year `2020–2026` carry simulation (`wallstreet_plateau_and_tw.py`), `Ret60_Rank >= 0.80` looked strong (`+1198.5%`, `44.6%` CAGR, `OOS +258.4%`, `2026 +178.3%`).
- However, independent fresh-start **`2026-01-01` causal replay verification** (`replay.py`) caught a severe drop from **`206,412 NTD (+106.41%, WR 57.14%, PF 2.59)`** down to **`140,435 NTD (+40.44%, WR 52.94%, PF 1.99)`** because `Ret60_Rank >= 0.80` blocked early-Jan 2026 turnaround leaders (`6510` at `0.753`, `2454` at `0.575/0.753`, `2059` at `0.671`) before their main rallies.
- Per [[exp-012-lw-sizing-reject]] safety gate, rolled back `TW Ret60_Rank >= 0.80` immediately (`passes_wave_entry_gate` returns `True`), keeping TW on the verified [[exp-015-jpm-wave-retention]] `CurATR + EMA20_Veto` strategy (`+106.41%` YTD).
