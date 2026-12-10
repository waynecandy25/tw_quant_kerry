'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { Activity, RefreshCw, ShieldAlert, TrendingUp, Zap } from 'lucide-react';
import Panel from '@/components/Panel';
import TwCandlestickChart from '@/components/quant/TwCandlestickChart';
import TwEquityChart from '@/components/quant/TwEquityChart';
import { useMarketScope } from '@/components/quant/MarketScopeProvider';
import { type Replay2026Result, fetchReplay2026, formatExitReasonZh } from '@/lib/tw-quant';
import { cn } from '@/lib/utils';

type ChartFilter = 'all' | 'win' | 'loss';
type StrategyMode = 'wave_compound' | 'defensive_short';

export default function Replay2026Client() {
  const { market } = useMarketScope();
  const isUs = market === 'us';
  const unitLabel = isUs ? 'USD' : '元';

  const [capitalInput, setCapitalInput] = useState(isUs ? 10_000 : 100_000);
  const [oddLotInput, setOddLotInput] = useState(true);
  const [strategyMode, setStrategyMode] = useState<StrategyMode>('wave_compound');
  const [filterMode, setFilterMode] = useState<ChartFilter>('all');
  const [data, setData] = useState<Replay2026Result | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const runReplay = useCallback(async (cap: number, odd: boolean, mode: StrategyMode, mkt = market) => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchReplay2026({ initial_capital: cap, odd_lot: odd, start_date: '2026-01-01', mode, market: mkt });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : '讀取 2026 因果回放失敗');
    } finally {
      setLoading(false);
    }
  }, [market]);

  useEffect(() => {
    const defaultCap = isUs ? 10_000 : 100_000;
    setCapitalInput(defaultCap);
    setData(null);
    void runReplay(defaultCap, true, strategyMode, market);
  }, [isUs, market, runReplay, strategyMode]);

  const filteredCharts = useMemo(() => {
    if (!data) return [];
    if (filterMode === 'win') return data.stock_charts.filter((c) => c.net_pnl > 0);
    if (filterMode === 'loss') return data.stock_charts.filter((c) => c.net_pnl <= 0);
    return data.stock_charts;
  }, [data, filterMode]);

  const m = data?.metrics;
  const alt = data?.comparison_other_lot_mode;
  const altStrat = data?.comparison_other_strategy_mode;

  return (
    <div className="flex flex-col gap-6 pb-10">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-line pb-5">
        <div>
          <p className="kicker mb-1.5">2026-01-01 ~ 至今 · {isUs ? '🇺🇸 美股' : '🇹🇼 台股'}嚴格因果 T+1 模擬（不預測未來股價）</p>
          <h1 className="text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
            2026 年初 {isUs ? '1 萬美元 (USD)' : '10 萬元 (NTD)'} {isUs ? '美股' : '台股'}操盤回放 &amp; 全數 K 線圖
          </h1>
          <p className="mt-1.5 max-w-3xl text-sm text-muted-foreground">
            {strategyMode === 'wave_compound'
              ? isUs
                ? '目前啟用【美股波段複利模式 C0】：PIT Top-100 + GICS 熱門產業 PR≥65% + ATR≥1.5% + 零證交稅摩擦（雙邊 10bps），以 3×33% 集中倉位 + 動態追蹤停利（3.2 / 2.2 ATR，最長 60 天）咬住完整波段。'
                : '目前啟用【波段趨勢複利模式 C0】：保留高勝率拉回進場（PIT Top-100 + 熱門族群 PR≥65% + 投信買超），拔除 EMA10 / +2ATR 獲利蓋子，改以 3×33% 集中倉位 + 動態移動停利（多 3.2 ATR / 空 2.2 ATR，最長 60 天）咬住完整大波段。'
              : '目前啟用【防禦高勝率短打模式 V0】：5 倉 Inv-ATR + EMA10 快速落袋停利，回撤極低但會提早下車站不滿翻倍波段。'}
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <label className="flex flex-col gap-1">
            <span className="kicker">操盤模式</span>
            <select
              value={strategyMode}
              onChange={(e) => {
                const next = e.target.value as StrategyMode;
                setStrategyMode(next);
                void runReplay(capitalInput, oddLotInput, next, market);
              }}
              className="h-9 rounded-[9px] border border-line bg-canvas px-3 text-[13px] text-foreground outline-none focus:border-brand"
            >
              <option value="wave_compound">波段趨勢複利模式 C0（3×33% 無獲利上限）</option>
              <option value="defensive_short">防禦高勝率短打模式 V0（5倉 Inv-ATR）</option>
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className="kicker">起始本金 ({unitLabel})</span>
            <input
              type="number"
              min={isUs ? 2000 : 50000}
              step={isUs ? 5000 : 50000}
              value={capitalInput}
              onChange={(e) => setCapitalInput(Number(e.target.value))}
              className="h-9 w-36 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
            />
          </label>
          {!isUs && (
            <label className="flex items-center gap-2 pb-1.5 text-[13px] text-muted-foreground">
              <input
                type="checkbox"
                checked={oddLotInput}
                onChange={(e) => setOddLotInput(e.target.checked)}
                className="size-4 accent-brand"
              />
              允許零股
            </label>
          )}
          <button
            type="button"
            onClick={() => runReplay(capitalInput, oddLotInput, strategyMode, market)}
            disabled={loading}
            className="btn btn-primary"
          >
            <RefreshCw className={cn('size-4', loading && 'animate-spin')} />
            {loading ? '重跑因果模擬中...' : '重跑 2026 實境回放'}
          </button>
        </div>
      </header>

      {error && (
        <div className="card border border-down/40 p-4 text-sm text-down">
          執行失敗：{error}
        </div>
      )}

      {loading && !data ? (
        <div className="card p-10 text-center text-sm text-faint">正在依 2026 年逐日行情因果回放每一筆交易與 K 線圖...</div>
      ) : data && m ? (
        <>
          <section className="hatch">
            <div className="section-head">
              <div>
                <h2 className="section-title">
                  {m.start_date} ~ {m.end_date} 操盤總結（{isUs ? '美股 1 股起買' : m.odd_lot ? '零股精準控倉' : '僅整張 1000 股'}）
                </h2>
                <p className="section-sub">
                  {!isUs && `對照組（${alt?.odd_lot ? '開零股' : '不開零股'}）：全年僅成交 ${alt?.total_trades ?? 0} 筆 · 期末 ${alt?.final_equity.toLocaleString() ?? '—'} ${unitLabel} ｜ `}
                  {altStrat && `另一模式（${strategyMode === 'wave_compound' ? '防禦短打 V0' : '波段複利 C0'}）：期末 ${altStrat.final_equity.toLocaleString()} ${unitLabel} (${altStrat.total_return_pct >= 0 ? '+' : ''}${altStrat.total_return_pct.toFixed(1)}% · MDD ${altStrat.max_drawdown_pct.toFixed(1)}%)`}
                </p>
              </div>
              <span className={cn('pill', m.win_rate_pct >= 50 ? 'is-up' : 'is-warn')}>
                {data.stock_charts.length} 檔標的 · 共 {m.total_trades} 筆平倉
              </span>
            </div>
            <div className="bento">
              <div className="bento-tile">
                <div className="bento-head"><span className="bento-ico"><TrendingUp /></span>期末淨值（初 {m.initial_capital.toLocaleString()}）</div>
                <div className="bento-value">{m.final_equity.toLocaleString()}<small> {unitLabel}</small></div>
                <div className="bento-foot">
                  總報酬 {m.total_return_pct >= 0 ? '+' : ''}{m.total_return_pct.toFixed(2)}%
                </div>
              </div>
              <div className="bento-tile">
                <div className="bento-head"><span className="bento-ico"><Zap /></span>勝率 / Wilson 95% 下界</div>
                <div className="bento-value">{m.win_rate_pct.toFixed(2)}<small>%</small></div>
                <div className="bento-foot">統計下界 {m.wilson_lb_pct.toFixed(2)}% · 共 {m.total_trades} 筆</div>
              </div>
              <div className="bento-tile">
                <div className="bento-head"><span className="bento-ico"><Activity /></span>Profit Factor / Sharpe</div>
                <div className="bento-value">{m.profit_factor.toFixed(2)}</div>
                <div className="bento-foot">Sharpe {m.sharpe.toFixed(2)} · 平均曝險 {m.avg_exposure_pct}%</div>
              </div>
              <div className="bento-tile">
                <div className="bento-head"><span className="bento-ico"><ShieldAlert /></span>最大回撤 (MDD)</div>
                <div className="bento-value text-down">{m.max_drawdown_pct.toFixed(2)}<small>%</small></div>
                <div className="bento-foot">11 月後大盤廣度 &lt; 40% 空手避險</div>
              </div>
            </div>
          </section>

          <Panel
            title={`2026 年 ${isUs ? '美股' : '台股'}真實資金淨值曲線`}
            sub={isUs ? '已含雙邊 10bps 滑價（零證交稅）與隔夜跳空開盤實價' : '已含保守 0.771% 來回摩擦（手續費 6 折 + 0.3% 證交稅 + 15bps/邊滑價）與隔夜跳空實價'}
          >
            <TwEquityChart data={data.equity_curve} height={320} />
          </Panel>

          <Panel
            title={`全部買過個股的進退場 K 線圖（共 ${filteredCharts.length} 檔，依首次買進時間順序排列）`}
            sub="紅色向上箭頭「買」= T+1 開盤成交價 · 綠色/橘色向下箭頭「賣」= 出場價與淨報酬% · 黃色虛線 = 動態停損線"
            action={(
              <div className="flex flex-wrap gap-1.5">
                <button type="button" onClick={() => setFilterMode('all')} className={cn('pill cursor-pointer', filterMode === 'all' && 'is-brand')}>
                  全部 ({data.stock_charts.length})
                </button>
                <button type="button" onClick={() => setFilterMode('win')} className={cn('pill cursor-pointer', filterMode === 'win' && 'is-up')}>
                  總損益賺錢 ({data.stock_charts.filter((c) => c.net_pnl > 0).length})
                </button>
                <button type="button" onClick={() => setFilterMode('loss')} className={cn('pill cursor-pointer', filterMode === 'loss' && 'is-down')}>
                  總損益虧損 ({data.stock_charts.filter((c) => c.net_pnl <= 0).length})
                </button>
              </div>
            )}
          >
            {filteredCharts.length === 0 ? (
              <p className="p-6 text-center text-sm text-faint">此設定下無符合條件的交易圖表。</p>
            ) : (
              <div className="grid gap-5 lg:grid-cols-2">
                {filteredCharts.map((sc) => (
                  <div key={sc.symbol} className="rounded-[12px] border border-line bg-canvas p-4">
                    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <Link href={`/stocks/${sc.symbol}`} className="mono text-base font-bold text-brand-ink hover:underline">
                          {sc.symbol}
                        </Link>
                        <span className="font-semibold text-foreground">{sc.name}</span>
                        {sc.sector && <span className="pill is-brand">{sc.sector}</span>}
                      </div>
                      <div className="flex items-center gap-2 text-xs">
                        <span className="text-faint">{sc.win_count}/{sc.trade_count} 勝</span>
                        <span className={cn('pill', sc.net_pnl >= 0 ? 'is-up' : 'is-down')}>
                          {sc.net_pnl >= 0 ? '+' : ''}{sc.net_pnl.toLocaleString()} {unitLabel}
                        </span>
                      </div>
                    </div>
                    <TwCandlestickChart
                      candles={sc.candles}
                      markers={sc.markers}
                      stopLine={sc.stop_line}
                      height={300}
                    />
                    <div className="mt-2.5 flex flex-col gap-1 text-xs text-muted-foreground">
                      {sc.trades.map((tr, idx) => (
                        <div key={`${sc.symbol}-${idx}`} className="flex flex-wrap items-center justify-between gap-2 rounded bg-surface/60 px-2.5 py-1">
                          <span className="mono">
                            {tr.entry_date} ({tr.entry_price}) → {tr.exit_date} ({tr.exit_price}) · {tr.shares}股 · {tr.hold_days}日
                          </span>
                          <span className={cn('font-semibold', tr.net_pnl >= 0 ? 'text-up' : 'text-down')}>
                            {tr.return_pct >= 0 ? '+' : ''}{tr.return_pct.toFixed(2)}% ({tr.net_pnl >= 0 ? '+' : ''}{tr.net_pnl.toLocaleString()} {unitLabel} · {formatExitReasonZh(tr.exit_reason)})
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Panel>

          <Panel title={`2026 年逐筆買賣交割明細（共 ${data.trades.length} 筆）`}>
            <div className="overflow-x-auto">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>代號 / 名稱</th>
                    <th>族群</th>
                    <th>買進日</th>
                    <th>賣出日</th>
                    <th className="is-num">買價</th>
                    <th className="is-num">賣價</th>
                    <th className="is-num">股數</th>
                    <th className="is-num">天數</th>
                    <th className="is-num">報酬%</th>
                    <th className="is-num">淨損益({unitLabel})</th>
                    <th>出場原因</th>
                  </tr>
                </thead>
                <tbody>
                  {data.trades.map((t, idx) => (
                    <tr key={`${t.symbol}-${t.entry_date}-${idx}`}>
                      <td>
                        <Link href={`/stocks/${t.symbol}`} className="mono font-bold text-brand-ink hover:underline">
                          {t.symbol}
                        </Link>
                        <span className="ms-1.5 text-xs text-faint">{t.name}</span>
                      </td>
                      <td className="text-xs text-faint">{t.sector || '—'}</td>
                      <td className="mono text-xs">{t.entry_date}</td>
                      <td className="mono text-xs">{t.exit_date}</td>
                      <td className="is-num">{t.entry_price.toFixed(2)}</td>
                      <td className="is-num">{t.exit_price.toFixed(2)}</td>
                      <td className="is-num">{t.shares.toLocaleString()}</td>
                      <td className="is-num">{t.hold_days}d</td>
                      <td className={cn('is-num font-semibold', t.return_pct >= 0 ? 'text-up' : 'text-down')}>
                        {t.return_pct >= 0 ? '+' : ''}{t.return_pct.toFixed(2)}%
                      </td>
                      <td className={cn('is-num font-semibold', t.net_pnl >= 0 ? 'text-up' : 'text-down')}>
                        {t.net_pnl >= 0 ? '+' : ''}{t.net_pnl.toLocaleString()}
                      </td>
                      <td className="text-xs text-faint">{formatExitReasonZh(t.exit_reason)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </>
      ) : null}
    </div>
  );
}
