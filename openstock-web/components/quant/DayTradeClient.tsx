'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { Activity, AlertTriangle, RefreshCw, ShieldAlert, TrendingUp, Zap } from 'lucide-react';
import Panel from '@/components/Panel';
import TwCandlestickChart from '@/components/quant/TwCandlestickChart';
import TwEquityChart from '@/components/quant/TwEquityChart';
import { type TwDaytradeResult, fetchTwDaytradeAnalysis } from '@/lib/tw-quant';
import { cn } from '@/lib/utils';

type QuantPreset = 'gap_-4.0' | 'gap_-3.5' | 'z_-1.2' | 'z_-1.5';

export default function DayTradeClient() {
  const [capitalInput, setCapitalInput] = useState(1_000_000);
  const [quantPreset, setQuantPreset] = useState<QuantPreset>('gap_-4.0');
  const [stopPct, setStopPct] = useState(0.0);
  const [slippageBps, setSlippageBps] = useState(10.0);
  const [excludeSummerDiv, setExcludeSummerDiv] = useState(false);

  const [data, setData] = useState<TwDaytradeResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);

  const resolvePreset = (preset: QuantPreset) => {
    if (preset === 'z_-1.2') return { gap: -2.5, zGap: -1.2 };
    if (preset === 'z_-1.5') return { gap: -2.5, zGap: -1.5 };
    if (preset === 'gap_-3.5') return { gap: -3.5, zGap: null };
    return { gap: -4.0, zGap: null };
  };

  const runAnalysis = useCallback(
    async (opts?: { cap?: number; preset?: QuantPreset; stop?: number; slip?: number; excl?: boolean }) => {
      setLoading(true);
      setError(null);
      const { gap, zGap } = resolvePreset(opts?.preset ?? quantPreset);
      try {
        const res = await fetchTwDaytradeAnalysis({
          initial_capital: opts?.cap ?? capitalInput,
          gap_threshold_pct: gap,
          z_gap_threshold: zGap,
          stop_pct: opts?.stop ?? stopPct,
          slippage_bps: opts?.slip ?? slippageBps,
          exclude_summer_div: opts?.excl ?? excludeSummerDiv,
        });
        setData(res);
        setSelectedSymbol((prev) =>
          prev && res.stock_charts.some((c) => c.symbol === prev)
            ? prev
            : (res.stock_charts[0]?.symbol ?? null),
        );
      } catch (err) {
        setError(err instanceof Error ? err.message : '讀取台股當沖分析失敗');
      } finally {
        setLoading(false);
      }
    },
    [capitalInput, excludeSummerDiv, quantPreset, slippageBps, stopPct],
  );

  useEffect(() => {
    void runAnalysis();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const activeChart = useMemo(
    () => data?.stock_charts.find((c) => c.symbol === selectedSymbol) ?? data?.stock_charts[0] ?? null,
    [data, selectedSymbol],
  );

  const m = data?.metrics;

  return (
    <div className="flex flex-col gap-6 pb-10">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-line pb-5">
        <div>
          <p className="kicker mb-1.5">
            台股純做多當沖實驗室（禁止放空 · 絕不留倉過夜 · 含 0.15% 減半證交稅 + 2.8折手續費 + 滑價）
          </p>
          <h1 className="text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
            台股最佳當沖策略：強勢股「恐慌跳空回補」戰情中心
          </h1>
          <p className="mt-1.5 max-w-4xl text-sm text-muted-foreground">
            已全面導入「波動率標準化 Z_Gap、路徑效率 ER20、外資投信籌碼流」多因子量化排序：相較單純固定門檻，Quant Z-Rank 將 7 年總報酬從 +433.0% 推升至 +515.9%（Sharpe 1.27→1.39、MDD -25.7%→-21.8%）；另可一鍵切換 Z_Gap &lt;= -1.5 ATR 極低回撤版（MDD -8.0%・PF 2.09）。
          </p>
        </div>

        <div className="flex flex-wrap items-end gap-3">
          <label className="flex flex-col gap-1">
            <span className="kicker">當沖本金 (NTD)</span>
            <input
              type="number"
              min={100000}
              step={100000}
              value={capitalInput}
              onChange={(e) => setCapitalInput(Number(e.target.value))}
              className="h-9 w-36 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="kicker">量化模型選擇</span>
            <select
              value={quantPreset}
              onChange={(e) => {
                const v = e.target.value as QuantPreset;
                setQuantPreset(v);
                void runAnalysis({ preset: v });
              }}
              className="h-9 rounded-[9px] border border-line bg-canvas px-3 text-[13px] text-foreground outline-none focus:border-brand"
            >
              <option value="gap_-4.0">量化Z-Rank + 跳空 -4.0%（CAGR 29.7% · Sharpe 1.39）</option>
              <option value="z_-1.2">量化 Z_Gap &lt;= -1.2 ATR（Sharpe 1.52 · MDD -13.7%）</option>
              <option value="z_-1.5">量化極值 Z_Gap &lt;= -1.5 ATR（Sharpe 1.59 · MDD -8.0% · OOS PF 1.91）</option>
              <option value="gap_-3.5">量化Z-Rank + 跳空 -3.5%（較高頻版）</option>
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className="kicker">盤中停損機制</span>
            <select
              value={stopPct}
              onChange={(e) => {
                const v = Number(e.target.value);
                setStopPct(v);
                void runAnalysis({ stop: v });
              }}
              className="h-9 rounded-[9px] border border-line bg-canvas px-3 text-[13px] text-foreground outline-none focus:border-brand"
            >
              <option value={0}>不設盤中硬停損（抱至 13:25 尾盤）</option>
              <option value={4.0}>盤中 -4.0% 硬停損止血</option>
              <option value={3.5}>盤中 -3.5% 硬停損止血</option>
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className="kicker">滑價成本情境</span>
            <select
              value={slippageBps}
              onChange={(e) => {
                const v = Number(e.target.value);
                setSlippageBps(v);
                void runAnalysis({ slip: v });
              }}
              className="h-9 rounded-[9px] border border-line bg-canvas px-3 text-[13px] text-foreground outline-none focus:border-brand"
            >
              <option value={10}>保守市價 10 bps/邊（總摩擦 0.43%）</option>
              <option value={5}>集合競價 5 bps/邊（總摩擦 0.33%）</option>
            </select>
          </label>
          <label className="flex h-9 items-center gap-2 rounded-[9px] border border-line bg-canvas px-3 text-[12.5px] text-foreground">
            <input
              type="checkbox"
              checked={excludeSummerDiv}
              onChange={(e) => {
                const v = e.target.checked;
                setExcludeSummerDiv(v);
                void runAnalysis({ excl: v });
              }}
              className="size-4 accent-brand"
            />
            排除 6–8 月除息季
          </label>
          <button type="button" onClick={() => void runAnalysis()} disabled={loading} className="btn btn-primary h-9">
            <RefreshCw className={cn('size-4', loading && 'animate-spin')} />
            {loading ? '計算中...' : '重跑回測 & 掃描即時盤'}
          </button>
        </div>
      </header>

      {error && (
        <div className="card border border-down/40 p-4 text-sm text-down">
          載入失敗：{error}
        </div>
      )}

      {loading && !data ? (
        <div className="card p-10 text-center text-sm text-faint">正在計算 200 檔台股 7 年嚴格因果當沖數據與即時試撮名單...</div>
      ) : data && m ? (
        <>
          {/* Summary Bento */}
          <section className="hatch">
            <div className="section-head">
              <div>
                <h2 className="section-title">
                  2020–2026 七年當沖績效總覽（最多同時 3 檔 · 雙邊總摩擦 {m.round_trip_cost_pct.toFixed(2)}%）
                </h2>
                <p className="section-sub">
                  樣本內 2020–2023：WR {data.is_audit.win_rate_pct}% / PF {data.is_audit.profit_factor} ({data.is_audit.trades} 筆) ｜ 樣本外盲測 2024–2026：WR {data.oos_audit.win_rate_pct}% / PF {data.oos_audit.profit_factor} ({data.oos_audit.trades} 筆)
                </p>
              </div>
              <span className={cn('pill', m.win_rate_pct >= 50 ? 'is-up' : 'is-warn')}>
                共 {m.total_trades} 筆當沖 · 平均每筆淨報酬 {m.avg_return_pct >= 0 ? '+' : ''}{m.avg_return_pct}%
              </span>
            </div>
            <div className="bento">
              <div className="bento-tile">
                <div className="bento-head"><span className="bento-ico"><TrendingUp /></span>期末淨值（初 {data.config.initial_capital.toLocaleString()}）</div>
                <div className="bento-value">{m.final_equity.toLocaleString()}<small> 元</small></div>
                <div className="bento-foot">總報酬 {m.total_return_pct >= 0 ? '+' : ''}{m.total_return_pct.toFixed(1)}% · CAGR {m.cagr_pct.toFixed(1)}%</div>
              </div>
              <div className="bento-tile">
                <div className="bento-head"><span className="bento-ico"><Zap /></span>當沖勝率 / Wilson 下界</div>
                <div className="bento-value">{m.win_rate_pct.toFixed(1)}<small>%</small></div>
                <div className="bento-foot">統計 95% 下界 {m.wilson_lb_pct.toFixed(1)}% · Profit Factor {m.profit_factor.toFixed(2)}</div>
              </div>
              <div className="bento-tile">
                <div className="bento-head"><span className="bento-ico"><Activity /></span>Sharpe / Calmar</div>
                <div className="bento-value">{m.sharpe.toFixed(2)}</div>
                <div className="bento-foot">Sortino {m.sortino.toFixed(2)} · Calmar {m.calmar.toFixed(2)}</div>
              </div>
              <div className="bento-tile">
                <div className="bento-head"><span className="bento-ico"><ShieldAlert /></span>最大回撤 (MDD)</div>
                <div className="bento-value text-down">{m.max_drawdown_pct.toFixed(2)}<small>%</small></div>
                <div className="bento-foot">零隔夜風險 · 每日 13:25 全數結清</div>
              </div>
            </div>
          </section>

          {/* Equity Curve & Yearly Breakdown */}
          <div className="grid gap-5 lg:grid-cols-3">
            <Panel title="7 年純多當沖累計淨值曲線 (2020–2026)" sub="已扣除 0.15% 減半當沖稅 + 2.8折手續費 + 滑價" className="lg:col-span-2">
              <TwEquityChart data={data.equity_curve} height={300} />
            </Panel>
            <Panel title="逐年實測報酬對照" sub="觀察空頭年（2022）與多頭年抗壓性">
              <div className="flex flex-col gap-2">
                {data.yearly_returns.map((yr) => (
                  <div key={yr.year} className="flex items-center justify-between rounded-lg border border-line/70 bg-canvas px-3 py-2 text-sm">
                    <span className="font-semibold text-foreground">{yr.year} 年</span>
                    <div className="flex items-center gap-3 num">
                      <span className={cn('font-semibold', yr.return_pct >= 0 ? 'text-up' : 'text-down')}>
                        {yr.return_pct >= 0 ? '+' : ''}{yr.return_pct.toFixed(1)}%
                      </span>
                      <span className="text-xs text-faint">{yr.end_equity.toLocaleString()} 元</span>
                    </div>
                  </div>
                ))}
              </div>
            </Panel>
          </div>

          {/* Live Premarket / Opening Gap Ambush Desk */}
          <div className="grid gap-5 lg:grid-cols-2">
            <Panel
              title={`今日即時恐慌跳空觸發訊號 (${data.live_desk.triggered_today.length} 檔)`}
              sub="即時報價開盤落入 -9.5% ~ 跳空門檻且前日站在 60MA 之上"
            >
              {data.live_desk.triggered_today.length === 0 ? (
                <div className="rounded-xl border border-dashed border-line p-5 text-sm text-faint">
                  目前無個股觸發今日恐慌跳空當沖買點（休市期間或開盤未見所選量化門檻以上急殺折價）。請參考右側「明日 08:30 試撮預備伏擊池」。
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-line text-faint">
                        <th className="py-2">標的</th>
                        <th className="py-2 text-right">即時 / 開盤</th>
                        <th className="py-2 text-right">跳空%</th>
                        <th className="py-2 text-right">建議股數</th>
                        <th className="py-2 text-right">-4% 止血價</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.live_desk.triggered_today.map((item) => (
                        <tr key={item.symbol} className="border-b border-line/50">
                          <td className="py-2 font-semibold">{item.symbol} {item.name}</td>
                          <td className="py-2 text-right num">{(item.live_open ?? item.live_price ?? item.trigger_price).toFixed(2)}</td>
                          <td className="py-2 text-right num font-semibold text-down">{item.live_gap_pct?.toFixed(2)}%</td>
                          <td className="py-2 text-right num">{item.planned_shares.toLocaleString()}</td>
                          <td className="py-2 text-right num text-warn">{item.stop_price.toFixed(2)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>

            <Panel
              title={`明日 08:30 試撮限價單預備伏擊池（前 25 強高彈性 60MA 多頭）`}
              sub={`共 ${data.live_desk.eligible_sma60_count} 檔符合 Close > 60MA；早盤 08:30–08:59 若試撮跌破觸發價即可掛單買進，13:25 前平倉`}
            >
              <div className="max-h-80 overflow-y-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-line text-faint">
                      <th className="py-2">標的 / 族群</th>
                      <th className="py-2 text-right">昨收</th>
                      <th className="py-2 text-right">ATR%</th>
                      <th className="py-2 text-right">-3.5% 伏擊價</th>
                      <th className="py-2 text-right">-4.0% 伏擊價</th>
                      <th className="py-2 text-right">Z=-1.5ATR 價</th>
                      <th className="py-2 text-right">預排股數</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.live_desk.premarket_watch.map((item) => (
                      <tr key={item.symbol} className="border-b border-line/50 hover:bg-white/[0.02]">
                        <td className="py-1.5">
                          <span className="font-semibold text-foreground">{item.symbol} {item.name}</span>
                          <span className="ml-1.5 text-[11px] text-faint">{item.sector}</span>
                        </td>
                        <td className="py-1.5 text-right num">{item.prev_close.toFixed(2)}</td>
                        <td className="py-1.5 text-right num text-brand">{item.atr_pct.toFixed(2)}%</td>
                        <td className="py-1.5 text-right num">{item.trigger_price_35.toFixed(2)}</td>
                        <td className="py-1.5 text-right num font-semibold text-up">{item.trigger_price_40.toFixed(2)}</td>
                        <td className="py-1.5 text-right num text-muted-foreground">{(item.trigger_price_z15 ?? item.trigger_price_40).toFixed(2)}</td>
                        <td className="py-1.5 text-right num">{item.planned_shares.toLocaleString()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          </div>

          {/* Wall Street Benchmarks & Anti-Illusion Comparison */}
          <Panel
            title="華爾街當沖量化對決：各策略變體 vs 散戶負期望值陷阱"
            sub="嚴格因果 2020–2026（含 0.33%–0.43% 雙邊摩擦）＋ 盤前/盤中 5 分 K 衰減提醒：邊緣主要集中在 09:00 試撮開盤，切勿等 09:05 追價"
          >
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-line text-faint">
                    <th className="py-2">策略組合</th>
                    <th className="py-2 text-right">筆數</th>
                    <th className="py-2 text-right">總報酬</th>
                    <th className="py-2 text-right">CAGR</th>
                    <th className="py-2 text-right">Sharpe</th>
                    <th className="py-2 text-right">MDD</th>
                    <th className="py-2 text-right">勝率 (IS / OOS)</th>
                    <th className="py-2 text-right">PF (OOS PF)</th>
                    <th className="py-2 text-right">平均單筆</th>
                  </tr>
                </thead>
                <tbody>
                  {data.strategy_matrix.map((row) => (
                    <tr key={row.name} className="border-b border-line/50">
                      <td className="py-2 font-medium text-foreground">{row.name}</td>
                      <td className="py-2 text-right num">{row.total_trades}</td>
                      <td className={cn('py-2 text-right num font-semibold', row.total_return_pct >= 0 ? 'text-up' : 'text-down')}>
                        {row.total_return_pct >= 0 ? '+' : ''}{row.total_return_pct.toFixed(1)}%
                      </td>
                      <td className="py-2 text-right num">{row.cagr_pct.toFixed(1)}%</td>
                      <td className="py-2 text-right num">{row.sharpe.toFixed(2)}</td>
                      <td className="py-2 text-right num text-down">{row.max_drawdown_pct.toFixed(1)}%</td>
                      <td className="py-2 text-right num">{row.win_rate_pct.toFixed(1)}% ({row.is_win_rate_pct}/{row.oos_win_rate_pct})</td>
                      <td className="py-2 text-right num">{row.profit_factor.toFixed(2)} ({row.oos_pf.toFixed(2)})</td>
                      <td className="py-2 text-right num">{row.avg_return_pct >= 0 ? '+' : ''}{row.avg_return_pct.toFixed(3)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-4 grid gap-3 md:grid-cols-2">
              {data.naive_benchmarks.map((nb) => (
                <div key={nb.name} className="flex items-start gap-2.5 rounded-xl border border-down/30 bg-down/5 p-3 text-xs">
                  <AlertTriangle className="mt-0.5 size-4 shrink-0 text-down" />
                  <div>
                    <p className="font-semibold text-foreground">{nb.name}（樣本 N={nb.trades.toLocaleString()}）</p>
                    <p className="mt-0.5 text-muted-foreground">
                      扣成本前 Gross <span className="num text-down">{nb.gross_avg_pct >= 0 ? '+' : ''}{nb.gross_avg_pct}%</span> · 扣摩擦後 Net <span className="num text-down">{nb.net_avg_pct >= 0 ? '+' : ''}{nb.net_avg_pct}%</span> · 勝率 {nb.win_rate_pct}% — {nb.verdict}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          </Panel>

          {/* Interactive K-line & Trade History */}
          <div className="grid gap-5 lg:grid-cols-5">
            <Panel
              title="個股當沖進出場點 K 線檢視"
              sub="點選下方或右側個股切換圖表"
              className="lg:col-span-3"
              action={
                <div className="flex flex-wrap gap-1.5">
                  {data.stock_charts.slice(0, 10).map((sc) => (
                    <button
                      key={sc.symbol}
                      type="button"
                      onClick={() => setSelectedSymbol(sc.symbol)}
                      className={cn(
                        'rounded-md border px-2 py-1 text-xs font-medium transition-colors',
                        activeChart?.symbol === sc.symbol
                          ? 'border-brand bg-brand/15 text-brand'
                          : 'border-line text-muted-foreground hover:text-foreground',
                      )}
                    >
                      {sc.symbol}
                    </button>
                  ))}
                </div>
              }
            >
              {activeChart ? (
                <div className="flex flex-col gap-2">
                  <div className="flex items-center justify-between text-xs text-muted-foreground">
                    <span>
                      <strong className="text-foreground">{activeChart.symbol} {activeChart.name}</strong> · {activeChart.sector}
                    </span>
                    <span className={cn('num font-semibold', activeChart.net_pnl >= 0 ? 'text-up' : 'text-down')}>
                      {activeChart.trade_count} 筆（勝 {activeChart.win_count}）· 累積淨損益 {activeChart.net_pnl >= 0 ? '+' : ''}{activeChart.net_pnl.toLocaleString()} 元
                    </span>
                  </div>
                  <TwCandlestickChart
                    candles={activeChart.candles}
                    markers={activeChart.markers}
                    height={360}
                  />
                </div>
              ) : (
                <p className="text-sm text-faint">尚無符合條件之當沖圖表紀錄。</p>
              )}
            </Panel>

            <Panel title="最近當沖成交明細（近 80 筆）" sub="點選任意列可看該股K線" className="lg:col-span-2">
              <div className="max-h-[420px] overflow-y-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-line text-faint">
                      <th className="py-1.5">日期 / 股名</th>
                      <th className="py-1.5 text-right">跳空%</th>
                      <th className="py-1.5 text-right">買→賣</th>
                      <th className="py-1.5 text-right">淨報酬</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.recent_trades.map((t, i) => (
                      <tr
                        key={`${t.date}-${t.symbol}-${i}`}
                        onClick={() => setSelectedSymbol(t.symbol)}
                        className="cursor-pointer border-b border-line/40 hover:bg-white/[0.03]"
                      >
                        <td className="py-1.5">
                          <div className="font-semibold text-foreground">{t.symbol} {t.name}</div>
                          <div className="text-[11px] text-faint">{t.date} · {t.exit_reason}</div>
                        </td>
                        <td className="py-1.5 text-right num text-down">{t.gap_pct.toFixed(1)}%</td>
                        <td className="py-1.5 text-right num">{t.entry_price.toFixed(1)}→{t.exit_price.toFixed(1)}</td>
                        <td className={cn('py-1.5 text-right num font-semibold', t.return_pct >= 0 ? 'text-up' : 'text-down')}>
                          {t.return_pct >= 0 ? '+' : ''}{t.return_pct.toFixed(2)}%
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          </div>
        </>
      ) : null}
    </div>
  );
}
