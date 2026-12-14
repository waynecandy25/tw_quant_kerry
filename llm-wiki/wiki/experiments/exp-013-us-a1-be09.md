# Experiment 013 (Trial #20): US Equities Upgrade to `A1_BE0.9` (`0.9 ATR` Breakeven Ratchet) — PROMOTED FOR US ONLY

- **Date**: `2026-12-12`
- **Status**: **`PROMOTED (US ONLY)`** | **`TW UNCHANGED (C0 1.2 ATR)`**
- **Cross-references**: [[exp-009-wave-compound-c0]], [[exp-011-us-dual-market]], [[exp-012-lw-sizing-reject]], [[breakeven-ratchet]]

## Hypothesis
Lowering the `wave_compound` breakeven ratchet trigger from `+1.2 ATR` (`C0_base`) to `+0.9 ATR` (`A1_BE0.9`) eliminates the `0.9–1.19 ATR` giveaway trap on US zero-tax/low-slippage equities (`10 bps` round-trip), improving risk-adjusted return and drawdown without forcing early exit on Taiwan stocks (`0.771%` conservative round-trip tax/commission friction).

## Strictly Causal 7-Year (`2020–2026`) Out-of-Sample Evaluation
No future data used; same `C0` (`3 × 33%`, `Sector >= 65%`, `ER20 >= 0.20`, `Breadth >= 40%`, Regime Chandelier `3.2 / 2.2 ATR`, `max_hold = 60d`) rules:

### US Universe (`180` Equities, `10 bps` RT Slippage, `0` Tax)
| Variant | Total Return | CAGR | Win Rate | PF | Sharpe | MDD | Trades |
|---|---:|---:|---:|---:|---:|---:|---:|
| `C0_base (BE 1.2 ATR)` | `+494.7%` | `29.3%` | `49.6%` | `2.34` | `1.09` | `-23.5%` | `137` |
| **`A1_BE0.9 (BE 0.9 ATR)`** | **`+526.6%`** | **`30.2%`** | `48.7%` | **`2.51`** | **`1.15`** | **`-21.3%`** | `150` |

- **Year-by-Year US Breakdown (`C0_base` -> `A1_BE0.9`)**:
  - `2020`: `+43.2%` -> `+47.7%`
  - `2021`: `+64.5%` -> `+51.1%`
  - `2022`: `-5.7%` -> `-5.1%`
  - `2023`: `+28.8%` -> `+29.4%`
  - `2024`: `-9.5%` -> `-6.8%`
  - `2025`: `+24.7%` -> `+33.3%`
  - `2026`: `+84.1%` -> `+84.0%`

### Taiwan Universe (`220` Equities, `0.771%` Conservative Cost) — Rejected for TW
| Variant | Total Return | CAGR | Win Rate | PF | Sharpe | MDD | Trades |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`C0_base (BE 1.2 ATR)`** | **`+129.7%`** | **`12.7%`** | **`44.0%`** | **`1.36`** | **`0.55`** | `-52.4%` | `141` |
| `A1_BE0.9 (BE 0.9 ATR)` | `+52.1%` | `6.2%` | — | — | `0.36` | — | — |

## Decision & Implementation
Per user approval (`"好 美股換成Ａ1"`):
1. **US (`market == "us"`)**: Promoted `wave_compound` breakeven ratchet trigger from `1.2 ATR` to `0.9 ATR` across `paper_trader.py` (`_wave_be_atr`), `replay.py`, `ai_optimizer.py` (new US baseline), and `PaperTradingClient.tsx`.
2. **Taiwan (`market == "tw"`)**: Preserved `1.2 ATR` breakeven trigger unchanged (`C0_base`).
