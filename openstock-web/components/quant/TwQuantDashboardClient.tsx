'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import {
  Activity,
  ArrowUpRight,
  CandlestickChart,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  TrendingUp,
  Zap,
} from 'lucide-react';
import Panel from '@/components/Panel';
import TwCandlestickChart from '@/components/quant/TwCandlestickChart';
import TwEquityChart from '@/components/quant/TwEquityChart';
import { useMarketScope } from '@/components/quant/MarketScopeProvider';
import {
  DEFAULT_TW_UNIVERSE,
  DEFAULT_US_UNIVERSE,
  QUANT_API_BASE,
  type TwAuditReport,
  type TwHorizonType,
  type TwLiveQuote,
  type TwPortfolioBacktestResult,
  type TwScreenResult,
  type TwStockAnalysis,
  fetchAuditReport,
  fetchTwQuotes,
  fetchTwStockAnalysis,
  formatExitReasonZh,
  formatHorizonZh,
  screenHighWinrateUniverse,
} from '@/lib/tw-quant';
import { cn } from '@/lib/utils';

type WorkspaceMode = 'screen' | 'portfolio' | 'audit';

export default function TwQuantDashboardClient() {
  const { market } = useMarketScope();
  const isUs = market === 'us';
  const defaultUni = isUs ? DEFAULT_US_UNIVERSE : DEFAULT_TW_UNIVERSE;

  const [mode, setMode] = useState<WorkspaceMode>('screen');

  // Live quotes
  const [quotes, setQuotes] = useState<TwLiveQuote[]>([]);
  const [quotesError, setQuotesError] = useState<string | null>(null);
  const [quotesLoading, setQuotesLoading] = useState(false);

  // High-winrate large-universe screening state
  const [topN, setTopN] = useState(isUs ? 180 : 200);
  const [screenYears, setScreenYears] = useState(3);
  const [minWinRate, setMinWinRate] = useState(50);
  const [screenHorizon, setScreenHorizon] = useState<TwHorizonType>('auto');
  const [screenResult, setScreenResult] = useState<TwScreenResult | null>(null);
  const [screenLoading, setScreenLoading] = useState(false);
  const [screenError, setScreenError] = useState<string | null>(null);

  // Selected stock chart preview right inside /quant
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);
  const [selectedHorizon, setSelectedHorizon] = useState<TwHorizonType>('auto');
  const [selectedAnalysis, setSelectedAnalysis] = useState<TwStockAnalysis | null>(null);
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const chartSectionRef = useRef<HTMLDivElement>(null);

  // Portfolio rotation backtest state
  const [universeText, setUniverseText] = useState(defaultUni.join(','));
  const [years, setYears] = useState(3);
  const [initialCapital, setInitialCapital] = useState(1_000_000);
  const [maxPositions, setMaxPositions] = useState(6);
  const [momPeriod, setMomPeriod] = useState(20);
  const [hurstThresh, setHurstThresh] = useState(0.53);
  const [atrMult, setAtrMult] = useState(2.2);
  const [maxHoldDays, setMaxHoldDays] = useState(12);
  const [useRegimeFilter, setUseRegimeFilter] = useState(true);
  const [btResult, setBtResult] = useState<TwPortfolioBacktestResult | null>(null);
  const [btLoading, setBtLoading] = useState(false);
  const [btError, setBtError] = useState<string | null>(null);
  const [auditReport, setAuditReport] = useState<TwAuditReport | null>(null);
  const [auditLoading, setAuditLoading] = useState(false);

  const loadAudit = useCallback(async () => {
    setAuditLoading(true);
    try {
      const rep = await fetchAuditReport();
      setAuditReport(rep);
    } catch {
      setAuditReport(null);
    } finally {
      setAuditLoading(false);
    }
  }, []);

  const loadQuotes = useCallback(async (mkt = market) => {
    setQuotesLoading(true);
    setQuotesError(null);
    try {
      const syms = (mkt === 'us' ? DEFAULT_US_UNIVERSE : DEFAULT_TW_UNIVERSE).slice(0, 8);
      const list = await fetchTwQuotes(syms, mkt);
      setQuotes(list);
    } catch (err) {
      setQuotesError(err instanceof Error ? err.message : 'Failed to load live quotes');
    } finally {
      setQuotesLoading(false);
    }
  }, [market]);

  const inspectStockChart = useCallback(async (sym: string, h: TwHorizonType = 'auto', yrs = 3, scrollToChart = false, mkt = market) => {
    setSelectedSymbol(sym);
    setSelectedHorizon(h);
    setAnalysisLoading(true);
    setAnalysisError(null);
    if (scrollToChart) {
      setTimeout(() => {
        chartSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }, 50);
    }
    try {
      const res = await fetchTwStockAnalysis(sym, yrs, h, mkt);
      setSelectedAnalysis(res);
    } catch (err) {
      setSelectedAnalysis(null);
      setAnalysisError(err instanceof Error ? err.message : `無法載入 ${sym} K 線資料`);
    } finally {
      setAnalysisLoading(false);
    }
  }, [market]);

  const runScreen = useCallback(async (overrideTopN?: number, mkt = market) => {
    setScreenLoading(true);
    setScreenError(null);
    try {
      const res = await screenHighWinrateUniverse({
        top_n: overrideTopN ?? topN,
        years: screenYears,
        min_win_rate_pct: minWinRate,
        horizon: screenHorizon,
        market: mkt,
      });
      setScreenResult(res);
      if (res.qualified_stocks.length > 0) {
        const first = res.qualified_stocks[0];
        void inspectStockChart(first.symbol, first.best_horizon, screenYears, false, mkt);
      }
    } catch (err) {
      setScreenError(err instanceof Error ? err.message : 'Universe screen failed');
    } finally {
      setScreenLoading(false);
    }
  }, [inspectStockChart, market, minWinRate, screenHorizon, screenYears, topN]);

  const runBacktest = useCallback(async () => {
    setBtLoading(true);
    setBtError(null);
    try {
      const symbols = universeText.split(',').map((s) => s.trim()).filter(Boolean);
      const res = await fetch(`${QUANT_API_BASE}/api/backtest/portfolio`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          market,
          symbols,
          years,
          walk_forward: true,
          config: {
            initial_capital: initialCapital,
            max_positions: maxPositions,
            mom_period: momPeriod,
            hurst_thresh: hurstThresh,
            atr_mult: atrMult,
            max_hold_days: maxHoldDays,
            use_regime_filter: useRegimeFilter,
          },
        }),
      });
      const payload = await res.json();
      if (!res.ok) throw new Error(payload.error || `Backtest API failed (${res.status})`);
      setBtResult(payload);
    } catch (err) {
      setBtError(err instanceof Error ? err.message : 'Backtest request failed');
    } finally {
      setBtLoading(false);
    }
  }, [atrMult, hurstThresh, initialCapital, market, maxHoldDays, maxPositions, momPeriod, universeText, useRegimeFilter, years]);

  useEffect(() => {
    const nextTop = market === 'us' ? 180 : 200;
    const nextUni = (market === 'us' ? DEFAULT_US_UNIVERSE : DEFAULT_TW_UNIVERSE).join(',');
    setTopN(nextTop);
    setUniverseText(nextUni);
    setQuotes([]);
    setScreenResult(null);
    setSelectedSymbol(null);
    setSelectedAnalysis(null);
    setBtResult(null);
    void loadQuotes(market);
    void runScreen(nextTop, market);
    // Re-hydrate cleanly whenever user toggles TW <-> US
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [market]);

  const pm = screenResult?.portfolio_metrics;
  const wf = screenResult?.walkforward_metrics;
  const bm = btResult?.metrics;
  const cagr = bm?.cagr_pct ?? 0;

  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title">{isUs ? '美股高勝率數學選股 & 短中長線回測' : '台股高勝率數學選股 & 短中長線回測'}</h1>
          <p className="page-sub">
            {isUs
              ? '短線均值回歸 · 中線排列回踩 · 長線結構趨勢｜T+1 開盤撮合、零證交稅與財報避險'
              : '短線均值回歸 · 中線排列回踩 · 長線結構趨勢｜T+1 開盤撮合、含 0.3% 證交稅與漲跌停限制'}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setMode('screen')}
            className={cn('btn', mode === 'screen' ? 'btn-primary' : 'btn-ghost')}
          >
            <Search className="size-4" /> 大量選股 &amp; 短中長線勝率
          </button>
          <button
            type="button"
            onClick={() => {
              setMode('portfolio');
              if (!btResult && !btLoading) void runBacktest();
            }}
            className={cn('btn', mode === 'portfolio' ? 'btn-primary' : 'btn-ghost')}
          >
            <TrendingUp className="size-4" /> 多股動能輪動回測
          </button>
          <button
            type="button"
            onClick={() => {
              setMode('audit');
              if (!auditReport && !auditLoading) void loadAudit();
            }}
            className={cn('btn', mode === 'audit' ? 'btn-primary' : 'btn-ghost')}
          >
            <ShieldAlert className="size-4" /> 反回測幻覺稽核
          </button>
          <button type="button" onClick={() => loadQuotes()} disabled={quotesLoading} className="btn btn-ghost">
            <RefreshCw className={cn('size-4', quotesLoading && 'animate-spin')} />
            更新當日股價
          </button>
        </div>
      </header>

      {/* Live Quote Strip */}
      <section className="hatch">
        <div className="section-head">
          <div>
            <h2 className="section-title">
              {isUs ? '當日美股即時 / 收盤報價（Yahoo Finance）' : '當日即時盤中 / 收盤報價（證交所即時報價）'}
            </h2>
            <p className="section-sub">點擊任一檔標的直接開啟個股分頁與進出場訊號圖</p>
          </div>
          {quotes[0]?.timestamp && <span className="pill is-brand mono">{quotes[0].timestamp}</span>}
        </div>
        {quotesError ? (
          <div className="card p-4 text-sm text-down">即時報價連線失敗：{quotesError}</div>
        ) : (
          <div className="bento">
            {(quotes.length > 0 ? quotes : defaultUni.slice(0, 4).map((sym) => ({
              symbol: sym,
              name: sym,
              market: isUs ? 'US' : 'TWSE',
              price: null,
              change: null,
              change_pct: null,
              volume_shares: 0,
              timestamp: '',
              is_delayed_or_closed: true,
              prev_close: null,
              open: null,
              high: null,
              low: null,
              best_bids: [],
              best_asks: [],
            }))).map((q) => {
              const pct = q.change_pct ?? 0;
              return (
                <Link
                  key={q.symbol}
                  href={`/stocks/${q.symbol}`}
                  className="bento-tile group transition-colors hover:bg-hover"
                >
                  <div className="bento-head">
                    <span className="mono font-bold text-foreground">{q.symbol}</span>
                    <span className="truncate">{q.name}</span>
                    <ArrowUpRight className="ms-auto size-4 opacity-0 transition-opacity group-hover:opacity-100" />
                  </div>
                  <div className="bento-value">{q.price !== null ? (isUs ? `$${q.price.toFixed(2)}` : q.price.toFixed(2)) : '—'}</div>
                  <div className="bento-foot">
                    <span className={cn('pill', pct > 0 && 'is-up', pct < 0 && 'is-down')}>
                      {q.change_pct !== null ? `${pct > 0 ? '+' : ''}${pct.toFixed(2)}%` : '—'}
                    </span>
                    <span className="mono ms-auto">
                      {isUs ? `量 ${(q.volume_shares / 1e6).toFixed(1)}M` : `量 ${Math.round(q.volume_shares / 1000).toLocaleString()} 張`}
                    </span>
                  </div>
                </Link>
              );
            })}
          </div>
        )}
      </section>

      {mode === 'screen' ? (
        <>
          <Panel
            title={isUs ? '大量美股高勝率掃描設定' : '大量台股高勝率掃描設定'}
            sub={isUs
              ? '自動抓取 S&P 500 + Nasdaq 100 高流動性核心標的與 GICS 產業分類，同步對比短/中/長線並以樣本外 (OOS) 驗證'
              : '自動從 TWSE / TPEx OpenAPI 抓取成交額前 N 大流動性標的，同步對比短/中/長線並以樣本外 (OOS) 驗證'}
            action={(
              <button type="button" onClick={() => runScreen()} disabled={screenLoading} className="btn btn-primary">
                <Play className="size-4" />
                {screenLoading ? '全市場回測掃描中...' : `掃描前 ${topN} 大${isUs ? '美股' : '台股'}`}
              </button>
            )}
          >
            <div className="grid gap-3 md:grid-cols-4">
              <label className="flex flex-col gap-1">
                <span className="kicker">掃描股票數量 (成交額前 N 大)</span>
                <input
                  type="number"
                  min={15}
                  max={220}
                  step={10}
                  value={topN}
                  onChange={(e) => setTopN(Number(e.target.value))}
                  className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="kicker">回測歷史年數</span>
                <input
                  type="number"
                  min={1}
                  max={5}
                  value={screenYears}
                  onChange={(e) => setScreenYears(Number(e.target.value))}
                  className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="kicker">最低勝率篩選門檻 (%)</span>
                <input
                  type="number"
                  min={40}
                  max={80}
                  value={minWinRate}
                  onChange={(e) => setMinWinRate(Number(e.target.value))}
                  className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="kicker">策略週期檢視</span>
                <select
                  value={screenHorizon}
                  onChange={(e) => setScreenHorizon(e.target.value as TwHorizonType)}
                  className="h-9 rounded-[9px] border border-line bg-canvas px-3 text-[13px] text-foreground outline-none focus:border-brand"
                >
                  <option value="auto">自動挑選各股最高勝率週期</option>
                  <option value="short">只看短線 OU 回歸 (3-10日)</option>
                  <option value="medium">只看中線回踩續攻 (10-30日)</option>
                  <option value="long">只看長線結構棘輪 (30-80日)</option>
                </select>
              </label>
            </div>
          </Panel>

          {screenError && (
            <div className="card border border-down/40 p-4 text-sm text-down">
              掃描失敗：{screenError}
            </div>
          )}

          {screenResult && (
            <>
              {/* Short vs Medium vs Long Arena */}
              <section className="hatch">
                <div className="section-head">
                  <div>
                    <h2 className="section-title">
                      短・中・長線數學策略勝率對比（掃描 {screenResult.scanned_count} 檔{isUs ? '美股' : '台股'}）
                    </h2>
                    <p className="section-sub">
                      {isUs
                        ? '已對每檔美股套用 T+1 開盤撮合與零證交稅滑價模型；保本棘輪在獲利覆蓋成本後鎖住勝率'
                        : '已對每檔股票套用 T+1 開盤撮合、0.3% 證交稅與 ±10% 漲跌停約束；保本棘輪在獲利覆蓋成本後鎖住勝率'}
                    </p>
                  </div>
                  <span className="pill is-brand">
                    全市場最佳週期：{formatHorizonZh(screenResult.best_overall_horizon)}
                  </span>
                </div>
                <div className="grid gap-3 md:grid-cols-3">
                  {screenResult.horizon_summary.map((h) => (
                    <div
                      key={h.horizon}
                      className={cn(
                        'card flex flex-col gap-2 p-4',
                        h.horizon === screenResult.best_overall_horizon && 'ring-1 ring-brand/60',
                      )}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-bold text-foreground">{h.label}</span>
                        <span className={cn('pill', h.aggregate_win_rate_pct >= 50 ? 'is-up' : 'is-down')}>
                          勝率 {h.aggregate_win_rate_pct.toFixed(1)}%
                        </span>
                      </div>
                      <div className="grid grid-cols-2 gap-2 pt-1 text-[12.5px]">
                        <div>
                          <span className="text-faint">95% 勝率信賴下界</span>
                          <p className="num font-semibold">{h.wilson_lb_pct.toFixed(1)}%</p>
                        </div>
                        <div>
                          <span className="text-faint">樣本外平均勝率</span>
                          <p className="num font-semibold">{h.mean_oos_win_rate_pct.toFixed(1)}%</p>
                        </div>
                        <div>
                          <span className="text-faint">總體獲利因子</span>
                          <p className="num font-semibold">{h.aggregate_profit_factor.toFixed(2)}</p>
                        </div>
                        <div>
                          <span className="text-faint">達標 ≥50% 標的佔比</span>
                          <p className="num font-semibold">{h.stocks_above_50_pct.toFixed(1)}%</p>
                        </div>
                      </div>
                      <p className="text-xs text-faint">
                        總交易 {h.total_trades.toLocaleString()} 筆 · 平均持倉 {h.avg_hold_days} 日
                      </p>
                    </div>
                  ))}
                </div>
              </section>

              {/* Combined High-Winrate Portfolio KPIs + Equity Curve */}
              {pm && (
                <section className="hatch">
                  <div className="section-head">
                    <div>
                      <h2 className="section-title">
                        精選高勝率組合回測（Top {Math.min(10, screenResult.qualified_stocks.length)} 檔等權重組合）
                      </h2>
                      <p className="section-sub">
                        合格（勝率 ≥ {minWinRate}% 且 PF ≥ 1.05）共 {screenResult.qualified_count} 檔
                      </p>
                    </div>
                    <span className={cn('pill', (pm.win_rate_pct ?? 0) >= 50 ? 'is-up' : 'is-warn')}>
                      組合總勝率 {pm.win_rate_pct?.toFixed(1)}%
                    </span>
                  </div>
                  <div className="bento">
                    <div className="bento-tile">
                      <div className="bento-head"><span className="bento-ico"><TrendingUp /></span>組合勝率</div>
                      <div className="bento-value text-up">{pm.win_rate_pct?.toFixed(1)}<small>%</small></div>
                      <div className="bento-foot">獲利因子 {pm.profit_factor} · 共 {pm.total_trades} 筆</div>
                    </div>
                    <div className="bento-tile">
                      <div className="bento-head"><span className="bento-ico"><Zap /></span>年化報酬率</div>
                      <div className="bento-value">{pm.cagr_pct?.toFixed(2)}<small>%</small></div>
                      <div className="bento-foot">夏普值 {pm.sharpe} · 索提諾 {pm.sortino}</div>
                    </div>
                    <div className="bento-tile">
                      <div className="bento-head"><span className="bento-ico"><ShieldAlert /></span>最大回撤</div>
                      <div className="bento-value text-down">{pm.max_drawdown_pct?.toFixed(2)}<small>%</small></div>
                      <div className="bento-foot">均持 {pm.avg_hold_days} 日</div>
                    </div>
                    <div className="bento-tile">
                      <div className="bento-head"><span className="bento-ico"><Activity /></span>資金利用率</div>
                      <div className="bento-value">{pm.avg_capital_utilization_pct?.toFixed(1)}<small>%</small></div>
                      <div className="bento-foot">總報酬 {pm.total_return_pct?.toFixed(1)}%</div>
                    </div>
                  </div>
                </section>
              )}

              {screenResult.portfolio_equity_curve.length > 0 && (
                <Panel title="精選高勝率組合淨值走勢（新台幣）" sub="樣本內篩選前 15 檔動態 5 槽位配置曲線">
                  <TwEquityChart data={screenResult.portfolio_equity_curve} height={260} />
                </Panel>
              )}

              {wf && wf.total_trades !== undefined && (
                <section className="hatch">
                  <div className="section-head">
                    <div>
                      <h2 className="section-title">純滾動樣本外真實組合績效（無未來選股偏差）</h2>
                      <p className="section-sub">
                        每季僅依據過去已平倉交易重新篩選前 12 檔合格標的，再以 5 槽位動態資金嚴格向前執行
                      </p>
                    </div>
                    <span className={cn('pill', (wf.win_rate_pct ?? 0) >= 50 ? 'is-up' : 'is-warn')}>
                      樣本外勝率 {wf.win_rate_pct?.toFixed(1)}%
                    </span>
                  </div>
                  <div className="bento">
                    <div className="bento-tile">
                      <div className="bento-head"><span className="bento-ico"><TrendingUp /></span>樣本外勝率</div>
                      <div className={cn('bento-value', (wf.win_rate_pct ?? 0) >= 50 ? 'text-up' : 'text-warn')}>
                        {wf.win_rate_pct?.toFixed(1)}<small>%</small>
                      </div>
                      <div className="bento-foot">獲利因子 {wf.profit_factor} · 共 {wf.total_trades} 筆交易</div>
                    </div>
                    <div className="bento-tile">
                      <div className="bento-head"><span className="bento-ico"><Zap /></span>樣本外年化報酬</div>
                      <div className="bento-value">{wf.cagr_pct?.toFixed(2)}<small>%</small></div>
                      <div className="bento-foot">夏普值 {wf.sharpe} · 索提諾 {wf.sortino}</div>
                    </div>
                    <div className="bento-tile">
                      <div className="bento-head"><span className="bento-ico"><ShieldAlert /></span>樣本外最大回撤</div>
                      <div className="bento-value text-down">{wf.max_drawdown_pct?.toFixed(2)}<small>%</small></div>
                      <div className="bento-foot">均持 {wf.avg_hold_days} 日</div>
                    </div>
                    <div className="bento-tile">
                      <div className="bento-head"><span className="bento-ico"><Activity /></span>資金利用率</div>
                      <div className="bento-value">{wf.avg_capital_utilization_pct?.toFixed(1)}<small>%</small></div>
                      <div className="bento-foot">樣本外總報酬 {wf.total_return_pct?.toFixed(1)}%</div>
                    </div>
                  </div>
                </section>
              )}

              {screenResult.walkforward_equity_curve && screenResult.walkforward_equity_curve.length > 0 && (
                <Panel title={`純樣本外滾動淨值曲線（${isUs ? '美元 USD' : '新台幣'}）`} sub="完全消除事後選股偏差後的真實淨值軌跡">
                  <TwEquityChart data={screenResult.walkforward_equity_curve} height={260} />
                </Panel>
              )}

              {/* Screened High-Winrate Stocks Table */}
              <Panel
                title={`高勝率${isUs ? '美股' : '台股'}篩選榜（${screenResult.qualified_stocks.length} 檔）`}
                sub="點擊「圖表與時間點」立即在下方繪製 K 線與每次進出場時間點標記"
              >
                <div className="max-h-[420px] overflow-auto">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>代號 / 名稱</th>
                        <th>最佳週期</th>
                        <th className="is-num">當日現價</th>
                        <th className="is-num">總勝率</th>
                        <th className="is-num">樣本外勝率</th>
                        <th className="is-num">95% 信賴下界</th>
                        <th className="is-num">獲利因子</th>
                        <th className="is-num">年化報酬</th>
                        <th className="is-num">筆數</th>
                        <th>明日訊號</th>
                        <th>圖表</th>
                      </tr>
                    </thead>
                    <tbody>
                      {screenResult.qualified_stocks.map((r) => (
                        <tr
                          key={r.symbol}
                          className={cn(selectedSymbol === r.symbol && 'bg-brand-soft/20')}
                        >
                          <td>
                            <Link href={`/stocks/${r.symbol}`} className="mono font-bold text-brand-ink hover:underline">
                              {r.symbol}
                            </Link>
                            <span className="ms-2 text-xs text-faint">{r.name}</span>
                          </td>
                          <td className="text-xs">{r.horizon_label}</td>
                          <td className="is-num mono">
                            {r.live_price !== null ? r.live_price.toFixed(2) : '—'}
                          </td>
                          <td className="is-num">
                            <span className={cn('pill', r.win_rate_pct >= 50 ? 'is-up' : 'is-down')}>
                              {r.win_rate_pct.toFixed(1)}%
                            </span>
                          </td>
                          <td className="is-num">
                            <span className={cn('pill', r.oos_win_rate_pct >= 50 ? 'is-up' : 'is-warn')}>
                              {r.oos_win_rate_pct.toFixed(1)}%
                            </span>
                          </td>
                          <td className="is-num mono">{r.wilson_lb_pct.toFixed(1)}%</td>
                          <td className="is-num">{r.profit_factor.toFixed(2)}</td>
                          <td className="is-num">{r.cagr_pct.toFixed(1)}%</td>
                          <td className="is-num">{r.total_trades}</td>
                          <td>
                            {r.next_action ? (
                              <span className={cn('pill', r.next_action.action === 'BUY' ? 'is-up' : 'is-down')}>
                                {r.next_action.action === 'BUY' ? '買進' : '賣出'}
                              </span>
                            ) : r.open_position ? (
                              <span className="pill is-brand">持倉中</span>
                            ) : (
                              <span className="text-xs text-faint">觀望</span>
                            )}
                          </td>
                          <td>
                            <button
                              type="button"
                              onClick={() => void inspectStockChart(r.symbol, r.best_horizon, screenYears, true)}
                              className={cn(
                                'btn h-7 px-2.5 text-xs',
                                selectedSymbol === r.symbol ? 'btn-primary' : 'btn-ghost',
                              )}
                            >
                              <CandlestickChart className="size-3.5" />
                              {selectedSymbol === r.symbol ? '顯示中' : '進出場圖'}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Panel>

              {/* Inline Selected Stock Chart with Entry/Exit Timestamps */}
              {selectedSymbol && (
                <div ref={chartSectionRef}>
                  <Panel
                    title={`${selectedSymbol} 進出場時間點與 K 線回測圖（${selectedAnalysis?.horizon_label ?? formatHorizonZh(selectedHorizon)}）`}
                    sub="紅箭頭「買進」= 進場時間點｜綠/橘箭頭「賣出」= 出場時間點與損益｜橘色虛線 = 移動保本停損線"
                    action={(
                      <div className="flex items-center gap-2">
                        <select
                          value={selectedHorizon}
                          onChange={(e) => void inspectStockChart(selectedSymbol, e.target.value as TwHorizonType, screenYears, false)}
                          className="h-8 rounded-[8px] border border-line bg-canvas px-2 text-xs text-foreground outline-none"
                        >
                          <option value="short">短線 OU 回歸</option>
                          <option value="medium">中線回踩續攻</option>
                          <option value="long">長線結構棘輪</option>
                        </select>
                        <Link href={`/stocks/${selectedSymbol}`} className="btn btn-ghost h-8 text-xs">
                          開成獨立分頁 <ArrowUpRight className="size-3.5" />
                        </Link>
                      </div>
                    )}
                  >
                    {analysisLoading ? (
                      <div className="flex h-[460px] items-center justify-center text-sm text-faint">
                        載入 {selectedSymbol} K 線與進出場標記中...
                      </div>
                    ) : analysisError ? (
                      <div className="py-8 text-center text-sm text-down">
                        載入 {selectedSymbol} 圖表失敗：{analysisError}
                      </div>
                    ) : selectedAnalysis ? (
                    <div className="flex flex-col gap-4">
                      <TwCandlestickChart
                        candles={selectedAnalysis.candles}
                        markers={selectedAnalysis.markers}
                        stopLine={selectedAnalysis.stop_line}
                        height={460}
                      />
                      {selectedAnalysis.trades.length > 0 && (
                        <div className="max-h-[240px] overflow-auto">
                          <table className="data-table">
                            <thead>
                              <tr>
                                <th>進場時間點</th>
                                <th>出場時間點</th>
                                <th className="is-num">進場價</th>
                                <th className="is-num">出場價</th>
                                <th className="is-num">持有天數</th>
                                <th className="is-num">報酬率</th>
                                <th>出場原因</th>
                              </tr>
                            </thead>
                            <tbody>
                              {selectedAnalysis.trades.slice().reverse().map((tr, i) => (
                                <tr key={`${tr.entry_date}-${i}`}>
                                  <td className="mono">{tr.entry_date}</td>
                                  <td className="mono">{tr.exit_date}</td>
                                  <td className="is-num">{tr.entry_price.toFixed(2)}</td>
                                  <td className="is-num">{tr.exit_price.toFixed(2)}</td>
                                  <td className="is-num">{tr.hold_days}</td>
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
                    </div>
                  ) : (
                    <p className="py-8 text-center text-sm text-faint">無法載入該標的圖表資料。</p>
                  )}
                  </Panel>
                </div>
              )}
            </>
          )}
        </>
      ) : mode === 'portfolio' ? (
        <>
          <Panel
            title="多股動態輪動策略參數（高報酬輪動模式）"
            sub="突破動能 + 赫斯特趨勢指數 + 投信外資籌碼 + 大盤廣度控倉"
            action={(
              <button type="button" onClick={runBacktest} disabled={btLoading} className="btn btn-primary">
                <Play className="size-4" />
                {btLoading ? '運算回測中...' : '重跑輪動回測'}
              </button>
            )}
          >
            <div className="grid gap-3 md:grid-cols-4 xl:grid-cols-8">
              <label className="flex flex-col gap-1 md:col-span-4 xl:col-span-4">
                <span className="kicker">標的池 (逗號分隔代號)</span>
                <input
                  value={universeText}
                  onChange={(e) => setUniverseText(e.target.value)}
                  className="h-9 rounded-[9px] border border-line bg-canvas px-3 mono text-[13px] text-foreground outline-none focus:border-brand"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="kicker">回測年數</span>
                <input
                  type="number"
                  min={1}
                  max={8}
                  value={years}
                  onChange={(e) => setYears(Number(e.target.value))}
                  className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="kicker">初始資金 (NTD)</span>
                <input
                  type="number"
                  step={100000}
                  value={initialCapital}
                  onChange={(e) => setInitialCapital(Number(e.target.value))}
                  className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="kicker">最大持倉數</span>
                <input
                  type="number"
                  min={1}
                  max={12}
                  value={maxPositions}
                  onChange={(e) => setMaxPositions(Number(e.target.value))}
                  className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="kicker">動能週期 (日)</span>
                <input
                  type="number"
                  min={10}
                  max={60}
                  value={momPeriod}
                  onChange={(e) => setMomPeriod(Number(e.target.value))}
                  className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="kicker">DFA Hurst &gt;</span>
                <input
                  type="number"
                  step={0.01}
                  min={0.45}
                  max={0.75}
                  value={hurstThresh}
                  onChange={(e) => setHurstThresh(Number(e.target.value))}
                  className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="kicker">ATR 停損倍數</span>
                <input
                  type="number"
                  step={0.1}
                  min={1.2}
                  max={4.5}
                  value={atrMult}
                  onChange={(e) => setAtrMult(Number(e.target.value))}
                  className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="kicker">時間停損 (日)</span>
                <input
                  type="number"
                  min={3}
                  max={40}
                  value={maxHoldDays}
                  onChange={(e) => setMaxHoldDays(Number(e.target.value))}
                  className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
                />
              </label>
              <label className="flex items-center gap-2 pt-5 text-[13px] text-muted-foreground">
                <input
                  type="checkbox"
                  checked={useRegimeFilter}
                  onChange={(e) => setUseRegimeFilter(e.target.checked)}
                  className="size-4 accent-brand"
                />
                大盤廣度體制控倉
              </label>
            </div>
          </Panel>

          {btError && (
            <div className="card border border-down/40 p-4 text-sm text-down">
              回測引擎連線失敗：{btError}（請確認 Python REST API 是否已於 <code>{QUANT_API_BASE}</code> 啟動）
            </div>
          )}

          {btResult && (
            <>
              <section className="hatch">
                <div className="section-head">
                  <div>
                    <h2 className="section-title">多股輪動組合績效總覽</h2>
                    <p className="section-sub">已載入 {btResult.universe_loaded.length} 檔標的</p>
                  </div>
                  <span className={cn('pill', cagr >= 50 ? 'is-up' : 'is-brand')}>
                    {cagr >= 50 ? '達標 50% 年化報酬' : `距 50% 目標差 ${(50 - cagr).toFixed(1)}%`}
                  </span>
                </div>
                <div className="bento">
                  <div className="bento-tile">
                    <div className="bento-head"><span className="bento-ico"><TrendingUp /></span>年化報酬率</div>
                    <div className="bento-value">{cagr.toFixed(2)}<small>%</small></div>
                    <div className="bento-foot">總報酬 {bm?.total_return_pct?.toFixed(2)}%</div>
                  </div>
                  <div className="bento-tile">
                    <div className="bento-head"><span className="bento-ico"><Zap /></span>夏普值 / 索提諾</div>
                    <div className="bento-value">{bm?.sharpe?.toFixed(2)} <small>/ {bm?.sortino?.toFixed(2)}</small></div>
                    <div className="bento-foot">卡瑪 {bm?.calmar?.toFixed(2)} · 年化波動 {bm?.annual_vol_pct?.toFixed(1)}%</div>
                  </div>
                  <div className="bento-tile">
                    <div className="bento-head"><span className="bento-ico"><ShieldAlert /></span>最大回撤</div>
                    <div className="bento-value text-down">{bm?.max_drawdown_pct?.toFixed(2)}<small>%</small></div>
                    <div className="bento-foot">平均持倉 {bm?.avg_hold_days} 日</div>
                  </div>
                  <div className="bento-tile">
                    <div className="bento-head"><span className="bento-ico"><Activity /></span>勝率 / 資金利用率</div>
                    <div className="bento-value">{bm?.win_rate_pct?.toFixed(1)}<small>%</small></div>
                    <div className="bento-foot">獲利因子 {bm?.profit_factor} · 利用率 {bm?.avg_capital_utilization_pct}%</div>
                  </div>
                </div>
              </section>

              <Panel title="投資組合淨值曲線（新台幣）" sub="動態輪動淨值走勢圖">
                <TwEquityChart data={btResult.equity_curve} />
              </Panel>
            </>
          )}
        </>
      ) : (
        <>
          <Panel
            title="反回測幻覺嚴格稽核總覽（7 年台股完整多空週期）"
            sub="嚴格先切 2019–2023 樣本內定案，再單次執行 2024–2026 封印樣本外，並誠實記錄總試驗次數"
            action={(
              <button type="button" onClick={loadAudit} disabled={auditLoading} className="btn btn-ghost">
                <RefreshCw className={cn('size-4', auditLoading && 'animate-spin')} /> 重新讀取稽核檔
              </button>
            )}
          >
            {auditLoading ? (
              <p className="py-8 text-center text-sm text-faint">讀取稽核報告中...</p>
            ) : !auditReport ? (
              <p className="py-8 text-center text-sm text-faint">尚未找到稽核紀錄。</p>
            ) : (
              <div className="flex flex-col gap-4">
                <div className="bento">
                  <div className="bento-tile">
                    <div className="bento-head"><span className="bento-ico"><Activity /></span>誠實累積試驗次數</div>
                    <div className="bento-value">{auditReport.trial_registry.total_trials}<small> 次</small></div>
                    <div className="bento-foot">包含所有失敗與調整版本</div>
                  </div>
                  <div className="bento-tile">
                    <div className="bento-head"><span className="bento-ico"><ShieldAlert /></span>保守雙邊摩擦成本</div>
                    <div className="bento-value">0.77<small>%</small></div>
                    <div className="bento-foot">
                      手續費 {auditReport.conservative_costs.fee_discount * 10} 折 + 0.3% 稅 + 單邊 {auditReport.conservative_costs.slippage_bps} bps
                    </div>
                  </div>
                  <div className="bento-tile">
                    <div className="bento-head"><span className="bento-ico"><TrendingUp /></span>2022 空頭組合回撤</div>
                    <div className="bento-value text-down">
                      {auditReport.latest_in_sample?.bad_weather_2022_portfolio.max_drawdown_pct?.toFixed(2) ?? '—'}<small>%</small>
                    </div>
                    <div className="bento-foot">
                      2022 年報酬 {auditReport.latest_in_sample?.bad_weather_2022_portfolio.return_pct?.toFixed(2) ?? '—'}%
                    </div>
                  </div>
                  <div className="bento-tile">
                    <div className="bento-head"><span className="bento-ico"><Zap /></span>封印樣本外短線勝率</div>
                    <div className="bento-value text-up">
                      {auditReport.sealed_oos?.oos_horizons.horizons[0]?.win_rate_pct.toFixed(2) ?? '—'}<small>%</small>
                    </div>
                    <div className="bento-foot">
                      樣本數 {auditReport.sealed_oos?.oos_horizons.horizons[0]?.total_trades ?? 0} 筆 · p={auditReport.sealed_oos?.oos_horizons.horizons[0]?.binomial_p_value ?? '—'}
                    </div>
                  </div>
                </div>

                {auditReport.sealed_oos && (
                  <Panel
                    title={`單次封印樣本外驗證結果（${auditReport.sealed_oos.oos_horizons.window}，設定雜湊 ${auditReport.sealed_oos.config_hash}）`}
                    sub="鎖定僅執行這一次，禁止回頭依後段成績微調參數"
                  >
                    <div className="overflow-x-auto">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>策略週期</th>
                            <th className="is-num">樣本數</th>
                            <th>樣本數充足 (≥100)</th>
                            <th className="is-num">封印樣本外勝率</th>
                            <th className="is-num">95% 信賴下界</th>
                            <th className="is-num">二項式 p 值</th>
                            <th className="is-num">獲利因子</th>
                          </tr>
                        </thead>
                        <tbody>
                          {auditReport.sealed_oos.oos_horizons.horizons.map((h) => (
                            <tr key={h.horizon}>
                              <td className="font-semibold">{h.label}</td>
                              <td className="is-num">{h.total_trades}</td>
                              <td>
                                <span className={cn('pill', h.sample_adequate ? 'is-up' : 'is-warn')}>
                                  {h.sample_adequate ? '充足' : '偏少'}
                                </span>
                              </td>
                              <td className="is-num">
                                <span className={cn('pill', h.win_rate_pct >= 50 ? 'is-up' : 'is-down')}>
                                  {h.win_rate_pct.toFixed(2)}%
                                </span>
                              </td>
                              <td className="is-num mono">{h.wilson_lb_pct.toFixed(2)}%</td>
                              <td className="is-num mono">{h.binomial_p_value}</td>
                              <td className="is-num">{h.profit_factor.toFixed(2)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </Panel>
                )}

                {auditReport.latest_in_sample && (
                  <Panel
                    title="壞天氣壓力測試（2020 疫情股災 & 2022 升息空頭）"
                    sub="檢視各策略在極端空頭環境下的真實存活率"
                  >
                    <div className="overflow-x-auto">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>市場時期 / 策略</th>
                            <th className="is-num">樣本數</th>
                            <th className="is-num">勝率</th>
                            <th className="is-num">獲利因子</th>
                            <th className="is-num">均持天數</th>
                          </tr>
                        </thead>
                        <tbody>
                          {[
                            ...auditReport.latest_in_sample.bad_weather_2020_covid.horizons.map((h) => ({ period: '2020 疫情衝擊', ...h })),
                            ...auditReport.latest_in_sample.bad_weather_2022_bear.horizons.map((h) => ({ period: '2022 暴力空頭', ...h })),
                          ].map((r, i) => (
                            <tr key={`${r.period}-${r.horizon}-${i}`}>
                              <td><span className="font-semibold">{r.period}</span> · {r.label}</td>
                              <td className="is-num">{r.total_trades}</td>
                              <td className="is-num">
                                <span className={cn('pill', r.win_rate_pct >= 50 ? 'is-up' : 'is-down')}>
                                  {r.win_rate_pct.toFixed(2)}%
                                </span>
                              </td>
                              <td className="is-num">{r.profit_factor.toFixed(2)}</td>
                              <td className="is-num">{r.avg_hold_days} 日</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </Panel>
                )}

                <Panel title="每一條策略規則的市場微結構邏輯" sub="講不出市場機制的規則（如避開週一）一律排除">
                  <ul className="flex flex-col gap-2 text-sm text-muted-foreground">
                    {Object.entries(auditReport.rule_justifications).map(([k, desc]) => (
                      <li key={k} className="rounded-[10px] border border-line bg-canvas p-3">
                        <span className="mono font-bold text-brand-ink">{k}</span>：{desc}
                      </li>
                    ))}
                  </ul>
                </Panel>

                <Panel title={`試驗版本誠實紀錄表（總計 ${auditReport.trial_registry.total_trials} 次）`} sub="保留所有試過的版本，防止只報喜不報憂的選擇偏差">
                  <div className="max-h-[260px] overflow-auto">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>#</th>
                          <th>試驗名稱</th>
                          <th>階段</th>
                          <th>時間</th>
                        </tr>
                      </thead>
                      <tbody>
                        {auditReport.trial_registry.trials.slice().reverse().map((tr) => (
                          <tr key={tr.trial_no}>
                            <td className="mono">{tr.trial_no}</td>
                            <td className="mono font-semibold">{tr.name}</td>
                            <td><span className="pill is-brand">{tr.phase}</span></td>
                            <td className="mono text-xs text-faint">{tr.timestamp}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </Panel>
              </div>
            )}
          </Panel>
        </>
      )}
    </>
  );
}
