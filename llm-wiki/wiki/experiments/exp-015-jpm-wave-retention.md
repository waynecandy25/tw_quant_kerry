# Experiment 015 (Trial #24): JPM Post-Exit Wave Retention — US `NoSqz >= 15%` & TW `CurATR + EMA20_Veto` (`PROMOTED`)

- **Date**: `2026-12-12`
- **Status**: **`PROMOTED (BOTH MARKETS)`** | US: `EntATR + NoSqz >= 15%` | TW: `CurATR + EMA20_Veto`
- **Cross-references**: [[exp-009-wave-compound-c0]], [[exp-013-us-a1-be09]], [[exp-014-us-vpvr-opencap]]

## 1. Forensic Post-Exit MFE Diagnosis (`2020–2026`)
Measured 20-bar and 40-bar post-exit upside on every closed trade:
- **US (`N=150`)**: `BE_STOP` accounted for `46` exits (`avg -1.50%`, `26.09%` surged `>=20%` within 40 bars), and tightening `3.2 -> 2.2 ATR` on breadth dips `<55%` truncated leaders like `PLTR` (`+36.8% -> +102.3%` post-40d) and `GOOGL` (`+20.2% -> +37.0%`).
- **TW (`N=137`)**: `TRAIL_3.2` (`51.85%`), `TRAIL_2.2` (`52.38%`), and `TIME_60D` (`54.55%`) frequently exited right before `>=20%` follow-on surges because `entry_atr` froze day-1 volatility and single red bars shook out institutional `投信` grinding trends.

## 2. Strictly Causal Ablations & Plateau (`2020–2023 IS` / `2024–2026 OOS`)

### US Equities (`180` stocks, `A1_BE0.9 + VPVR + Open<=7%` base)
- **Rejected**: `Confirm2` (`+223.3%`), `EMA20_Veto` (`+203.1%`), `SoftBE` (`+404.1%`), `BE 1.5` (`+368.2%`), `CurATR_Trail` (`+443.5%`), `EMA50_Ride` (`+332.8%`), `ReenterLeader` (`+93.3%`, MDD `-43.1%`).
- **Promoted (`NoSqz >= 15%` with `EntATR`)**: Once unrealized peak gain `>= 15%`, maintain `3.2 ATR` Chandelier even when `breadth < 55%` (broad plateau `8%–25%` beats baseline everywhere):

| Variant | Total | CAGR | WR | PF | Sharpe | MDD | `IS 20–23` | `OOS 24–26` | `2026` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `US BASE_LIVE` | `+669.2%` | `34.1%` | `50.7%` | `2.82` | `1.25` | `-21.1%` | `+213.9%` | `+145.0%` | `+113.8%` |
| `NoSqz >= 10%` | `+795.1%` | `37.1%` | `49.3%` | `3.09` | `1.31` | `-24.0%` | `+207.7%` | `+190.9%` | `+114.5%` |
| **`NoSqz >= 15%` (`PROMOTED`)** | **`+866.0%`** | **`38.6%`** | **`51.0%`** | **`3.26`** | **`1.35`** | `-23.5%` | `+211.0%` | **`+210.6%`** | **`+122.3%`** |
| `NoSqz >= 20%` | `+858.7%` | `38.5%` | `50.3%` | `3.19` | `1.34` | `-23.5%` | `+212.5%` | `+206.8%` | `+122.3%` |

### Taiwan Equities (`220` stocks, `0.771%` conservative RT cost)
- **Promoted (`CurATR + EMA20_Veto`)**: Trail with rolling `cur_atr` instead of frozen `entry_atr`, and once peak gain `>= +1.5 ATR`, veto Chandelier/BE exits while `Close >= EMA_20` (intraday `-3.0 ATR` catastrophe and `60d` max hold unchanged):

| Variant | Total | CAGR | WR | PF | Sharpe | MDD | `IS 20–23` | `OOS 24–26` | `2026` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `TW BASE (EntATR)` | `+173.3%` | `15.6%` | `42.3%` | `1.41` | `0.64` | `-56.8%` | `+109.6%` | `+30.4%` | `+79.0%` |
| `TW CurATR` | `+367.4%` | `24.9%` | `46.2%` | `1.78` | `0.88` | **`-41.0%`** | `+138.1%` | `+96.3%` | `+108.2%` |
| **`TW CurATR + EMA20_Veto` (`PROMOTED`)** | **`+721.6%`** | **`35.5%`** | **`45.5%`** | **`1.94`** | **`1.09`** | **`-46.7%`** | **`+287.4%`** | **`+112.1%`** | **`+129.1%`** |

## 3. Shared Production Implementation
Centralized via `compute_wave_trail_params` & `should_veto_wave_stop_by_ema20` in `strategies.py`, reused across `paper_trader.py`, `replay.py`, and `ai_optimizer.py`.
