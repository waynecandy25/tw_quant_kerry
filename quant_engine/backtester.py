"""Causal portfolio rotation backtester with Taiwan market microstructure constraints."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pandas as pd

from quant_engine.indicators import compute_composite_score, compute_stock_features


@dataclass
class PortfolioBacktestConfig:
    initial_capital: float = 1_000_000.0
    max_positions: int = 6
    max_position_weight: float = 0.25
    risk_per_trade: float = 0.02
    mom_period: int = 20
    hurst_window: int = 60
    hurst_thresh: float = 0.53
    min_risk_adj_mom: float = 0.8
    min_vol_ratio: float = 1.2
    min_avg_turnover_ntd: float = 50_000_000.0
    atr_mult: float = 2.2
    max_hold_days: int = 12
    min_progress_atr: float = 0.5
    fee_discount: float = 0.28
    tax_rate: float = 0.003
    slippage_bps: float = 5.0
    odd_lot: bool = True
    use_regime_filter: bool = True
    bear_exposure_cap: float = 0.25

    @property
    def buy_fee_rate(self) -> float:
        return 0.001425 * self.fee_discount

    @property
    def sell_fee_rate(self) -> float:
        return (0.001425 * self.fee_discount) + self.tax_rate


@dataclass
class _Position:
    symbol: str
    shares: int
    entry_price: float
    entry_date: pd.Timestamp
    entry_atr: float
    trail_stop: float
    hold_days: int = 0
    total_buy_cost: float = 0.0


@dataclass
class BacktestResult:
    equity_curve: pd.DataFrame
    trades: pd.DataFrame
    signals: pd.DataFrame
    open_positions: list[dict]
    recommendations: list[dict]
    metrics: dict = field(default_factory=dict)


def _is_limit_locked(row: pd.Series, prev_close: float, direction: str) -> bool:
    """Detect Taiwan +-10% price-limit lock where Open == High == Low."""
    if prev_close <= 0 or np.isnan(prev_close):
        return False
    o, h, l = float(row["Open"]), float(row["High"]), float(row["Low"])
    if not (np.isclose(o, h, rtol=1e-4) and np.isclose(h, l, rtol=1e-4)):
        return False
    pct = (o - prev_close) / prev_close
    if direction == "UP":
        return pct >= 0.095
    return pct <= -0.095


def _compute_metrics(equity_series: pd.Series, trades_df: pd.DataFrame, initial_capital: float, exposure_series: pd.Series) -> dict:
    if equity_series.empty:
        return {}
    final_equity = float(equity_series.iloc[-1])
    total_return = (final_equity - initial_capital) / initial_capital
    days = max((equity_series.index[-1] - equity_series.index[0]).days, 1)
    cagr = (final_equity / initial_capital) ** (365.0 / days) - 1.0 if final_equity > 0 else -1.0

    daily_ret = equity_series.pct_change().dropna()
    ann_vol = float(daily_ret.std() * np.sqrt(252)) if len(daily_ret) > 1 else 0.0
    sharpe = float((daily_ret.mean() * 252) / ann_vol) if ann_vol > 1e-8 else 0.0

    downside = daily_ret[daily_ret < 0]
    down_std = float(downside.std() * np.sqrt(252)) if len(downside) > 1 else 0.0
    sortino = float((daily_ret.mean() * 252) / down_std) if down_std > 1e-8 else 0.0

    roll_max = equity_series.cummax()
    dd = (equity_series - roll_max) / roll_max
    max_dd = float(dd.min())
    calmar = float(cagr / abs(max_dd)) if abs(max_dd) > 1e-8 else 0.0

    n_trades = len(trades_df)
    if n_trades > 0:
        wins = trades_df[trades_df["net_pnl"] > 0]
        losses = trades_df[trades_df["net_pnl"] <= 0]
        win_rate = len(wins) / n_trades
        gross_win = float(wins["net_pnl"].sum())
        gross_loss = abs(float(losses["net_pnl"].sum()))
        profit_factor = (gross_win / gross_loss) if gross_loss > 1e-8 else float("inf")
        avg_hold = float(trades_df["hold_days"].mean())
    else:
        win_rate = 0.0
        profit_factor = 0.0
        avg_hold = 0.0

    return {
        "final_equity": round(final_equity, 2),
        "total_return_pct": round(total_return * 100.0, 2),
        "cagr_pct": round(cagr * 100.0, 2),
        "annual_vol_pct": round(ann_vol * 100.0, 2),
        "sharpe": round(sharpe, 2),
        "sortino": round(sortino, 2),
        "calmar": round(calmar, 2),
        "max_drawdown_pct": round(max_dd * 100.0, 2),
        "win_rate_pct": round(win_rate * 100.0, 2),
        "profit_factor": round(profit_factor, 2) if np.isfinite(profit_factor) else 999.0,
        "total_trades": n_trades,
        "avg_hold_days": round(avg_hold, 1),
        "avg_capital_utilization_pct": round(float(exposure_series.mean()) * 100.0, 1),
    }


def _evaluate_entry_candidates(
    date: pd.Timestamp,
    feature_map: dict[str, pd.DataFrame],
    score_matrix: pd.DataFrame,
    active_symbols: set[str],
    cfg: PortfolioBacktestConfig,
) -> list[dict]:
    """Rank eligible entry setups at close of `date` for execution at next trading open."""
    if date not in score_matrix.index:
        return []
    day_scores = score_matrix.loc[date].dropna().sort_values(ascending=False)
    candidates: list[dict] = []
    for sym, z_score in day_scores.items():
        if sym in active_symbols:
            continue
        df = feature_map[sym]
        if date not in df.index:
            continue
        row = df.loc[date]
        if any(np.isnan(row[c]) for c in ("ATR", "Hurst", "Risk_Adj_Mom", "Highest_High", "Vol_Ratio")):
            continue
        if (
            row["Avg_Turnover_20D"] >= cfg.min_avg_turnover_ntd
            and row["Close"] >= row["Highest_High"]
            and row["Hurst"] >= cfg.hurst_thresh
            and row["Risk_Adj_Mom"] >= cfg.min_risk_adj_mom
            and row["Vol_Ratio"] >= cfg.min_vol_ratio
        ):
            candidates.append(
                {
                    "symbol": sym,
                    "score": float(z_score),
                    "signal_close": float(row["Close"]),
                    "atr": float(row["ATR"]),
                    "hurst": float(row["Hurst"]),
                    "risk_adj_mom": float(row["Risk_Adj_Mom"]),
                    "vol_ratio": float(row["Vol_Ratio"]),
                    "chip_flow_5d": float(row.get("Chip_Flow_5D", 0.0)),
                }
            )
    return candidates


def run_portfolio_backtest(
    ohlcv_map: dict[str, pd.DataFrame],
    config: Optional[PortfolioBacktestConfig] = None,
    precomputed_features: Optional[dict[str, pd.DataFrame]] = None,
) -> BacktestResult:
    """Run causal T-close signal -> T+1 open execution portfolio rotation backtest."""
    cfg = config or PortfolioBacktestConfig()
    if not ohlcv_map:
        raise ValueError("ohlcv_map must contain at least one symbol")

    feature_map = precomputed_features or {
        sym: compute_stock_features(df, mom_period=cfg.mom_period, hurst_window=cfg.hurst_window)
        for sym, df in ohlcv_map.items()
        if not df.empty
    }
    score_matrix = compute_composite_score(feature_map)
    all_dates = sorted(set().union(*(df.index for df in feature_map.values())))
    if len(all_dates) < 2:
        raise ValueError("Insufficient overlapping date history for backtest")

    # Market breadth = fraction of stocks trading above SMA_60 on each date
    above_panel = pd.DataFrame({sym: df["Above_SMA60"] for sym, df in feature_map.items()}).reindex(all_dates)
    breadth_series = above_panel.mean(axis=1).fillna(1.0)

    cash = cfg.initial_capital
    positions: dict[str, _Position] = {}
    pending_sells: dict[str, str] = {}
    pending_buys: list[dict] = []

    slip = cfg.slippage_bps / 10_000.0
    equity_rows = []
    trades = []
    signal_rows = []

    for i in range(len(all_dates)):
        curr_date = all_dates[i]
        prev_date = all_dates[i - 1] if i > 0 else None

        # 1. Execute queued sells at curr_date Open
        if prev_date is not None and pending_sells:
            for sym in list(pending_sells.keys()):
                if sym not in positions or curr_date not in feature_map[sym].index:
                    continue
                row = feature_map[sym].loc[curr_date]
                prev_close = float(feature_map[sym].loc[prev_date, "Close"]) if prev_date in feature_map[sym].index else float(row["Open"])
                if _is_limit_locked(row, prev_close, "DOWN"):
                    # Cannot sell when locked limit-down; defer to next tradable open
                    continue

                pos = positions.pop(sym)
                reason = pending_sells.pop(sym)
                fill_price = float(row["Open"]) * (1.0 - slip)
                revenue = pos.shares * fill_price * (1.0 - cfg.sell_fee_rate)
                net_pnl = revenue - pos.total_buy_cost
                ret_pct = (revenue / pos.total_buy_cost - 1.0) * 100.0 if pos.total_buy_cost > 0 else 0.0
                cash += revenue
                trades.append(
                    {
                        "symbol": sym,
                        "entry_date": pos.entry_date.strftime("%Y-%m-%d"),
                        "exit_date": curr_date.strftime("%Y-%m-%d"),
                        "entry_price": round(pos.entry_price, 2),
                        "exit_price": round(fill_price, 2),
                        "shares": pos.shares,
                        "hold_days": pos.hold_days,
                        "net_pnl": round(net_pnl, 0),
                        "return_pct": round(ret_pct, 2),
                        "exit_reason": reason,
                    }
                )
                signal_rows.append(
                    {"date": curr_date, "symbol": sym, "action": "SELL", "price": round(fill_price, 2), "reason": reason}
                )

        # 2. Execute queued buys at curr_date Open
        if prev_date is not None and pending_buys:
            total_mtm = cash + sum(
                pos.shares * float(feature_map[s].loc[curr_date, "Open"])
                if curr_date in feature_map[s].index
                else pos.shares * pos.entry_price
                for s, pos in positions.items()
            )
            breadth = float(breadth_series.loc[prev_date])
            exposure_cap = 1.0 if (not cfg.use_regime_filter or breadth >= 0.40) else cfg.bear_exposure_cap
            max_invested_value = total_mtm * exposure_cap

            current_invested = total_mtm - cash
            for cand in pending_buys:
                if len(positions) >= cfg.max_positions:
                    break
                sym = cand["symbol"]
                if sym in positions or curr_date not in feature_map[sym].index:
                    continue
                row = feature_map[sym].loc[curr_date]
                prev_close = float(feature_map[sym].loc[prev_date, "Close"]) if prev_date in feature_map[sym].index else float(row["Open"])
                if _is_limit_locked(row, prev_close, "UP"):
                    continue

                fill_price = float(row["Open"]) * (1.0 + slip)
                if fill_price <= 0 or np.isnan(fill_price):
                    continue

                stop_dist = cand["atr"] * cfg.atr_mult
                if stop_dist <= 0:
                    continue

                risk_shares = (total_mtm * cfg.risk_per_trade) / stop_dist
                cap_budget = min(total_mtm * cfg.max_position_weight, max(0.0, max_invested_value - current_invested), cash)
                cap_shares = cap_budget / (fill_price * (1.0 + cfg.buy_fee_rate))
                raw_shares = min(risk_shares, cap_shares)
                buy_shares = int(raw_shares) if cfg.odd_lot else int(raw_shares // 1000) * 1000
                if buy_shares <= 0:
                    continue

                cost = buy_shares * fill_price * (1.0 + cfg.buy_fee_rate)
                if cost > cash:
                    continue

                cash -= cost
                current_invested += buy_shares * fill_price
                positions[sym] = _Position(
                    symbol=sym,
                    shares=buy_shares,
                    entry_price=fill_price,
                    entry_date=curr_date,
                    entry_atr=cand["atr"],
                    trail_stop=fill_price - stop_dist,
                    hold_days=0,
                    total_buy_cost=cost,
                )
                signal_rows.append(
                    {"date": curr_date, "symbol": sym, "action": "BUY", "price": round(fill_price, 2), "reason": f"score={cand['score']:.2f}"}
                )
            pending_buys = []

        # 3. Close MTM & evaluate exits / next-day entry signals strictly from curr_date close
        pos_value = 0.0
        for sym, pos in positions.items():
            if curr_date not in feature_map[sym].index:
                pos_value += pos.shares * pos.entry_price
                continue
            row = feature_map[sym].loc[curr_date]
            close_p = float(row["Close"])
            atr_val = float(row["ATR"]) if not np.isnan(row["ATR"]) else pos.entry_atr
            pos.hold_days += 1
            pos_value += pos.shares * close_p

            new_stop = close_p - atr_val * cfg.atr_mult
            if new_stop > pos.trail_stop:
                pos.trail_stop = new_stop

            if sym not in pending_sells:
                if close_p < pos.trail_stop:
                    pending_sells[sym] = "CHANDELIER_STOP"
                elif pos.hold_days >= cfg.max_hold_days and (close_p - pos.entry_price) < (cfg.min_progress_atr * pos.entry_atr):
                    pending_sells[sym] = "TIME_STOP"

        total_equity = cash + pos_value
        exposure = pos_value / total_equity if total_equity > 0 else 0.0
        equity_rows.append(
            {
                "date": curr_date,
                "equity": round(total_equity, 2),
                "cash": round(cash, 2),
                "exposure": exposure,
                "n_positions": len(positions),
                "market_breadth": float(breadth_series.loc[curr_date]),
            }
        )

        # Queue next-day buys based strictly on curr_date close
        slots_after_exits = cfg.max_positions - (len(positions) - len(pending_sells))
        if slots_after_exits > 0:
            pending_buys = _evaluate_entry_candidates(
                curr_date, feature_map, score_matrix, set(positions.keys()), cfg
            )[:slots_after_exits]
        else:
            pending_buys = []

    equity_df = pd.DataFrame(equity_rows).set_index("date")
    trades_df = pd.DataFrame(trades)
    signals_df = pd.DataFrame(signal_rows)

    open_pos_out = []
    last_date = all_dates[-1]
    for sym, pos in positions.items():
        last_close = float(feature_map[sym].loc[last_date, "Close"]) if last_date in feature_map[sym].index else pos.entry_price
        unrealized_pct = (last_close / pos.entry_price - 1.0) * 100.0
        open_pos_out.append(
            {
                "symbol": sym,
                "shares": pos.shares,
                "entry_date": pos.entry_date.strftime("%Y-%m-%d"),
                "entry_price": round(pos.entry_price, 2),
                "last_close": round(last_close, 2),
                "trail_stop": round(pos.trail_stop, 2),
                "hold_days": pos.hold_days,
                "unrealized_pct": round(unrealized_pct, 2),
                "pending_exit": pending_sells.get(sym),
            }
        )

    recommendations = [
        {"symbol": sym, "action": "SELL", "reason": reason}
        for sym, reason in pending_sells.items()
    ] + [
        {
            "symbol": c["symbol"],
            "action": "BUY",
            "score": round(c["score"], 2),
            "ref_close": round(c["signal_close"], 2),
            "est_stop": round(c["signal_close"] - c["atr"] * cfg.atr_mult, 2),
            "hurst": round(c["hurst"], 2),
            "risk_adj_mom": round(c["risk_adj_mom"], 2),
        }
        for c in pending_buys
    ]

    metrics = _compute_metrics(equity_df["equity"], trades_df, cfg.initial_capital, equity_df["exposure"])
    return BacktestResult(
        equity_curve=equity_df,
        trades=trades_df,
        signals=signals_df,
        open_positions=open_pos_out,
        recommendations=recommendations,
        metrics=metrics,
    )


def run_walk_forward(
    ohlcv_map: dict[str, pd.DataFrame],
    config: Optional[PortfolioBacktestConfig] = None,
    test_window_days: int = 126,
    min_warmup_days: int = 120,
) -> list[dict]:
    """Split timeline into sequential out-of-sample windows to measure strategy stability."""
    cfg = config or PortfolioBacktestConfig()
    feature_map = {
        sym: compute_stock_features(df, mom_period=cfg.mom_period, hurst_window=cfg.hurst_window)
        for sym, df in ohlcv_map.items()
        if not df.empty
    }
    all_dates = sorted(set().union(*(df.index for df in feature_map.values())))
    if len(all_dates) <= min_warmup_days + 20:
        return []

    windows = []
    start_idx = min_warmup_days
    while start_idx + 20 < len(all_dates):
        end_idx = min(start_idx + test_window_days, len(all_dates) - 1)
        win_start = all_dates[start_idx]
        win_end = all_dates[end_idx]
        sliced_features = {
            sym: df.loc[(df.index >= win_start) & (df.index <= win_end)]
            for sym, df in feature_map.items()
        }
        sliced_features = {k: v for k, v in sliced_features.items() if len(v) >= 15}
        if sliced_features:
            res = run_portfolio_backtest(ohlcv_map, config=cfg, precomputed_features=sliced_features)
            windows.append(
                {
                    "start": win_start.strftime("%Y-%m-%d"),
                    "end": win_end.strftime("%Y-%m-%d"),
                    **res.metrics,
                }
            )
        if end_idx == len(all_dates) - 1:
            break
        start_idx = end_idx
    return windows
