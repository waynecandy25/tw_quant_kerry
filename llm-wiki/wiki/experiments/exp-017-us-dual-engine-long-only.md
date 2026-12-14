# EXP-017: US 4-Desk Study & Promoted Long-Only Dual Engine (`Blend_75Base10+25Mom`)

**Status**: `PROMOTED US DEFAULT` (`dual_engine`: `75% wave_compound` + `25% ProtLongMom_Biwk`, unlevered, 100% long-only `禁止放空`)  
**Policy Constraints**: Strictly causal (`2020–2023 IS` / `2024–2026 OOS`), `0` shorting (`禁止放空`), `5bps` slippage, explicit user approval (`"說錯了 是2"`).

## 1. 4-Desk Debate Findings (2020–2026 Causal Backtests)

| Candidate | Total% | CAGR% | Sharpe | MDD% | IS 20–23 | OOS 24–26 | Notes |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| `0_BASE_LIVE_US` | 899.5% | 39.3% | 1.36 | -23.4% | +217.0% | +215.2% | Weakest in 2024 (`+12.0%`) |
| `1_DeskA_RSI2_Solo` | 88.0% | 9.5% | 0.56 | -40.4% | +83.6% | +2.4% | Short mean-reversion failed |
| `3_DeskB_Wave+Short` | 668.8% | 34.1% | 1.16 | -31.5% | +156.1% | +200.2% | Shorting hurt 2022 (`-17.1%`) — rejected |
| `5_DeskC_Pyramid50` | 949.5% | 40.3% | 1.30 | -23.0% | +271.8% | +182.3% | Weaker OOS vs `BASE` |
| `ProtLongMom_Biwk` | 562.5% | 31.3% | 0.92 | -46.3% | +148.6% | +166.5% | Uncorrelated; `2024 +109.4%` |
| **`Blend_75Base10+25Mom` (`PROMOTED`)** | **872.4%** | **38.8%** | **1.39** | **-20.6%** | +206.1% | **+217.6%** | **Best Sharpe & lowest MDD, `2024 +34.1%`** |
| `Blend_70Bas15+30Mom15` (`1.5x Bull`) | 1507.4% | 49.2% | 1.34 | -31.5% | +265.1% | +340.3% | Alternative if user wants 1.5x bull margin |

- Every-year `>= +50%` under pure long-only causal US equities is infeasible without look-ahead/overfitting or extreme MDD (`2.0x` hits `51.5% CAGR` at `-51.6% MDD`, still negative in `2022`).

## 2. Production Implementation (`dual_engine`)

1. **`quant_engine/strategies.py`**:
   - Added causal `compute_spy_ema50_gate` (`SPY Close >= EMA50`, with equal-weight index fallback) and `rank_protected_momentum_candidates` (`Close > SMA_200`, `Breadth >= 0.50 & SPY >= EMA50`, `0.6*Ret60 + 0.4*Ret20` Top-3).
2. **`quant_engine/replay.py`**:
   - `_run_dual_engine_replay_sim`: splits initial capital `75%` into `wave_compound` + `25%` into biweekly (every `10` trading days) `ProtLongMom_Biwk` (`3.0 ATR` trailing stop, T+1 Open fill, 100% long-only).
   - 2026 YTD US fresh-start check (`$10,000`): `$16,636` (`+66.36%`, Sharpe `1.80`, PF `3.48`, **`-12.56% MDD`** vs `wave_compound` `-14.51%`).
3. **`quant_engine/paper_trader.py` & `openstock-web/`**:
   - Added `strategy_mode = "dual_engine"` as US default (`max_positions = 6`: 3 `WAVE_75` + 3 `MOM_25`), maintaining `wave_compound` and `defensive_short` selectable for both TW & US.
   - `us_portfolio_state.json` (idle `$100,000` cash, 0 open positions) migrated to `"dual_engine"`.
