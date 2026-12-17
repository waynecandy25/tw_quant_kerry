'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import {
  Activity,
  ArrowUpRight,
  CandlestickChart,
  ChevronDown,
  Download,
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
import StockEntryDiagnosticCard from '@/components/quant/StockEntryDiagnosticCard';
import { useMarketScope } from '@/components/quant/MarketScopeProvider';
import {
  DEFAULT_TW_UNIVERSE,
  DEFAULT_US_UNIVERSE,
  QUANT_API_BASE,
  StockAnalysisError,
  TW_STOCK_CATALOG,
  US_STOCK_CATALOG,
  type MarketScope,
  type StockSearchItem,
  type TwAuditReport,
  type TwHorizonType,
  type TwLiveQuote,
  type TwPortfolioBacktestResult,
  type TwScreenResult,
  type TwScreenSortMode,
  type TwStockAnalysis,
  fetchAuditReport,
  fetchTwQuotes,
  fetchTwStockAnalysis,
  formatExitReasonZh,
  formatHorizonZh,
  isTaiwanSymbol,
  screenHighWinrateUniverse,
  searchQuantStocks,
} from '@/lib/tw-quant';
import { cn } from '@/lib/utils';

type QuickFilter = 'all' | 'buy' | 'short' | 'med_long';

export default function TwQuantDashboardClient() {
  const { market } = useMarketScope();
  const isUs = market === 'us';
  const defaultUni = isUs ? DEFAULT_US_UNIVERSE : DEFAULT_TW_UNIVERSE;

  // Live pulse quotes (auto-loaded with market switch, no extra button clutter)
  const [quotes, setQuotes] = useState<TwLiveQuote[]>([]);
  const [quotesError, setQuotesError] = useState<string | null>(null);

  // Universal stock search (by symbol or Chinese/English name)
  const [stockSearchInput, setStockSearchInput] = useState('');
  const [searchResults, setSearchResults] = useState<StockSearchItem[]>([]);
  const [searchResultsQuery, setSearchResultsQuery] = useState('');
  const [searchOpen, setSearchOpen] = useState(false);
  const searchBoxRef = useRef<HTMLDivElement>(null);

  // Universe screening state (US defaults to pure strategy win_rate ranking)
  const [topN, setTopN] = useState(isUs ? 180 : 200);
  const [screenYears, setScreenYears] = useState(3);
  const [minWinRate, setMinWinRate] = useState(50);
  const [screenHorizon, setScreenHorizon] = useState<TwHorizonType>('auto');
  const [screenSortBy, setScreenSortBy] = useState<TwScreenSortMode>(isUs ? 'win_rate' : 'return_priority');
  const [quickFilter, setQuickFilter] = useState<QuickFilter>('all');
  const [tableQuery, setTableQuery] = useState('');
  const [screenResult, setScreenResult] = useState<TwScreenResult | null>(null);
  const [screenLoading, setScreenLoading] = useState(false);
  const [screenError, setScreenError] = useState<string | null>(null);

  // Inline selected / searched stock full strategy analysis & K-line chart
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);
  const [selectedHorizon, setSelectedHorizon] = useState<TwHorizonType>('auto');
  const [selectedAnalysis, setSelectedAnalysis] = useState<TwStockAnalysis | null>(null);
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [analysisSuggestions, setAnalysisSuggestions] = useState<StockSearchItem[]>([]);
  const chartSectionRef = useRef<HTMLDivElement>(null);

  // Consolidated collapsible drawers: Anti-Illusion Audit & Custom Portfolio Rotation
  const [auditReport, setAuditReport] = useState<TwAuditReport | null>(null);
  const [auditLoading, setAuditLoading] = useState(false);
  const [universeText, setUniverseText] = useState(defaultUni.join(','));
  const [years, setYears] = useState(3);
  const [initialCapital, setInitialCapital] = useState(isUs ? 100_000 : 1_000_000);
  const [maxPositions, setMaxPositions] = useState(6);
  const [momPeriod, setMomPeriod] = useState(20);
  const [hurstThresh, setHurstThresh] = useState(0.53);
  const [atrMult, setAtrMult] = useState(2.2);
  const [maxHoldDays, setMaxHoldDays] = useState(12);
  const [useRegimeFilter, setUseRegimeFilter] = useState(true);
  const [btResult, setBtResult] = useState<TwPortfolioBacktestResult | null>(null);
  const [btLoading, setBtLoading] = useState(false);
  const [btError, setBtError] = useState<string | null>(null);

  const loadAuditIfNeeded = useCallback(async () => {
    if (auditReport || auditLoading) return;
    setAuditLoading(true);
    try {
      setAuditReport(await fetchAuditReport());
    } catch {
      setAuditReport(null);
    } finally {
      setAuditLoading(false);
    }
  }, [auditLoading, auditReport]);

  const loadQuotes = useCallback(async (mkt = market) => {
    setQuotesError(null);
    try {
      const syms = (mkt === 'us' ? DEFAULT_US_UNIVERSE : DEFAULT_TW_UNIVERSE).slice(0, 4);
      const list = await fetchTwQuotes(syms, mkt);
      setQuotes(list);
    } catch (err) {
      setQuotesError(err instanceof Error ? err.message : '即時報價連線失敗');
    }
  }, [market]);

  const inspectStockChart = useCallback(
    async (sym: string, h: TwHorizonType = 'auto', yrs = screenYears, scrollToChart = false, mkt: MarketScope = market) => {
      const clean = sym.trim();
      if (!clean) return;
      const displayInit = /^[A-Za-z0-9.-]+$/.test(clean) ? clean.toUpperCase() : clean;
      setSelectedSymbol(displayInit);
      setSelectedHorizon(h);
      setAnalysisLoading(true);
      setAnalysisError(null);
      setAnalysisSuggestions([]);
      if (scrollToChart) {
        setTimeout(() => {
          chartSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }, 50);
      }
      try {
        const res = await fetchTwStockAnalysis(clean, yrs, h, mkt);
        setSelectedSymbol(res.symbol);
        setSelectedAnalysis(res);
      } catch (err) {
        setSelectedAnalysis(null);
        setAnalysisError(err instanceof Error ? err.message : `無法載入 ${displayInit} 策略分析`);
        setAnalysisSuggestions(err instanceof StockAnalysisError ? err.suggestions : []);
      } finally {
        setAnalysisLoading(false);
      }
    },
    [market, screenYears],
  );

  const runScreen = useCallback(
    async (opts?: {
      topN?: number;
      mkt?: 'tw' | 'us';
      horizon?: TwHorizonType;
      sortBy?: TwScreenSortMode;
      years?: number;
      minWr?: number;
      forceRefresh?: boolean;
    }) => {
      const mkt = opts?.mkt ?? market;
      const targetTopN = opts?.topN ?? topN;
      const targetHorizon = opts?.horizon ?? screenHorizon;
      const targetSort = opts?.sortBy ?? screenSortBy;
      const targetYears = opts?.years ?? screenYears;
      const targetMinWr = opts?.minWr ?? minWinRate;

      setScreenLoading(true);
      setScreenError(null);
      try {
        const res = await screenHighWinrateUniverse({
          top_n: targetTopN,
          years: targetYears,
          min_win_rate_pct: targetMinWr,
          horizon: targetHorizon,
          market: mkt,
          sort_by: targetSort,
          force_refresh: opts?.forceRefresh ?? false,
        });
        setScreenResult(res);
        if (res.qualified_stocks.length > 0) {
          const first = res.qualified_stocks[0];
          void inspectStockChart(first.symbol, first.best_horizon, targetYears, false, mkt);
        }
      } catch (err) {
        setScreenError(err instanceof Error ? err.message : '全市場掃描失敗');
      } finally {
        setScreenLoading(false);
      }
    },
    [inspectStockChart, market, minWinRate, screenHorizon, screenSortBy, screenYears, topN],
  );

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
      setBtError(err instanceof Error ? err.message : '回測請求失敗');
    } finally {
      setBtLoading(false);
    }
  }, [atrMult, hurstThresh, initialCapital, market, maxHoldDays, maxPositions, momPeriod, universeText, useRegimeFilter, years]);

  // Reset & hydrate when user switches TW <-> US (US defaults to pure win_rate sort)
  useEffect(() => {
    const nextTop = market === 'us' ? 180 : 200;
    const nextSort: TwScreenSortMode = market === 'us' ? 'win_rate' : 'return_priority';
    const nextUni = (market === 'us' ? DEFAULT_US_UNIVERSE : DEFAULT_TW_UNIVERSE).join(',');
    setTopN(nextTop);
    setScreenSortBy(nextSort);
    setUniverseText(nextUni);
    setInitialCapital(market === 'us' ? 100_000 : 1_000_000);
    setQuickFilter('all');
    setTableQuery('');
    setStockSearchInput('');
    setSearchResults([]);
    setQuotes([]);
    setScreenResult(null);
    setSelectedSymbol(null);
    setSelectedAnalysis(null);
    setBtResult(null);
    void loadQuotes(market);
    void runScreen({ topN: nextTop, mkt: market, sortBy: nextSort, forceRefresh: false });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [market]);

  // Autocomplete search for ANY stock symbol or Chinese/English name (instant local + debounced remote w/ typo fallback)
  useEffect(() => {
    const q = stockSearchInput.trim();
    if (!q) {
      setSearchResults([]);
      setSearchResultsQuery('');
      return;
    }
    const qLower = q.toLowerCase();
    const firstTok = qLower.split(/\s+/)[0];
    const localPrimary: StockSearchItem[] = (isUs ? US_STOCK_CATALOG : TW_STOCK_CATALOG)
      .filter(
        (s) =>
          s.symbol.toLowerCase().includes(qLower)
          || s.symbol.toLowerCase() === firstTok
          || s.name.toLowerCase().includes(qLower),
      )
      .map((s) => ({ symbol: s.symbol, name: s.name, sector: '', market: s.exchange, scope: market }));
    const localCross: StockSearchItem[] = (isUs ? TW_STOCK_CATALOG : US_STOCK_CATALOG)
      .filter(
        (s) =>
          s.symbol.toLowerCase() === qLower
          || s.symbol.toLowerCase() === firstTok
          || s.name.toLowerCase().includes(qLower),
      )
      .map((s) => ({
        symbol: s.symbol,
        name: s.name,
        sector: '',
        market: s.exchange,
        scope: isUs ? 'tw' : 'us',
      }));
    const localImmediate = [...localPrimary, ...localCross].slice(0, 10);
    setSearchResults(localImmediate);
    setSearchResultsQuery(qLower);

    let active = true;
    const timer = setTimeout(async () => {
      const remote = await searchQuantStocks(q, market, 10);
      if (!active) return;
      const merged: StockSearchItem[] = [];
      const seen = new Set<string>();
      for (const item of [...remote, ...localImmediate]) {
        const key = `${item.scope ?? ''}:${item.symbol}`;
        if (!seen.has(key)) {
          seen.add(key);
          merged.push(item);
        }
      }
      setSearchResults(merged.slice(0, 10));
      setSearchResultsQuery(qLower);
    }, 150);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [isUs, market, stockSearchInput]);

  // Close search dropdown on outside click
  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (searchBoxRef.current && !searchBoxRef.current.contains(e.target as Node)) {
        setSearchOpen(false);
      }
    };
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, []);

  const resolveScopeFromItem = (item?: StockSearchItem, fallbackSym?: string): MarketScope => {
    if (item?.scope === 'tw' || item?.scope === 'us') return item.scope;
    const m = (item?.market ?? '').toUpperCase();
    if (m === 'TW' || m === 'TWSE' || m === 'TPEX') return 'tw';
    if (m === 'US' || m === 'NASDAQ' || m === 'NYSE') return 'us';
    if (fallbackSym && isTaiwanSymbol(fallbackSym)) return 'tw';
    if (fallbackSym && /^[A-Za-z][A-Za-z0-9.-]{0,6}$/.test(fallbackSym)) return 'us';
    return market;
  };

  const handleSubmitStockSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    const raw = stockSearchInput.trim();
    if (!raw) return;
    setSearchOpen(false);

    const qLower = raw.toLowerCase();
    const firstTok = raw.split(/\s+/)[0];
    // 1. If user selected "SYMBOL NAME" or typed an exact ticker directly, use it cleanly
    const freshResults =
      searchResultsQuery === qLower ? searchResults : await searchQuantStocks(raw, market, 8);
    const directMatches = freshResults.filter((it) => !it.fuzzy);

    const exactSymHit = directMatches.find(
      (it) => it.symbol.toLowerCase() === qLower || it.symbol.toLowerCase() === firstTok.toLowerCase(),
    );
    if (exactSymHit) {
      const targetMkt = resolveScopeFromItem(exactSymHit, exactSymHit.symbol);
      void inspectStockChart(exactSymHit.symbol, 'auto', screenYears, true, targetMkt);
      return;
    }

    // 2. If user typed a Chinese/English company name (e.g. "輝達", "台積電", "Tesla"), pick best direct match
    if (directMatches.length > 0 && (raw.includes(' ') || /[^\x00-\x7F]/.test(raw) || raw.length >= 5)) {
      const top = directMatches[0];
      const targetMkt = resolveScopeFromItem(top, top.symbol);
      setStockSearchInput(`${top.symbol} ${top.name}`);
      void inspectStockChart(top.symbol, 'auto', screenYears, true, targetMkt);
      return;
    }

    // 3. Otherwise send raw token to backend (which handles cross-market detection & returns fuzzy suggestions on 404)
    const fallbackSym = firstTok.toUpperCase();
    const fallbackMkt = resolveScopeFromItem(undefined, fallbackSym);
    void inspectStockChart(fallbackSym, 'auto', screenYears, true, fallbackMkt);
  };

  const pm = screenResult?.portfolio_metrics;
  const wf = screenResult?.walkforward_metrics;
  const bm = btResult?.metrics;

  const buyCandidates = useMemo(
    () => (screenResult?.qualified_stocks ?? []).filter((r) => r.next_action?.action === 'BUY'),
    [screenResult],
  );

  const selectedStockName = useMemo(() => {
    if (!selectedSymbol) return '';
    const candidates = [
      selectedAnalysis?.name,
      selectedAnalysis?.live_quote?.name,
      screenResult?.qualified_stocks.find((r) => r.symbol === selectedSymbol)?.name,
      screenResult?.near_miss_candidates?.find((r) => r.symbol === selectedSymbol)?.name,
      (isUs ? US_STOCK_CATALOG : TW_STOCK_CATALOG).find((r) => r.symbol === selectedSymbol)?.name,
    ];
    for (const c of candidates) {
      if (c && c.trim() && c.trim() !== selectedSymbol) return c.trim();
    }
    return '';
  }, [isUs, screenResult, selectedAnalysis, selectedSymbol]);

  const selectedStockLabel = selectedSymbol
    ? (selectedStockName ? `${selectedSymbol} ${selectedStockName}` : selectedSymbol)
    : '';

  const filteredQualified = useMemo(() => {
    const list = screenResult?.qualified_stocks ?? [];
    const q = tableQuery.trim().toLowerCase();
    return list.filter((r) => {
      if (quickFilter === 'buy' && r.next_action?.action !== 'BUY') return false;
      if (quickFilter === 'short' && r.best_horizon !== 'short') return false;
      if (quickFilter === 'med_long' && r.best_horizon === 'short') return false;
      if (!q) return true;
      return (
        r.symbol.toLowerCase().includes(q)
        || r.name.toLowerCase().includes(q)
        || (r.sector_name ?? '').toLowerCase().includes(q)
      );
    });
  }, [quickFilter, screenResult, tableQuery]);

  const exportCsv = () => {
    if (!filteredQualified.length) return;
    const headers = ['順位', '代號', '名稱', '產業', '最佳週期', '總勝率%', '樣本外勝率%', '95%信賴下界%', '獲利因子', '年化%', 'ADX14', 'CMF20', '距52W%', '明日訊號'];
    const rows = filteredQualified.map((r, i) => [
      i + 1,
      r.symbol,
      r.name,
      r.sector_name ?? '',
      r.best_horizon,
      r.win_rate_pct.toFixed(1),
      r.oos_win_rate_pct.toFixed(1),
      r.wilson_lb_pct.toFixed(1),
      r.profit_factor.toFixed(2),
      r.cagr_pct.toFixed(1),
      (r.adx_14 ?? 0).toFixed(1),
      (r.cmf_20 ?? 0).toFixed(3),
      (r.dist_52w_high_pct ?? 0).toFixed(1),
      r.next_action?.action ?? (r.open_position ? 'HOLD' : 'WAIT'),
    ]);
    const csv = [headers.join(','), ...rows.map((row) => row.join(','))].join('\n');
    const blob = new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${market}_strategy_winrate.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <>
      {/* Clean Single-Row Header + Universal Stock Search */}
      <header className="page-head">
        <div>
          <h1 className="page-title">{isUs ? '美股策略勝率分析 & 選股雷達' : '台股策略勝率分析 & 選股雷達'}</h1>
          <p className="page-sub">
            {isUs
              ? '依短／中／長線數學策略分析各股未來走勢勝率（預設依樣本外勝率與 95% 信賴下界排序），亦可直接搜尋任一感興趣美股診斷'
              : '依短／中／長線數學策略分析台股走勢勝率與報酬優先順序，亦可直接搜尋任一台股代號或名稱即時診斷'}
          </p>
        </div>

        {/* Universal Search Any Stock by Symbol or Name */}
        <div ref={searchBoxRef} className="relative w-full max-w-md">
          <form onSubmit={handleSubmitStockSearch} className="flex items-center gap-2">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-faint" />
              <input
                type="text"
                value={stockSearchInput}
                onFocus={() => setSearchOpen(true)}
                onChange={(e) => {
                  setStockSearchInput(e.target.value);
                  setSearchOpen(true);
                }}
                placeholder={isUs ? '搜尋任意美股代號或名稱（如 TSLA / 輝達 / Apple）' : '搜尋任意台股代號或名稱（如 2330 / 台積電）'}
                className="h-10 w-full rounded-[10px] border border-line bg-canvas ps-9 pe-3 text-[13px] text-foreground outline-none focus:border-brand"
              />
            </div>
            <button type="submit" disabled={analysisLoading} className="btn btn-primary h-10 shrink-0">
              {analysisLoading ? '診斷中...' : '立即診斷'}
            </button>
          </form>

          {searchOpen && stockSearchInput.trim().length > 0 && (
            <div className="absolute right-0 left-0 z-30 mt-1.5 max-h-72 overflow-auto rounded-[10px] border border-line bg-card shadow-lg">
              {searchResults.length > 0 ? (
                searchResults.map((item) => {
                  const targetMkt = resolveScopeFromItem(item, item.symbol);
                  const isCross = targetMkt !== market;
                  return (
                    <button
                      key={`${targetMkt}:${item.symbol}`}
                      type="button"
                      onClick={() => {
                        setStockSearchInput(`${item.symbol} ${item.name}`);
                        setSearchOpen(false);
                        void inspectStockChart(item.symbol, 'auto', screenYears, true, targetMkt);
                      }}
                      className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs transition-colors hover:bg-hover"
                    >
                      <span className="flex items-center gap-2 truncate">
                        <span className="mono font-bold text-brand-ink">{item.symbol}</span>
                        <span className="truncate text-foreground">{item.name}</span>
                        {item.fuzzy && (
                          <span className="pill is-warn shrink-0 px-1.5 py-0 text-[10px]">拼字相近？</span>
                        )}
                        {isCross && (
                          <span className="pill shrink-0 px-1.5 py-0 text-[10px]">{targetMkt === 'tw' ? '台股' : '美股'}</span>
                        )}
                      </span>
                      <span className="shrink-0 text-[11px] text-faint">{item.sector || item.market}</span>
                    </button>
                  );
                })
              ) : (
                <button
                  type="button"
                  onClick={() => {
                    const sym = stockSearchInput.trim().toUpperCase();
                    const targetMkt = resolveScopeFromItem(undefined, sym);
                    setSearchOpen(false);
                    void inspectStockChart(sym, 'auto', screenYears, true, targetMkt);
                  }}
                  className="flex w-full items-center justify-between px-3 py-2.5 text-left text-xs hover:bg-hover"
                >
                  <span>直接依代號 <strong className="mono text-brand-ink">{stockSearchInput.trim().toUpperCase()}</strong> 抓取資料並診斷</span>
                  <ArrowUpRight className="size-3.5 text-faint" />
                </button>
              )}
            </div>
          )}
        </div>
      </header>

      {/* Compact Live Market Pulse Strip (4 core benchmarks, zero extra refresh button) */}
      {!quotesError && quotes.length > 0 && (
        <div className="bento">
          {quotes.map((q) => {
            const pct = q.change_pct ?? 0;
            return (
              <button
                key={q.symbol}
                type="button"
                onClick={() => void inspectStockChart(q.symbol, 'auto', screenYears, true, market)}
                className="bento-tile group text-left transition-colors hover:bg-hover"
              >
                <div className="bento-head">
                  <span className="mono font-bold text-foreground">{q.symbol}</span>
                  <span className="truncate">{q.name}</span>
                  <CandlestickChart className="ms-auto size-3.5 opacity-0 transition-opacity group-hover:opacity-100" />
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
              </button>
            );
          })}
        </div>
      )}

      {/* Unified Scan Parameters Bar (Dropdowns auto-apply; single Refresh button for numeric inputs) */}
      <Panel
        title={`${isUs ? '美股' : '台股'}策略勝率掃描條件（近 ${screenYears} 年回測：${new Date().getFullYear() - screenYears} ～ 最新收盤）`}
        sub="切換排序、週期或回測年數會自動即時重排；頁面結果具 10 分鐘快取（約 6 秒完成全市場冷掃描）"
        action={(
          <button
            type="button"
            onClick={() => void runScreen({ forceRefresh: true })}
            disabled={screenLoading}
            className="btn btn-primary"
          >
            <RefreshCw className={cn('size-4', screenLoading && 'animate-spin')} />
            {screenLoading ? '掃描計算中...' : '重新掃描'}
          </button>
        )}
      >
        <div className="grid gap-3 md:grid-cols-5">
          <label className="flex flex-col gap-1">
            <span className="kicker">排序依據</span>
            <select
              value={screenSortBy}
              onChange={(e) => {
                const next = e.target.value as TwScreenSortMode;
                setScreenSortBy(next);
                void runScreen({ sortBy: next });
              }}
              className="h-9 rounded-[9px] border border-line bg-canvas px-3 text-[13px] text-foreground outline-none focus:border-brand"
            >
              <option value="win_rate">策略勝率最高優先（未來走勢分析）</option>
              <option value="return_priority">報酬率與動能綜合優先</option>
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className="kicker">策略週期</span>
            <select
              value={screenHorizon}
              onChange={(e) => {
                const next = e.target.value as TwHorizonType;
                setScreenHorizon(next);
                void runScreen({ horizon: next });
              }}
              className="h-9 rounded-[9px] border border-line bg-canvas px-3 text-[13px] text-foreground outline-none focus:border-brand"
            >
              <option value="auto">自動選各股最高勝率週期</option>
              <option value="short">短線 OU 回歸 (3-10日)</option>
              <option value="medium">中線回踩續攻 (10-30日)</option>
              <option value="long">長線結構棘輪 (30-80日)</option>
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className="kicker">回測起算年數</span>
            <select
              value={screenYears}
              onChange={(e) => {
                const next = Number(e.target.value);
                setScreenYears(next);
                void runScreen({ years: next });
              }}
              className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
            >
              <option value={1}>近 1 年</option>
              <option value={2}>近 2 年</option>
              <option value={3}>近 3 年（預設）</option>
              <option value={5}>近 5 年</option>
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className="kicker">掃描家數 (前 N 大)</span>
            <input
              type="number"
              min={20}
              max={isUs ? 180 : 220}
              step={20}
              value={topN}
              onChange={(e) => setTopN(Number(e.target.value))}
              className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="kicker">最低勝率門檻 (%)</span>
            <input
              type="number"
              min={40}
              max={80}
              value={minWinRate}
              onChange={(e) => setMinWinRate(Number(e.target.value))}
              className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
            />
          </label>
        </div>
      </Panel>

      {screenError && (
        <div className="card border border-down/40 p-4 text-sm text-down">
          掃描失敗：{screenError}
        </div>
      )}

      {screenLoading && !screenResult && (
        <div className="card flex flex-col gap-3 p-6">
          <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
            <RefreshCw className="size-4 animate-spin text-brand-ink" />
            正在高速運算 {topN} 檔{isUs ? '美股' : '台股'} × 短／中／長線策略勝率與 8 大微結構指標（約 5–7 秒）...
          </div>
          <div className="grid gap-3 md:grid-cols-3">
            <div className="h-20 animate-pulse rounded-[10px] bg-hover/70" />
            <div className="h-20 animate-pulse rounded-[10px] bg-hover/70" />
            <div className="h-20 animate-pulse rounded-[10px] bg-hover/70" />
          </div>
          <div className="h-44 animate-pulse rounded-[10px] bg-hover/50" />
        </div>
      )}

      {/* Selected / Searched Stock Inline Deep Analysis & K-Line Entry/Exit Chart (Always works even if not in Top-180) */}
      {selectedSymbol && (
        <div ref={chartSectionRef}>
          <Panel
            title={`${selectedStockLabel} 策略未來走勢勝率診斷 & K 線進出場圖（${selectedAnalysis?.horizon_label ?? formatHorizonZh(selectedHorizon)}）`}
            sub="紅箭頭「買進」= 進場點｜綠/橘箭頭「賣出」= 出場點｜橘色虛線 = 動態保本停損線"
            action={(
              <div className="flex items-center gap-2">
                <select
                  value={selectedHorizon}
                  onChange={(e) => void inspectStockChart(selectedSymbol, e.target.value as TwHorizonType, screenYears, false, selectedAnalysis?.market ?? market)}
                  className="h-8 rounded-[8px] border border-line bg-canvas px-2 text-xs text-foreground outline-none"
                >
                  <option value="auto">自動最佳週期</option>
                  <option value="short">短線 OU 回歸</option>
                  <option value="medium">中線回踩續攻</option>
                  <option value="long">長線結構棘輪</option>
                </select>
                <Link href={`/stocks/${selectedSymbol}`} className="btn btn-ghost h-8 text-xs">
                  獨立詳情頁 <ArrowUpRight className="size-3.5" />
                </Link>
              </div>
            )}
          >
            {analysisLoading ? (
              <div className="flex h-[380px] items-center justify-center text-sm text-faint">
                正在分析 {selectedSymbol} 短／中／長線策略勝率與 K 線進出場點...
              </div>
            ) : analysisError ? (
              <div className="flex flex-col items-center gap-3 py-8 text-center">
                <p className="text-sm text-down">
                  診斷 {selectedSymbol} 失敗：{analysisError}
                </p>
                {analysisSuggestions.length > 0 && (
                  <div className="flex flex-wrap items-center justify-center gap-2">
                    <span className="text-xs text-faint">一鍵改診斷相近標的：</span>
                    {analysisSuggestions.map((item) => {
                      const targetMkt = resolveScopeFromItem(item, item.symbol);
                      return (
                        <button
                          key={`${targetMkt}:${item.symbol}`}
                          type="button"
                          onClick={() => {
                            setStockSearchInput(`${item.symbol} ${item.name}`);
                            void inspectStockChart(item.symbol, 'auto', screenYears, true, targetMkt);
                          }}
                          className="btn btn-ghost h-8 border border-brand/40 px-2.5 text-xs hover:border-brand"
                        >
                          <span className="mono font-bold text-brand-ink">{item.symbol}</span>
                          <span>{item.name}</span>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            ) : selectedAnalysis ? (
              <div className="flex flex-col gap-4">
                {/* Inline Short / Medium / Long Win-Rate Summary + Tomorrow Forecast */}
                <div className="grid gap-2.5 md:grid-cols-4">
                  {selectedAnalysis.horizon_comparison.map((row) => (
                    <button
                      key={row.horizon}
                      type="button"
                      onClick={() => void inspectStockChart(selectedSymbol, row.horizon, screenYears, false, selectedAnalysis.market ?? market)}
                      className={cn(
                        'card p-3 text-left transition-colors hover:bg-hover',
                        selectedAnalysis.horizon === row.horizon && 'ring-1 ring-brand/70',
                      )}
                    >
                      <div className="flex items-center justify-between gap-1 text-xs">
                        <span className="font-semibold text-foreground">{row.label.split(' ')[0]}</span>
                        <span className={cn('pill', (row.win_rate_pct ?? 0) >= 50 ? 'is-up' : 'is-down')}>
                          勝率 {(row.win_rate_pct ?? 0).toFixed(1)}%
                        </span>
                      </div>
                      <p className="mt-1.5 text-[11.5px] text-faint">
                        樣本外 {(row.oos_win_rate_pct ?? 0).toFixed(0)}% · 下界 {row.wilson_lb_pct.toFixed(1)}% · PF {(row.profit_factor ?? 0).toFixed(2)} · {row.total_trades} 筆
                      </p>
                    </button>
                  ))}
                  <div className="card flex flex-col justify-between p-3">
                    <span className="kicker">明日策略走勢訊號</span>
                    <div className="mt-1 flex items-center gap-2">
                      {selectedAnalysis.recommendations[0] ? (
                        <span className={cn('pill', selectedAnalysis.recommendations[0].action === 'BUY' ? 'is-up' : 'is-down')}>
                          {selectedAnalysis.recommendations[0].action === 'BUY' ? '明日買進訊號' : '明日賣出訊號'}
                        </span>
                      ) : selectedAnalysis.open_positions[0] ? (
                        <span className="pill is-brand">
                          策略持倉中（損益 {selectedAnalysis.open_positions[0].unrealized_pct >= 0 ? '+' : ''}{selectedAnalysis.open_positions[0].unrealized_pct}%）
                        </span>
                      ) : (
                        <span className="pill">目前觀望等待買點</span>
                      )}
                    </div>
                    {selectedAnalysis.quant_summary && (
                      <p className="mt-1 text-[11px] text-faint">
                        ADX {selectedAnalysis.quant_summary.adx_14} · CMF {selectedAnalysis.quant_summary.cmf_20 >= 0 ? '+' : ''}{selectedAnalysis.quant_summary.cmf_20} · 52W {selectedAnalysis.quant_summary.dist_52w_high_pct}%
                      </p>
                    )}
                  </div>
                </div>

                {selectedAnalysis.entry_diagnostic && (
                  <StockEntryDiagnosticCard
                    symbol={selectedSymbol}
                    name={selectedStockName}
                    diagnostic={selectedAnalysis.entry_diagnostic}
                    market={selectedAnalysis.market ?? market}
                  />
                )}

                <TwCandlestickChart
                  candles={selectedAnalysis.candles}
                  markers={selectedAnalysis.markers}
                  stopLine={selectedAnalysis.stop_line}
                  height={420}
                />

                {selectedAnalysis.trades.length > 0 && (
                  <details className="rounded-[9px] border border-line/70 px-3 py-2">
                    <summary className="flex cursor-pointer items-center justify-between text-xs font-semibold text-foreground">
                      <span>展開 {selectedSymbol} 歷史進出場明細（共 {selectedAnalysis.trades.length} 筆）</span>
                      <ChevronDown className="size-4 text-faint" />
                    </summary>
                    <div className="mt-2 max-h-[220px] overflow-auto">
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
                  </details>
                )}
              </div>
            ) : null}
          </Panel>
        </div>
      )}

      {screenResult && (
        <>
          {/* Market Breadth & Tomorrow Signal Traffic-Light Banner */}
          {(() => {
            const brd = screenResult.market_breadth_pct ?? null;
            const blocked = Boolean(screenResult.breadth_gate_blocked) || (brd !== null && brd < 40);
            const nearMiss = screenResult.near_miss_candidates ?? [];
            return (
              <section
                className={cn(
                  'card flex flex-col gap-3 border-l-4 p-4',
                  blocked
                    ? 'border-l-down bg-down/5'
                    : (brd ?? 50) >= 55
                      ? 'border-l-up bg-up/5'
                      : 'border-l-warn bg-warn/5',
                )}
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-col gap-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className={cn('pill font-bold', blocked ? 'is-down' : (brd ?? 50) >= 55 ? 'is-up' : 'is-warn')}>
                        {blocked ? '🔴 紅燈・空頭防禦封鎖' : (brd ?? 50) >= 55 ? '🟢 綠燈・積極操作' : '🟡 黃燈・防禦精選'}
                      </span>
                      <span className="text-sm font-bold text-foreground">
                        明日策略狀態（{screenResult.analysis_close_date ?? '最新收盤'} · 大盤廣度 {brd !== null ? `${brd.toFixed(1)}%` : '—'}）
                      </span>
                    </div>
                    <p className="text-xs text-muted-foreground">
                      {blocked
                        ? `全市場僅 ${brd?.toFixed(1)}% 個股站上 60MA 季線（低於 40% 安全門檻），系統已強制封鎖全市場「明日買進」並全部顯示「觀望」避險。下方「歷史勝率」為過去 ${screenYears} 年回測績效，並非明日買點。`
                        : buyCandidates.length > 0
                          ? `大盤廣度通過 40% 安全門檻，今日盤後共觸發 ${buyCandidates.length} 檔明日買進訊號，點擊下方標的即可查看 K 線與停損線。`
                          : `大盤廣度 ${brd?.toFixed(1)}% 屬安全區間，但今日盤後尚無個股同時滿足「多頭趨勢＋短線拉回止穩」，暫維持觀望。`}
                    </p>
                  </div>
                  <Link href="/paper-trade" className="btn btn-primary h-8 shrink-0 text-xs">
                    前往 10 日模擬看明日預排單 <ArrowUpRight className="size-3.5" />
                  </Link>
                </div>

                {nearMiss.length > 0 && (
                  <details open={buyCandidates.length === 0} className="rounded-[10px] border border-line bg-canvas/80 p-3">
                    <summary className="flex cursor-pointer items-center justify-between text-xs font-semibold text-foreground">
                      <span>
                        🔭 準候選觀察名單：最接近明日買點的 Top {nearMiss.length} 檔（點擊展開／查看差哪個條件）
                      </span>
                      <span className="text-brand-ink">點標的直接看 K 線</span>
                    </summary>
                    <div className="mt-2.5 grid gap-2 md:grid-cols-2">
                      {nearMiss.map((nm) => (
                        <button
                          key={nm.symbol}
                          type="button"
                          onClick={() => void inspectStockChart(nm.symbol, nm.best_horizon, screenYears, true)}
                          className="flex flex-col gap-1.5 rounded-[9px] border border-line bg-surface p-2.5 text-left transition-colors hover:border-brand hover:bg-hover"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-1.5">
                            <div className="flex items-center gap-1.5">
                              <span className="mono font-bold text-brand-ink">{nm.symbol}</span>
                              <span className="text-xs font-medium text-foreground">{nm.name}</span>
                              {nm.sector_name && (
                                <span className="rounded bg-hover px-1.5 py-0.5 text-[10px] text-faint">{nm.sector_name}</span>
                              )}
                            </div>
                            <span className={cn('pill text-[11px]', nm.passed_checks >= 5 ? 'is-up' : 'is-warn')}>
                              結構 {nm.passed_checks}/{nm.total_checks} 達標
                            </span>
                          </div>
                          <div className="flex flex-wrap items-center gap-2 text-[11px] text-faint mono">
                            <span>收盤 {nm.close.toFixed(2)}</span>
                            <span>歷史勝率 {nm.win_rate_pct.toFixed(0)}% ({nm.total_trades}筆)</span>
                            <span>95%下界 {nm.wilson_lb_pct.toFixed(1)}%</span>
                            <span>ADX {nm.adx_14} · RSI3 {nm.rsi_3}</span>
                          </div>
                          <div className="flex flex-wrap gap-1">
                            {nm.missing_reasons.map((reason) => (
                              <span key={reason} className="rounded bg-down/10 px-1.5 py-0.5 text-[10.5px] text-down">
                                {reason}
                              </span>
                            ))}
                          </div>
                        </button>
                      ))}
                    </div>
                  </details>
                )}
              </section>
            );
          })()}

          {/* Horizon Arena + Actionable BUY Signals */}
          <section className="hatch">
            <div className="section-head">
              <div>
                <h2 className="section-title">
                  短・中・長線策略勝率對比（掃描 {screenResult.scanned_count} 檔 · 合格 {screenResult.qualified_count} 檔）
                </h2>
                <p className="section-sub">
                  最佳週期：{formatHorizonZh(screenResult.best_overall_horizon)}
                  {buyCandidates.length > 0 && ` · 今日觸發明日買進訊號 ${buyCandidates.length} 檔`}
                </p>
              </div>
            </div>
            <div className="grid gap-3 md:grid-cols-3">
              {screenResult.horizon_summary.map((h) => (
                <div
                  key={h.horizon}
                  className={cn(
                    'card flex flex-col gap-1.5 p-3.5',
                    h.horizon === screenResult.best_overall_horizon && 'ring-1 ring-brand/60',
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-foreground">{h.label}</span>
                    <span className={cn('pill', h.aggregate_win_rate_pct >= 50 ? 'is-up' : 'is-down')}>
                      總勝率 {h.aggregate_win_rate_pct.toFixed(1)}%
                    </span>
                  </div>
                  <div className="grid grid-cols-4 gap-2 pt-1 text-[12px]">
                    <div><span className="text-faint">95%下界</span><p className="num font-semibold">{h.wilson_lb_pct.toFixed(1)}%</p></div>
                    <div><span className="text-faint">樣本外</span><p className="num font-semibold">{h.mean_oos_win_rate_pct.toFixed(1)}%</p></div>
                    <div><span className="text-faint">獲利因子</span><p className="num font-semibold">{h.aggregate_profit_factor.toFixed(2)}</p></div>
                    <div><span className="text-faint">筆數/均持</span><p className="num font-semibold">{h.total_trades}/{h.avg_hold_days}d</p></div>
                  </div>
                </div>
              ))}
            </div>

            {buyCandidates.length > 0 && (
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <span className="text-xs font-semibold text-up">🔥 今日明日買進訊號：</span>
                {buyCandidates.slice(0, 12).map((b) => (
                  <button
                    key={b.symbol}
                    type="button"
                    onClick={() => void inspectStockChart(b.symbol, b.best_horizon, screenYears, true)}
                    className="card flex items-center gap-1.5 px-2.5 py-1 text-xs transition-colors hover:border-brand hover:bg-hover"
                  >
                    <span className="mono font-bold text-up">{b.symbol}</span>
                    <span className="text-faint">{b.name}</span>
                    <span className="num text-muted-foreground">勝率 {b.win_rate_pct.toFixed(0)}%</span>
                  </button>
                ))}
              </div>
            )}
          </section>

          {/* Main Strategy Win-Rate / Return-Priority Leaderboard */}
          <Panel
            title={`${screenResult.sort_by === 'win_rate' ? '策略未來走勢勝率排行' : '報酬率最佳優先排行'}（${filteredQualified.length} / ${screenResult.qualified_stocks.length} 檔）`}
            sub={
              screenResult.sort_by === 'win_rate'
                ? '依「樣本外勝率達標 → 95% 勝率信賴下界 → 總勝率 → 獲利因子」嚴格排序，點擊任一列查看 K 線進出場點'
                : '依「歷史年化報酬 + 獲利因子 + 7 項動能與資金流指標」綜合排序'
            }
            action={(
              <div className="flex flex-wrap items-center gap-2">
                <div className="relative">
                  <Search className="pointer-events-none absolute top-2 left-2.5 size-3.5 text-faint" />
                  <input
                    type="text"
                    value={tableQuery}
                    onChange={(e) => setTableQuery(e.target.value)}
                    placeholder="過濾榜單代號 / 名稱"
                    className="h-8 w-40 rounded-[8px] border border-line bg-canvas ps-7 pe-2.5 text-xs text-foreground outline-none focus:border-brand"
                  />
                </div>
                <button type="button" onClick={exportCsv} className="btn btn-ghost h-8 px-2.5 text-xs">
                  <Download className="size-3.5" /> CSV
                </button>
              </div>
            )}
          >
            <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2 border-b border-line/60 pb-2">
              <div className="flex flex-wrap items-center gap-1.5">
                {([
                  { key: 'all', label: `全部 (${screenResult.qualified_stocks.length})` },
                  { key: 'buy', label: `🔥 明日買進 (${buyCandidates.length})` },
                  { key: 'short', label: '⚡ 短線' },
                  { key: 'med_long', label: '🎯 中長線' },
                ] as const).map((tab) => (
                  <button
                    key={tab.key}
                    type="button"
                    onClick={() => setQuickFilter(tab.key)}
                    className={cn(
                      'rounded-full border px-2.5 py-1 text-xs transition-colors',
                      quickFilter === tab.key
                        ? 'border-brand bg-brand text-on-brand font-semibold'
                        : 'border-line bg-canvas text-muted-foreground hover:bg-hover',
                    )}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>
              <p className="text-[11px] text-faint">
                ADX≥18 有趨勢 · CMF&gt;0 主力流入 · 52W近0%少套牢
              </p>
            </div>

            <div className="max-h-[500px] overflow-auto">
              <table className="data-table">
                <thead>
                  <tr>
                    <th className="is-num">順位</th>
                    <th>代號 / 名稱 / 產業</th>
                    <th>最佳策略週期</th>
                    <th className="is-num">當日現價</th>
                    <th className="is-num" title="過去 N 年歷史回測總勝率（非明日漲跌機率）">歷史勝率</th>
                    <th className="is-num">樣本外勝率</th>
                    <th className="is-num" title="95% Wilson 勝率信賴下界（自動懲罰低樣本數假 100%，作為勝率排序主依據）">95% 下界★</th>
                    <th className="is-num">獲利因子</th>
                    <th className="is-num">年化報酬</th>
                    <th className="is-num">ADX / CMF</th>
                    <th className="is-num">52W高 / 筆數</th>
                    <th>明日訊號</th>
                    <th>圖表</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredQualified.map((r, idx) => (
                    <tr
                      key={r.symbol}
                      onClick={() => void inspectStockChart(r.symbol, r.best_horizon, screenYears, true)}
                      className={cn('cursor-pointer', selectedSymbol === r.symbol && 'bg-brand-soft/20')}
                    >
                      <td className="is-num mono text-xs text-faint">#{idx + 1}</td>
                      <td>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Link
                            href={`/stocks/${r.symbol}`}
                            onClick={(e) => e.stopPropagation()}
                            className="mono font-bold text-brand-ink hover:underline"
                          >
                            {r.symbol}
                          </Link>
                          <span className="text-xs text-foreground">{r.name}</span>
                          {r.sector_name && (
                            <span className="rounded bg-hover px-1.5 py-0.5 text-[10px] text-faint">{r.sector_name}</span>
                          )}
                        </div>
                      </td>
                      <td className="text-xs text-faint">{r.horizon_label}</td>
                      <td className="is-num mono">{r.live_price !== null ? r.live_price.toFixed(2) : '—'}</td>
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
                      <td className="is-num mono font-semibold">{r.wilson_lb_pct.toFixed(1)}%</td>
                      <td className="is-num mono">{r.profit_factor.toFixed(2)}</td>
                      <td className={cn('is-num mono', r.cagr_pct > 0 ? 'text-up' : 'text-down')}>
                        {r.cagr_pct.toFixed(1)}%
                      </td>
                      <td className="is-num mono text-xs">
                        <span>{(r.adx_14 ?? 0).toFixed(1)}</span>
                        <span className={cn('ms-1', (r.cmf_20 ?? 0) >= 0 ? 'text-up' : 'text-down')}>
                          / {(r.cmf_20 ?? 0) >= 0 ? '+' : ''}{(r.cmf_20 ?? 0).toFixed(2)}
                        </span>
                      </td>
                      <td className="is-num mono text-xs text-faint">
                        {(r.dist_52w_high_pct ?? 0).toFixed(0)}% · {r.total_trades}筆
                      </td>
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
                          onClick={(e) => {
                            e.stopPropagation();
                            void inspectStockChart(r.symbol, r.best_horizon, screenYears, true);
                          }}
                          className={cn('btn h-7 px-2 text-xs', selectedSymbol === r.symbol ? 'btn-primary' : 'btn-ghost')}
                        >
                          <CandlestickChart className="size-3.5" />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {filteredQualified.length === 0 && (
                    <tr>
                      <td colSpan={13} className="py-8 text-center text-sm text-faint">
                        榜單無符合條件標的；若要查任意個股，請直接使用頁面最上方的「搜尋任意個股」即時診斷。
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </Panel>

          {/* Consolidated Collapsible Drawers (No extra top-bar tab buttons!) */}
          <div className="flex flex-col gap-3">
            {/* Drawer 1: Portfolio & Walk-Forward Equity Curves */}
            {(pm || wf) && (
              <details className="card p-4">
                <summary className="flex cursor-pointer items-center justify-between gap-2 text-sm font-bold text-foreground">
                  <span className="flex items-center gap-2">
                    <TrendingUp className="size-4 text-brand-ink" />
                    展開組合回測淨值曲線 &amp; 純樣本外 (Walk-Forward) 驗證
                    {pm && <span className="pill is-up ms-1">Top-15 組合勝率 {pm.win_rate_pct?.toFixed(1)}% · 年化 {pm.cagr_pct?.toFixed(1)}%</span>}
                  </span>
                  <ChevronDown className="size-4 text-faint" />
                </summary>
                <div className="mt-4 flex flex-col gap-4">
                  {pm && (
                    <div className="bento">
                      <div className="bento-tile">
                        <div className="bento-head"><span className="bento-ico"><TrendingUp /></span>組合勝率</div>
                        <div className="bento-value text-up">{pm.win_rate_pct?.toFixed(1)}<small>%</small></div>
                        <div className="bento-foot">PF {pm.profit_factor} · {pm.total_trades} 筆</div>
                      </div>
                      <div className="bento-tile">
                        <div className="bento-head"><span className="bento-ico"><Zap /></span>年化報酬率</div>
                        <div className="bento-value">{pm.cagr_pct?.toFixed(2)}<small>%</small></div>
                        <div className="bento-foot">夏普 {pm.sharpe} · MDD {pm.max_drawdown_pct?.toFixed(1)}%</div>
                      </div>
                      {wf && (
                        <>
                          <div className="bento-tile">
                            <div className="bento-head"><span className="bento-ico"><ShieldAlert /></span>純樣本外勝率</div>
                            <div className="bento-value">{wf.win_rate_pct?.toFixed(1)}<small>%</small></div>
                            <div className="bento-foot">PF {wf.profit_factor} · {wf.total_trades} 筆</div>
                          </div>
                          <div className="bento-tile">
                            <div className="bento-head"><span className="bento-ico"><Activity /></span>純樣本外年化</div>
                            <div className="bento-value">{wf.cagr_pct?.toFixed(2)}<small>%</small></div>
                            <div className="bento-foot">MDD {wf.max_drawdown_pct?.toFixed(1)}%</div>
                          </div>
                        </>
                      )}
                    </div>
                  )}
                  <div className="grid gap-3 lg:grid-cols-2">
                    {screenResult.portfolio_equity_curve.length > 0 && (
                      <div>
                        <p className="kicker mb-2">Top-15 動態 5 槽位淨值走勢</p>
                        <TwEquityChart data={screenResult.portfolio_equity_curve} height={220} />
                      </div>
                    )}
                    {screenResult.walkforward_equity_curve && screenResult.walkforward_equity_curve.length > 0 && (
                      <div>
                        <p className="kicker mb-2">純滾動樣本外淨值曲線（無未來選股偏差）</p>
                        <TwEquityChart data={screenResult.walkforward_equity_curve} height={220} />
                      </div>
                    )}
                  </div>
                </div>
              </details>
            )}

            {/* Drawer 2: Consolidated Anti-Illusion Audit */}
            <details
              className="card p-4"
              onToggle={(e) => {
                if ((e.currentTarget as HTMLDetailsElement).open) void loadAuditIfNeeded();
              }}
            >
              <summary className="flex cursor-pointer items-center justify-between gap-2 text-sm font-bold text-foreground">
                <span className="flex items-center gap-2">
                  <ShieldAlert className="size-4 text-brand-ink" />
                  反回測幻覺稽核報告（防窺視樣本外鎖定・保守成本・空頭壓力測試）
                </span>
                <ChevronDown className="size-4 text-faint" />
              </summary>
              <div className="mt-4">
                {auditLoading ? (
                  <p className="py-4 text-center text-xs text-faint">載入反回測幻覺稽核報告中...</p>
                ) : auditReport ? (
                  <div className="flex flex-col gap-4">
                    <div className="bento">
                      <div className="bento-tile">
                        <div className="bento-head"><span className="bento-ico"><ShieldAlert /></span>實驗嘗試次數</div>
                        <div className="bento-value">{auditReport.trial_registry.total_trials}</div>
                        <div className="bento-foot">完整公開未隱藏</div>
                      </div>
                      <div className="bento-tile">
                        <div className="bento-head"><span className="bento-ico"><TrendingUp /></span>2024–2026 樣本外勝率</div>
                        {(() => {
                          const oosShort = auditReport.sealed_oos?.oos_horizons?.horizons.find((h) => h.horizon === 'short');
                          return (
                            <>
                              <div className="bento-value text-up">
                                {oosShort ? oosShort.win_rate_pct.toFixed(1) : '—'}<small>%</small>
                              </div>
                              <div className="bento-foot">
                                p = {oosShort?.binomial_p_value ?? '—'} · n = {oosShort?.total_trades ?? 0}
                              </div>
                            </>
                          );
                        })()}
                      </div>
                      <div className="bento-tile">
                        <div className="bento-head"><span className="bento-ico"><Zap /></span>2022 空頭年勝率</div>
                        {(() => {
                          const bearShort = auditReport.latest_in_sample?.bad_weather_2022_bear?.horizons.find((h) => h.horizon === 'short');
                          return (
                            <>
                              <div className="bento-value">
                                {bearShort ? bearShort.win_rate_pct.toFixed(1) : '—'}<small>%</small>
                              </div>
                              <div className="bento-foot">PF {bearShort?.profit_factor ?? '—'}</div>
                            </>
                          );
                        })()}
                      </div>
                      <div className="bento-tile">
                        <div className="bento-head"><span className="bento-ico"><Activity /></span>保守交易成本假設</div>
                        <div className="bento-value text-sm">
                          {auditReport.conservative_costs.slippage_bps}bps / {auditReport.conservative_costs.fee_discount * 10}折
                        </div>
                        <div className="bento-foot">含證交稅 {(auditReport.conservative_costs.tax_rate * 100).toFixed(1)}%</div>
                      </div>
                    </div>
                    <div className="grid gap-2 md:grid-cols-2">
                      {Object.entries(auditReport.rule_justifications).map(([k, v]) => (
                        <div key={k} className="rounded-[8px] border border-line/60 p-2.5 text-xs">
                          <p className="font-semibold text-brand-ink">{k}</p>
                          <p className="mt-0.5 text-faint">{v}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                ) : (
                  <p className="py-4 text-center text-xs text-faint">尚無稽核資料。</p>
                )}
              </div>
            </details>

            {/* Drawer 3: Consolidated Custom Multi-Stock Portfolio Rotation Backtest */}
            <details className="card p-4">
              <summary className="flex cursor-pointer items-center justify-between gap-2 text-sm font-bold text-foreground">
                <span className="flex items-center gap-2">
                  <Play className="size-4 text-brand-ink" />
                  進階：自訂標的池多股動能輪動回測
                </span>
                <ChevronDown className="size-4 text-faint" />
              </summary>
              <div className="mt-4 flex flex-col gap-4">
                <div className="grid gap-3 md:grid-cols-4 xl:grid-cols-8">
                  <label className="flex flex-col gap-1 md:col-span-4">
                    <span className="kicker">自訂標的代號（逗號分隔）</span>
                    <input
                      value={universeText}
                      onChange={(e) => setUniverseText(e.target.value)}
                      className="h-9 rounded-[9px] border border-line bg-canvas px-3 mono text-[13px] text-foreground outline-none focus:border-brand"
                    />
                  </label>
                  <label className="flex flex-col gap-1">
                    <span className="kicker">年數</span>
                    <input type="number" min={1} max={8} value={years} onChange={(e) => setYears(Number(e.target.value))} className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px]" />
                  </label>
                  <label className="flex flex-col gap-1">
                    <span className="kicker">本金</span>
                    <input type="number" step={100000} value={initialCapital} onChange={(e) => setInitialCapital(Number(e.target.value))} className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px]" />
                  </label>
                  <label className="flex flex-col gap-1">
                    <span className="kicker">持倉上限</span>
                    <input type="number" min={1} max={12} value={maxPositions} onChange={(e) => setMaxPositions(Number(e.target.value))} className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px]" />
                  </label>
                  <div className="flex items-end">
                    <button type="button" onClick={runBacktest} disabled={btLoading} className="btn btn-primary h-9 w-full">
                      {btLoading ? '計算中...' : '執行回測'}
                    </button>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-4 text-xs text-faint">
                  <label className="flex items-center gap-1.5">動能期 <input type="number" value={momPeriod} onChange={(e) => setMomPeriod(Number(e.target.value))} className="w-14 rounded border border-line bg-canvas px-1.5 py-0.5 num text-foreground" /></label>
                  <label className="flex items-center gap-1.5">Hurst <input type="number" step={0.01} value={hurstThresh} onChange={(e) => setHurstThresh(Number(e.target.value))} className="w-16 rounded border border-line bg-canvas px-1.5 py-0.5 num text-foreground" /></label>
                  <label className="flex items-center gap-1.5">ATR停損 <input type="number" step={0.1} value={atrMult} onChange={(e) => setAtrMult(Number(e.target.value))} className="w-14 rounded border border-line bg-canvas px-1.5 py-0.5 num text-foreground" /></label>
                  <label className="flex items-center gap-1.5">最長持有 <input type="number" value={maxHoldDays} onChange={(e) => setMaxHoldDays(Number(e.target.value))} className="w-14 rounded border border-line bg-canvas px-1.5 py-0.5 num text-foreground" /></label>
                  <label className="flex items-center gap-1.5">
                    <input type="checkbox" checked={useRegimeFilter} onChange={(e) => setUseRegimeFilter(e.target.checked)} className="accent-brand" /> 大盤環境保護濾網
                  </label>
                </div>
                {btError && <p className="text-xs text-down">{btError}</p>}
                {bm && btResult && (
                  <div className="flex flex-col gap-3">
                    <div className="bento">
                      <div className="bento-tile"><div className="bento-head">年化報酬</div><div className="bento-value">{bm.cagr_pct?.toFixed(2)}<small>%</small></div></div>
                      <div className="bento-tile"><div className="bento-head">夏普值</div><div className="bento-value">{bm.sharpe?.toFixed(2)}</div></div>
                      <div className="bento-tile"><div className="bento-head">勝率</div><div className="bento-value">{bm.win_rate_pct?.toFixed(1)}<small>%</small></div></div>
                      <div className="bento-tile"><div className="bento-head">最大回撤</div><div className="bento-value text-down">{bm.max_drawdown_pct?.toFixed(2)}<small>%</small></div></div>
                    </div>
                    <TwEquityChart data={btResult.equity_curve} height={240} />
                  </div>
                )}
              </div>
            </details>
          </div>
        </>
      )}
    </>
  );
}
