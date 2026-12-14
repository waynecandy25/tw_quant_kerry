'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { Activity, ArrowLeft, RefreshCw, ShieldAlert, TrendingUp } from 'lucide-react';
import Panel from '@/components/Panel';
import StockEntryDiagnosticCard from '@/components/quant/StockEntryDiagnosticCard';
import TwCandlestickChart from '@/components/quant/TwCandlestickChart';
import {
  type MarketScope,
  type TwHorizonType,
  type TwPriceLine,
  type TwStockAnalysis,
  fetchTwQuotes,
  fetchTwStockAnalysis,
  formatExitReasonZh,
  formatHorizonZh,
  getTwStockName,
  isTaiwanSymbol,
  normalizeTwCode,
} from '@/lib/tw-quant';
import { cn } from '@/lib/utils';

const HORIZON_OPTIONS: { value: TwHorizonType; label: string }[] = [
  { value: 'auto', label: '自動最佳週期' },
  { value: 'short', label: '短線 OU 回歸' },
  { value: 'medium', label: '中線回踩續攻' },
  { value: 'long', label: '長線結構棘輪' },
];

export default function TwStockDetailClient({ symbol, market }: { symbol: string; market?: MarketScope }) {
  const mkt: MarketScope = market ?? (isTaiwanSymbol(symbol) ? 'tw' : 'us');
  const isUs = mkt === 'us';
  const bare = isUs ? symbol.trim().toUpperCase() : normalizeTwCode(symbol);
  const stockName = getTwStockName(bare);

  const [years, setYears] = useState(3);
  const [horizon, setHorizon] = useState<TwHorizonType>('auto');
  const [data, setData] = useState<TwStockAnalysis | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchTwStockAnalysis(bare, years, horizon, mkt);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load stock analysis');
    } finally {
      setLoading(false);
    }
  }, [bare, years, horizon, mkt]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const timer = setInterval(() => {
      void fetchTwQuotes([bare], mkt)
        .then((list) => {
          const q = list[0];
          if (!q || q.price == null) return;
          setData((prev) => {
            if (!prev) return prev;
            const nextCandles = [...prev.candles];
            if (nextCandles.length > 0) {
              const last = nextCandles[nextCandles.length - 1];
              const px = q.price as number;
              nextCandles[nextCandles.length - 1] = {
                ...last,
                close: px,
                high: Math.max(last.high, px),
                low: Math.min(last.low, px),
              };
            }
            return { ...prev, live_quote: q, candles: nextCandles };
          });
        })
        .catch(() => {});
    }, 15_000);
    return () => clearInterval(timer);
  }, [bare, mkt]);

  const lq = data?.live_quote;
  const lastInd = data?.indicators[data.indicators.length - 1];
  const pct = lq?.change_pct ?? 0;
  const wr = data?.metrics.win_rate_pct ?? 0;

  const detailPriceLines: TwPriceLine[] = [];
  if (lq?.price != null) {
    detailPriceLines.push({
      price: lq.price,
      title: `即時現價 ${lq.price.toFixed(2)}`,
      color: '#e5e7eb',
      lineStyle: 'solid',
      lineWidth: 2,
    });
  }
  const openPos = data?.open_positions?.[0];
  if (openPos) {
    detailPriceLines.push(
      { price: openPos.entry_price, title: `進場成本 ${openPos.entry_price.toFixed(2)}`, color: '#38bdf8', lineStyle: 'dotted', lineWidth: 1 },
      { price: openPos.trail_stop, title: `移動停損 ${openPos.trail_stop.toFixed(2)}`, color: '#f59e0b', lineStyle: 'dashed', lineWidth: 2 },
    );
  }
  const rec = data?.recommendations?.[0];
  if (rec?.est_stop != null) {
    detailPriceLines.push({
      price: rec.est_stop,
      title: `建議停損 ${rec.est_stop.toFixed(2)}`,
      color: '#ef4444',
      lineStyle: 'dashed',
      lineWidth: 2,
    });
  }

  const resolvedStockName =
    (data?.name && data.name !== bare ? data.name : '')
    || (lq?.name && lq.name !== bare ? lq.name : '')
    || (stockName && stockName !== bare ? stockName : '');
  const titleWithName = resolvedStockName ? `${bare} ${resolvedStockName}` : bare;

  return (
    <>
      <section className="hatch">
        <div className="card flex flex-wrap items-center gap-4 p-4">
          <div className="flex min-w-0 flex-1 items-center gap-3">
            <span className="logo-well is-brand size-11 mono font-bold">{bare.slice(0, 2)}</span>
            <div className="min-w-0">
              <h1 className="truncate text-xl font-bold tracking-[-0.03em]">
                {titleWithName}
              </h1>
              <p className="mono truncate text-[12.5px] text-faint">
                {isUs ? '美股市場 (US)' : (lq?.market === 'TPEx' ? '上櫃' : '上市')} · {data?.horizon_label ?? '計算中'} · {isUs ? 'Yahoo Finance 報價 (零證交稅回測)' : '證交所即時報價'}
              </p>
            </div>
          </div>

          {lq && (
            <div className="flex items-center gap-3">
              <p className="num text-2xl font-bold tracking-[-0.03em]">
                {lq.price !== null ? (isUs ? `$${lq.price.toFixed(2)}` : `${lq.price.toFixed(2)} 元`) : '—'}
              </p>
              <span className={cn('pill', pct > 0 && 'is-up', pct < 0 && 'is-down')}>
                {lq.change !== null && lq.change_pct !== null
                  ? `${lq.change > 0 ? '+' : ''}${lq.change.toFixed(2)} (${pct > 0 ? '+' : ''}${pct.toFixed(2)}%)`
                  : '—'}
              </span>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={horizon}
              onChange={(e) => setHorizon(e.target.value as TwHorizonType)}
              className="h-9 rounded-[9px] border border-line bg-canvas px-2.5 text-sm text-foreground outline-none"
            >
              {HORIZON_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>{opt.label}</option>
              ))}
            </select>
            <select
              value={years}
              onChange={(e) => setYears(Number(e.target.value))}
              className="h-9 rounded-[9px] border border-line bg-canvas px-2.5 text-sm text-foreground outline-none"
            >
              <option value={1}>1 年</option>
              <option value={3}>3 年</option>
              <option value={5}>5 年</option>
            </select>
            <button type="button" onClick={load} disabled={loading} className="btn btn-ghost">
              <RefreshCw className={cn('size-4', loading && 'animate-spin')} />
              更新
            </button>
            <Link href="/quant" className="btn btn-primary">
              <ArrowLeft className="size-4" /> 量化雷達
            </Link>
          </div>
        </div>

        <div className="bento mt-[3px]">
          <div className="bento-tile">
            <div className="bento-head"><span className="bento-ico"><TrendingUp /></span>策略勝率 / 信賴下界</div>
            <div className={cn('bento-value', wr >= 50 ? 'text-up' : 'text-warn')}>
              {data ? `${wr.toFixed(1)}` : '—'}<small>%</small>
            </div>
            <div className="bento-foot">
              95% 下界 {data?.wilson_lb_pct?.toFixed(1) ?? '—'}% · 樣本外 {data?.oos_metrics?.win_rate_pct?.toFixed(1) ?? '—'}%
            </div>
          </div>
          <div className="bento-tile">
            <div className="bento-head"><span className="bento-ico"><TrendingUp /></span>年化報酬 / 獲利因子</div>
            <div className="bento-value">{data?.metrics.cagr_pct?.toFixed(2) ?? '—'}<small>%</small></div>
            <div className="bento-foot">獲利因子 {data?.metrics.profit_factor ?? '—'} · 共 {data?.metrics.total_trades ?? 0} 筆</div>
          </div>
          <div className="bento-tile">
            <div className="bento-head"><span className="bento-ico"><ShieldAlert /></span>最大回撤 / 持有天數</div>
            <div className="bento-value text-down">{data?.metrics.max_drawdown_pct?.toFixed(2) ?? '—'}<small>%</small></div>
            <div className="bento-foot">夏普值 {data?.metrics.sharpe?.toFixed(2) ?? '—'} · 均持 {data?.metrics.avg_hold_days ?? '—'} 日</div>
          </div>
          <div className="bento-tile">
            <div className="bento-head"><span className="bento-ico"><Activity /></span>趨勢指數 / 當日成交量</div>
            <div className="bento-value">{lastInd?.hurst?.toFixed(2) ?? '—'}</div>
            <div className="bento-foot">
              {lq
                ? isUs
                  ? `量 ${(lq.volume_shares / 1e6).toFixed(2)}M · ${lq.timestamp}`
                  : `量 ${Math.round(lq.volume_shares / 1000).toLocaleString()} 張 · ${lq.timestamp}`
                : '等待報價'}
            </div>
          </div>
        </div>
      </section>

      {error && (
        <div className="card border border-down/40 p-4 text-sm text-down">
          載入失敗：{error}
        </div>
      )}

      {data && (
        <>
          <Panel
            title={`${bare} 短 / 中 / 長線勝率比較`}
            sub={`自動推薦週期：${formatHorizonZh(data.best_horizon)}（依 95% 勝率信賴下界、樣本外勝率與獲利因子綜合排序）`}
          >
            <div className="overflow-x-auto">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>策略週期</th>
                    <th className="is-num">總勝率</th>
                    <th className="is-num">樣本外勝率</th>
                    <th className="is-num">95% 信賴下界</th>
                    <th className="is-num">獲利因子</th>
                    <th className="is-num">年化報酬</th>
                    <th className="is-num">交易筆數</th>
                    <th className="is-num">均持天數</th>
                  </tr>
                </thead>
                <tbody>
                  {data.horizon_comparison.map((row) => (
                    <tr
                      key={row.horizon}
                      onClick={() => setHorizon(row.horizon)}
                      className={cn('cursor-pointer', data.horizon === row.horizon && 'bg-brand-soft/20')}
                    >
                      <td className="font-semibold">
                        {row.label}
                        {data.best_horizon === row.horizon && (
                          <span className="pill is-brand ms-2">最佳</span>
                        )}
                      </td>
                      <td className="is-num">
                        <span className={cn('pill', (row.win_rate_pct ?? 0) >= 50 ? 'is-up' : 'is-down')}>
                          {row.win_rate_pct?.toFixed(1)}%
                        </span>
                      </td>
                      <td className="is-num">{row.oos_win_rate_pct?.toFixed(1)}%</td>
                      <td className="is-num mono">{row.wilson_lb_pct?.toFixed(1)}%</td>
                      <td className="is-num">{row.profit_factor?.toFixed(2)}</td>
                      <td className="is-num">{row.cagr_pct?.toFixed(2)}%</td>
                      <td className="is-num">{row.total_trades}</td>
                      <td className="is-num">{row.avg_hold_days}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>

          {data.entry_diagnostic && (
            <Panel
              title={`${titleWithName} 結構達標率與現價買進勝率試算`}
              sub="依 6 大多頭與回踩條件檢核結構完整度，並回測該股歷史同位階現價買進之 5 / 10 / 20 日實證勝率與風控價位"
            >
              <StockEntryDiagnosticCard
                symbol={bare}
                name={resolvedStockName}
                diagnostic={data.entry_diagnostic}
                market={isUs ? 'us' : 'tw'}
              />
            </Panel>
          )}

          {data.quant_summary && (
            <Panel
              title={`${bare} 8 大量化微結構體檢（當下最新收盤狀態）`}
              sub="嚴格因果計算之趨勢強度、主力資金流與距 52 週高點位置"
            >
              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 lg:grid-cols-8">
                <div className="card p-3">
                  <span className="kicker">ADX 趨勢強度</span>
                  <p className={cn('mt-1 num text-base font-bold', data.quant_summary.adx_14 >= 18 ? 'text-up' : 'text-faint')}>
                    {data.quant_summary.adx_14.toFixed(1)}
                  </p>
                  <span className="text-[11px] text-faint">{data.quant_summary.adx_14 >= 20 ? '強勢趨勢' : data.quant_summary.adx_14 >= 18 ? '趨勢成形' : '盤整偏弱'}</span>
                </div>
                <div className="card p-3">
                  <span className="kicker">CMF 資金流</span>
                  <p className={cn('mt-1 num text-base font-bold', data.quant_summary.cmf_20 >= 0 ? 'text-up' : 'text-down')}>
                    {data.quant_summary.cmf_20 >= 0 ? '+' : ''}{data.quant_summary.cmf_20.toFixed(3)}
                  </p>
                  <span className="text-[11px] text-faint">{data.quant_summary.cmf_20 > 0 ? '主力吸籌' : '資金流出'}</span>
                </div>
                <div className="card p-3">
                  <span className="kicker">OBV 20D斜率</span>
                  <p className={cn('mt-1 num text-base font-bold', data.quant_summary.obv_slope_20 >= 0 ? 'text-up' : 'text-down')}>
                    {data.quant_summary.obv_slope_20 >= 0 ? '+' : ''}{data.quant_summary.obv_slope_20.toFixed(3)}
                  </p>
                  <span className="text-[11px] text-faint">量價累計</span>
                </div>
                <div className="card p-3">
                  <span className="kicker">MFI 資金RSI</span>
                  <p className="mt-1 num text-base font-bold">{data.quant_summary.mfi_14.toFixed(1)}</p>
                  <span className="text-[11px] text-faint">{data.quant_summary.mfi_14 >= 80 ? '高檔過熱' : data.quant_summary.mfi_14 <= 25 ? '量價超賣' : '健康區間'}</span>
                </div>
                <div className="card p-3">
                  <span className="kicker">距52週高點</span>
                  <p className={cn('mt-1 num text-base font-bold', data.quant_summary.dist_52w_high_pct >= -15 ? 'text-up' : 'text-warn')}>
                    {data.quant_summary.dist_52w_high_pct >= 0 ? '+' : ''}{data.quant_summary.dist_52w_high_pct.toFixed(1)}%
                  </p>
                  <span className="text-[11px] text-faint">{data.quant_summary.dist_52w_high_pct >= -10 ? '近創高少套牢' : '中長回撤'}</span>
                </div>
                <div className="card p-3">
                  <span className="kicker">BB/KC 擠壓比</span>
                  <p className={cn('mt-1 num text-base font-bold', data.quant_summary.bb_kc_ratio < 1 ? 'text-brand-ink' : '')}>
                    {data.quant_summary.bb_kc_ratio.toFixed(2)}
                  </p>
                  <span className="text-[11px] text-faint">{data.quant_summary.bb_kc_ratio < 1 ? '布林壓縮蓄勢' : '通道張開'}</span>
                </div>
                <div className="card p-3">
                  <span className="kicker">Sharpe動能60</span>
                  <p className={cn('mt-1 num text-base font-bold', data.quant_summary.sharpe_mom_60 > 0 ? 'text-up' : 'text-down')}>
                    {data.quant_summary.sharpe_mom_60 >= 0 ? '+' : ''}{data.quant_summary.sharpe_mom_60.toFixed(2)}
                  </p>
                  <span className="text-[11px] text-faint">風險調整動能</span>
                </div>
                <div className="card p-3">
                  <span className="kicker">60日漲跌幅</span>
                  <p className={cn('mt-1 num text-base font-bold', data.quant_summary.ret60_pct >= 0 ? 'text-up' : 'text-down')}>
                    {data.quant_summary.ret60_pct >= 0 ? '+' : ''}{data.quant_summary.ret60_pct.toFixed(1)}%
                  </p>
                  <span className="text-[11px] text-faint">DI差 {data.quant_summary.di_spread >= 0 ? '+' : ''}{data.quant_summary.di_spread.toFixed(1)}</span>
                </div>
              </div>
            </Panel>
          )}

          <Panel
            title={`${titleWithName} K 線、即時股價與進出場停損停利線`}
            sub="白色實線 = 即時現價（每15秒自動更新）｜橘/紅虛線 = 動態停損線｜紅箭頭「買進」= 進場點｜綠/橘箭頭「賣出」= 出場點"
          >
            <TwCandlestickChart
              candles={data.candles}
              markers={data.markers}
              stopLine={data.stop_line}
              priceLines={detailPriceLines}
              height={520}
            />
          </Panel>

          <div className="grid gap-3 xl:grid-cols-2">
            <Panel title="目前訊號與移動停損狀態" sub="依最新收盤/即時報價計算之明日操作建議">
              {data.open_positions.length === 0 && data.recommendations.length === 0 ? (
                <p className="py-6 text-center text-sm text-faint">目前空手觀望，尚未觸發進場條件。</p>
              ) : (
                <div className="flex flex-col gap-2">
                  {data.open_positions.map((p) => (
                    <div key={p.symbol} className="flex items-center justify-between rounded-[10px] border border-line bg-canvas p-3">
                      <div>
                        <p className="font-semibold">持倉中 · {p.shares.toLocaleString()} 股 @ {p.entry_price}</p>
                        <p className="text-xs text-faint">進場日 {p.entry_date} · 移動停損 {p.trail_stop}</p>
                      </div>
                      <span className={cn('pill', p.unrealized_pct >= 0 ? 'is-up' : 'is-down')}>
                        {p.unrealized_pct >= 0 ? '+' : ''}{p.unrealized_pct.toFixed(2)}%
                      </span>
                    </div>
                  ))}
                  {data.recommendations.map((r, idx) => (
                    <div key={idx} className="flex items-center justify-between rounded-[10px] border border-brand/30 bg-brand-soft/30 p-3">
                      <div>
                        <p className="font-semibold">明日建議 {r.action === 'BUY' ? '買進' : '賣出'}（{formatHorizonZh(r.horizon ?? data.horizon)}）</p>
                        <p className="text-xs text-faint">參考收盤 {r.ref_close ?? '—'} · 預估停損 {r.est_stop ?? (r.reason ? formatExitReasonZh(r.reason) : '—')}</p>
                      </div>
                      <span className={cn('pill', r.action === 'BUY' ? 'is-up' : 'is-down')}>{r.action === 'BUY' ? '買進' : '賣出'}</span>
                    </div>
                  ))}
                </div>
              )}
            </Panel>

            <Panel title="進出場時間點與損益明細" sub="精確對應圖上每一次買進 / 賣出標記（已扣手續費與 0.3% 證交稅）">
              {data.trades.length === 0 ? (
                <p className="py-6 text-center text-sm text-faint">回測區間內尚無完整平倉交易。</p>
              ) : (
                <div className="max-h-[340px] overflow-auto">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>進場時間</th>
                        <th>出場時間</th>
                        <th className="is-num">進場價</th>
                        <th className="is-num">出場價</th>
                        <th className="is-num">報酬率</th>
                        <th>原因</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.trades.slice().reverse().map((tr, i) => (
                        <tr key={`${tr.entry_date}-${i}`}>
                          <td className="mono">{tr.entry_date}</td>
                          <td className="mono">{tr.exit_date}</td>
                          <td className="is-num">{tr.entry_price.toFixed(2)}</td>
                          <td className="is-num">{tr.exit_price.toFixed(2)}</td>
                          <td className="is-num">
                            <span className={cn('pill', tr.return_pct >= 0 ? 'is-up' : 'is-down')}>
                              {tr.return_pct >= 0 ? '+' : ''}{tr.return_pct.toFixed(2)}%
                            </span>
                          </td>
                          <td className="text-xs text-faint">{formatExitReasonZh(tr.exit_reason)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>
          </div>
        </>
      )}
    </>
  );
}
