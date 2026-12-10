import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from quant_engine.api import DEFAULT_TW_UNIVERSE
from quant_engine.backtester import PortfolioBacktestConfig, run_portfolio_backtest, run_walk_forward
from quant_engine.data_sources import fetch_realtime_quotes, fetch_stock_history, normalize_symbol
from quant_engine.indicators import compute_stock_features

st.set_page_config(page_title="台股科學家量化交易與回測引擎", layout="wide", initial_sidebar_state="expanded")
st.title("📈 台股量化分析、多股輪動回測與即時報價系統")
st.caption("T 日收盤訊號 → T+1 日開盤撮合｜漲跌停鎖死約束｜DFA-1 Hurst｜FinMind 還原權息與三大法人籌碼｜TWSE MIS 當日即時報價")

st.sidebar.header("⚙️ 策略與風控參數")
years = st.sidebar.slider("回測資料年數", min_value=1, max_value=8, value=3)
initial_capital = st.sidebar.number_input("初始資金 (NTD)", value=1_000_000, step=100_000)
trade_odd_lot = st.sidebar.checkbox("允許零股交易", value=True)
use_regime = st.sidebar.checkbox("啟用大盤廣度體制降倉", value=True)

st.sidebar.subheader("🔬 核心參數")
mom_period = st.sidebar.slider("動能與突破週期 (日)", 10, 40, 20)
hurst_thresh = st.sidebar.slider("DFA Hurst 趨勢門檻 (>)", 0.45, 0.70, 0.53)
atr_mult = st.sidebar.slider("Chandelier 停損乘數 (ATR)", 1.5, 4.0, 2.2)
max_hold_days = st.sidebar.slider("時間停損上限 (日)", 5, 30, 12)
max_positions = st.sidebar.slider("最大同時持倉檔數", 1, 12, 6)

tab_portfolio, tab_single = st.tabs(["🚀 多股動態輪動回測 & 推薦雷達", "🔍 單股即時看盤 & 籌碼結構"])


@st.cache_data(ttl=1800)
def cached_history(symbol: str, years_back: int) -> pd.DataFrame:
    return fetch_stock_history(symbol, years=years_back, include_chips=True)


with tab_portfolio:
    universe_text = st.text_area(
        "標的池 (逗號分隔，支援上市/上櫃代號)",
        value=",".join(DEFAULT_TW_UNIVERSE[:15]),
        height=70,
    )
    run_btn = st.button("執行多股輪動回測與當日掃描", type="primary")

    if run_btn:
        syms = [normalize_symbol(s) for s in universe_text.split(",") if s.strip()]
        ohlcv_map = {}
        progress = st.progress(0.0, text="下載還原權息價量與三大法人籌碼中...")
        for i, sym in enumerate(syms):
            df = cached_history(sym, years)
            if not df.empty:
                ohlcv_map[sym] = df
            progress.progress((i + 1) / max(len(syms), 1))
        progress.empty()

        if not ohlcv_map:
            st.error("無法取得任何標的歷史資料，請檢查網路連線或 FinMind / yfinance 狀態。")
        else:
            cfg = PortfolioBacktestConfig(
                initial_capital=float(initial_capital),
                max_positions=max_positions,
                mom_period=mom_period,
                hurst_thresh=hurst_thresh,
                atr_mult=atr_mult,
                max_hold_days=max_hold_days,
                odd_lot=trade_odd_lot,
                use_regime_filter=use_regime,
            )
            res = run_portfolio_backtest(ohlcv_map, config=cfg)
            wf = run_walk_forward(ohlcv_map, config=cfg)
            m = res.metrics

            c1, c2, c3, c4, c5 = st.columns(5)
            c1.metric("年化報酬率 (CAGR)", f"{m.get('cagr_pct', 0):.2f}%", delta="達標 50%" if m.get("cagr_pct", 0) >= 50 else "未達 50%")
            c2.metric("Sharpe / Sortino", f"{m.get('sharpe', 0):.2f} / {m.get('sortino', 0):.2f}")
            c3.metric("最大回撤 (MDD)", f"{m.get('max_drawdown_pct', 0):.2f}%")
            c4.metric("勝率 / 獲利因子", f"{m.get('win_rate_pct', 0):.1f}% / {m.get('profit_factor', 0):.2f}")
            c5.metric("資金利用率", f"{m.get('avg_capital_utilization_pct', 0):.1f}%", f"共 {m.get('total_trades', 0)} 筆")

            eq_fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.06, row_heights=[0.7, 0.3])
            eq_fig.add_trace(go.Scatter(x=res.equity_curve.index, y=res.equity_curve["equity"], name="投資組合淨值 (NTD)", fill="tozeroy"), row=1, col=1)
            eq_fig.add_trace(go.Scatter(x=res.equity_curve.index, y=res.equity_curve["exposure"] * 100, name="倉位曝險 (%)"), row=2, col=1)
            eq_fig.update_layout(height=520, template="plotly_dark", hovermode="x unified")
            st.plotly_chart(eq_fig, use_container_width=True)

            col_l, col_r = st.columns(2)
            with col_l:
                st.subheader("🎯 下一交易日進出場推薦 (含當日 MIS 報價)")
                if res.recommendations:
                    rec_syms = [r["symbol"] for r in res.recommendations]
                    live_map = {}
                    try:
                        live_map = {q.symbol: q.to_dict() for q in fetch_realtime_quotes(rec_syms)}
                    except Exception:
                        pass
                    rec_rows = []
                    for r in res.recommendations:
                        lq = live_map.get(r["symbol"], {})
                        rec_rows.append({**r, "live_price": lq.get("price"), "live_pct": lq.get("change_pct")})
                    st.dataframe(pd.DataFrame(rec_rows), use_container_width=True)
                else:
                    st.info("目前無新增進出場訊號。")

            with col_r:
                st.subheader("📦 目前持有部位")
                if res.open_positions:
                    st.dataframe(pd.DataFrame(res.open_positions), use_container_width=True)
                else:
                    st.info("目前空手觀望。")

            if wf:
                st.subheader("🧪 Walk-Forward 樣本外滾動檢驗")
                st.dataframe(pd.DataFrame(wf), use_container_width=True)

            if not res.trades.empty:
                st.subheader("📋 歷史成交明細")
                st.dataframe(res.trades, use_container_width=True)


with tab_single:
    stock_input = st.text_input("輸入台股代號 (例如 2330, 2454, 8069.TWO)", value="2454")
    bare_sym = normalize_symbol(stock_input)

    try:
        quotes = fetch_realtime_quotes([stock_input])
        if quotes:
            q = quotes[0]
            q1, q2, q3, q4 = st.columns(4)
            q1.metric(f"{q.symbol} {q.name} ({q.market})", f"{q.price:.2f}" if not np.isnan(q.price) else "-", f"{q.change:+.2f} ({q.change_pct:+.2f}%)" if not np.isnan(q.change) else None)
            q2.metric("開 / 高 / 低", f"{q.open} / {q.high} / {q.low}")
            q3.metric("累積成交量 (股)", f"{q.volume_shares:,}")
            q4.metric("報價時間", q.timestamp or "非交易時段")
    except Exception as exc:
        st.warning(f"即時報價暫時無法連線 TWSE MIS: {exc}")

    single_df = cached_history(stock_input, years)
    if single_df.empty:
        st.error(f"找不到 `{bare_sym}` 的歷史資料。")
    else:
        feats = compute_stock_features(single_df, mom_period=mom_period)
        single_res = run_portfolio_backtest(
            {bare_sym: single_df},
            config=PortfolioBacktestConfig(
                initial_capital=float(initial_capital),
                max_positions=1,
                max_position_weight=1.0,
                mom_period=mom_period,
                hurst_thresh=hurst_thresh,
                atr_mult=atr_mult,
                max_hold_days=max_hold_days,
                odd_lot=trade_odd_lot,
                use_regime_filter=False,
            ),
        )
        m = single_res.metrics
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("年化報酬率 (CAGR)", f"{m.get('cagr_pct', 0):.2f}%")
        c2.metric("最大回撤 (MDD)", f"{m.get('max_drawdown_pct', 0):.2f}%")
        c3.metric("勝率", f"{m.get('win_rate_pct', 0):.1f}%", f"{m.get('total_trades', 0)} 筆")
        c4.metric("最新 DFA Hurst", f"{feats['Hurst'].iloc[-1]:.2f}" if pd.notna(feats["Hurst"].iloc[-1]) else "N/A")

        fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.04, row_heights=[0.55, 0.25, 0.20])
        fig.add_trace(
            go.Candlestick(
                x=feats.index, open=feats["Open"], high=feats["High"], low=feats["Low"], close=feats["Close"],
                increasing_line_color="#ef5350", decreasing_line_color="#26a69a", name="K線",
            ),
            row=1, col=1,
        )
        if not single_res.signals.empty:
            buys = single_res.signals[single_res.signals["action"] == "BUY"]
            sells = single_res.signals[single_res.signals["action"] == "SELL"]
            fig.add_trace(go.Scatter(x=buys["date"], y=buys["price"] * 0.98, mode="markers", marker=dict(symbol="triangle-up", size=12, color="#ff1744"), name="BUY"), row=1, col=1)
            fig.add_trace(go.Scatter(x=sells["date"], y=sells["price"] * 1.02, mode="markers", marker=dict(symbol="triangle-down", size=12, color="#00e676"), name="SELL"), row=1, col=1)

        fig.add_trace(go.Scatter(x=single_res.equity_curve.index, y=single_res.equity_curve["equity"], name="淨值 (NTD)", fill="tozeroy"), row=2, col=1)
        fig.add_trace(go.Scatter(x=feats.index, y=feats["Hurst"], name="DFA Hurst"), row=3, col=1)
        fig.add_hline(y=hurst_thresh, line_dash="dash", line_color="red", row=3, col=1)
        fig.update_layout(height=780, xaxis_rangeslider_visible=False, template="plotly_dark", hovermode="x unified")
        st.plotly_chart(fig, use_container_width=True)
