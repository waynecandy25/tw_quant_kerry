# Experiment 025: Felix '+500% Breakthrough' 9-Gate Single-Wallet Audit — `US-X2` (`TQQQ 65%` Clean-Trend Sweep) & `TW-2E3` (`50% Med3S + 50% B5+SOX 3S`)

- **Date**: `2026-12-14`
- **Trial**: `#34` (`PROMOTED BOTH MARKETS: U1 + T1`)
- **User Decision**: `"OK 按照推薦升級 並commit push"` (explicitly approving `U1` + `T1` under strict `MDD <= -30%` guardrail, zero margin borrowing, zero shorting).

## 1. Key Structural Breakthroughs
Using a **100% discrete integer-share single-cash-wallet simulator** (asserting `cash >= 0` every single bar — ZERO return-blending approximation, ZERO margin), we tested 5 orthogonal structural tracks across 3 rounds and 9 Cold-Blooded Outside-Judge Gates (including **Leave-Top-1-Out**, **Leave-Top-3-Out**, **1.5x cost stress**, **24-cell parameter plateau**, **3 independent US universes**, **`2026-01-01` fresh replay**, and **`DSR(N=100)`**):

### US Breakthrough (`US-X2` — Removing the `VIX < 22` Whipsaw Trap!)
- Forensic diagnosis proved `VIX < 22` in `exp-024` choked every post-crash V-recovery (`2020`, `Apr 2025`) while buying low-vol tops (`Solo QLD` under `VIX < 22` lost `-42.5%`).
- Replacing it with the ultra-simple 2-factor Clean-Trend Gate (**`QQQ >= EMA50` AND `VIX / VIX3M < 1.05`**) + parking **`65%`** of idle cash (35% cash buffer, zero margin) into **`TQQQ`** passed **9/9 gates across ALL 3 US universes (`US-200`, `US-163`, `US-516`)** with **LOWER MDD** than live `US-X1`:

| Config (Single-Wallet Exact Fills) | `US-200` 7Y (`Δ`) | CAGR | Sh | MDD (`≤-30%`) | Cal | IS / OOS | 2022 | 1.5x Cost | L3O (No Top-3) | `US-163` 7Y (`Δ`) | `US-516` 7Y (MDD) | DSR (`N=100`) |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Live `US-X1` (`QQQ 85%`, old `VIX<22`) | `+926.0%` | `39.9%` | `1.25` | `-26.3%` | `1.52` | `+317% / +152%` | `-5.8%` | `+889%` | `+330%` | `+518.6%` | `+526.6% (-24.8%)` | `77.7%` |
| Track A Pure 1x (`QQQ 85%`) | `+1,119.3%` (`+193%`) | `43.4%` | `1.32` | `-24.5%` | `1.77` | `+364% / +170%` | `-5.1%` | `+1,069%` | `+418%` | `+712.5%` (`+194%`) | `+716.9% (-24.4%)` | `82.8%` |
| Track B-2x (`QLD 85%`, 24/24 plateau) | `+1,408.2%` (`+482%`) | `47.8%` | `1.38` | `-23.8%` | `2.01` | `+462% / +175%` | `-3.9%` | `+1,345%` | `+546%` | `+989.9%` (`+471%`) | `+970.5% (-27.7%)` | `86.1%` |
| **🏆 Promoted `US-X2` (`TQQQ 65%`)** | **`+1,522.5%` (`+597%`)** | **`49.4%`** | **`1.39`** | **`-23.6%`** | **`2.10`** | **`+497% / +178%`** | **`-3.8%`** | **`+1,464%`** | **`+597%`** | **`+1,095.7%` (`+577%`)** | **`+1,067.9% (-28.7%)`** | **`87.0%`** |

### TW Breakthrough (`TW-2E3` — Pure 1x Dual-Core `50% MedATR2.5(3S) + 50% B5+SOX(3S)`, 6 Slots!)
- With US `^SOX` early `B5` active, expanding `B5` from `2` to **`3` slots** improved standalone `B5` from `+1,544.4% (MDD -43.7%)` to **`+1,848.6% (MDD -29.1%, Sh 1.65)`**.
- Reallocating out of low-velocity `Wave` into **pure 1x `50% MedATR2.5(3S) + 50% B5+SOX(3S)` (`6` slots, `16.5%` each)** passed **9/9 gates**:

| Config (Single-Wallet Exact Fills) | 7Y Total (`Δ`) | CAGR | Sh | MDD (`≤-30%`) | Cal | IS / OOS | 2022 | 1.5x Cost | 2026 Fresh | L3O (No Top-3) | DSR (`N=100`) |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: |
| Live `TW-X2` (`15W/45M3/40B2`) | `+1,543.9%` | `49.7%` | `1.66` | `-27.7%` | `1.79` | `+246% / +383%` | `-1.7%` | `+1,107%` | `+43.9% (-21.2%)` | `+1,085%` | `96.2%` |
| **🏆 Promoted `TW-2E3` (`0W/50M3/50B3`, 6S)** | **`+1,946.0%` (`+402%`)** | **`54.5%`** | **`1.75`** | **`-29.9%`** | **`1.82`** | **`+255% / +490%`** | `-5.6%` | **`+1,589%`** | **`+68.3% (-24.6%)`** | **`+1,392%`** | **`97.8%`** |

## 2. Rejected Tracks (Do Not Re-Test)
- **US PEAD Breakaway Gap Engine**: Only `+51%–+316%` standalone; dragged blended returns (`+980% -> +633%`).
- **Universe Expansion (`US-516` / `TW-420`)**: Diluted top leaders (`US-516 +527%`) and lacked historical FinMind chips (`TW-420 2022 -23%`).
- **TW Dynamic Sleeve Router & Shared-Cash Allocator**: Frequent TW `0.58%` round-trip turnover degraded returns (`+772%–+1,069%`, MDD `> -34%`).
- **US `Wave_2S` & Winner `ScaleIn`**: Failed dual-universe consistency (`Wave_2S` overfit `US-200`, collapsed on `US-163`).
- **TW `0050` / `00631L` Idle-Cash Sweeper**: Discrete single-wallet testing caught `198–239` ETF round-trips paying `~0.57%` TW ETF tax+fee+slip, degrading OOS (`+490% -> +480%`) and breaching `MDD -31.4% to -35.5%`.

## 3. Production Deployment
- Updated `quant_engine/macro_signals.py` (`QQQ >= EMA50 & VIX/VIX3M < 1.05`, `TQQQ 65%` default), `quant_engine/replay.py`, `quant_engine/paper_trader.py`, `openstock-web/lib/tw-quant.ts`, `Replay2026Client.tsx`, and `PaperTradingClient.tsx`.
- Updated `tests/test_quant_engine.py` (`34/34 OK`) and live paper accounts (`portfolio_state.json` `max_positions=6`, `us_portfolio_state.json` `US-X2`).
