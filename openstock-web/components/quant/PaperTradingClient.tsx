'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import {
  Activity,
  Bot,
  CandlestickChart,
  CheckCircle2,
  Clock,
  Flame,
  Play,
  RefreshCw,
  ShieldAlert,
  ShoppingCart,
  Sliders,
  Sparkles,
  TrendingUp,
  XCircle,
  Zap,
} from 'lucide-react';
import Panel from '@/components/Panel';
import StockEntryDiagnosticCard from '@/components/quant/StockEntryDiagnosticCard';
import TwCandlestickChart from '@/components/quant/TwCandlestickChart';
import TwEquityChart from '@/components/quant/TwEquityChart';
import { useMarketScope } from '@/components/quant/MarketScopeProvider';
import {
  type PaperAllocationProfile,
  type PaperRecommendedCandidate,
  type PaperSizingMode,
  type PaperStockDailyPnl,
  type PaperTradingState,
  type TwLiveQuote,
  type TwPriceLine,
  type TwStockAnalysis,
  adjustPaperStop,
  buyPaperPosition,
  closePaperPosition,
  fetchPaperAllocationAdvice,
  fetchPaperState,
  fetchTwQuotes,
  fetchTwStockAnalysis,
  formatExitReasonZh,
  startPaperChallenge,
  stepPaperChallenge,
  togglePaperAiAutoReview,
  togglePaperAutoSchedule,
  triggerPaperAiReview,
} from '@/lib/tw-quant';
import { cn } from '@/lib/utils';

export default function PaperTradingClient() {
  const { market } = useMarketScope();
  const isUs = market === 'us';
  const unitLabel = isUs ? 'USD' : '元';
  const fmtPx = useCallback((v: number) => (isUs ? `$${v.toFixed(2)}` : `${v.toFixed(2)} 元`), [isUs]);
  const [state, setState] = useState<PaperTradingState | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [buyingSymbol, setBuyingSymbol] = useState<string | null>(null);
  const [buyFeedback, setBuyFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Setup controls (capital-tier defaults: TW 10萬 InvATR_Mild + Odd-Lot; US $10K Equal + Fractional)
  const [capitalInput, setCapitalInput] = useState(isUs ? 10_000 : 100_000);
  const [targetDaysInput, setTargetDaysInput] = useState(10);
  const [oddLotInput, setOddLotInput] = useState(true);
  const [fractionalInput, setFractionalInput] = useState(true);
  const [sizingModeInput, setSizingModeInput] = useState<PaperSizingMode>(isUs ? 'equal' : 'inv_atr_mild');
  const [startDateInput, setStartDateInput] = useState('');
  const [allocAdvice, setAllocAdvice] = useState<PaperAllocationProfile | null>(null);
  const [selectedPnlDate, setSelectedPnlDate] = useState<string | null>(null);
  const [topNInput, setTopNInput] = useState(isUs ? 180 : 200);
  const [hotSectorInput, setHotSectorInput] = useState(true);
  const [strategyModeInput, setStrategyModeInput] = useState<'tri_engine' | 'dual_engine' | 'wave_compound' | 'defensive_short'>(
    isUs ? 'wave_compound' : 'tri_engine',
  );

  // Inline stop adjustments map
  const [stopDrafts, setStopDrafts] = useState<Record<string, string>>({});

  // Live K-line + horizontal stop/target monitor chart
  const [chartSymbol, setChartSymbol] = useState<string | null>(null);
  const [chartAnalysis, setChartAnalysis] = useState<TwStockAnalysis | null>(null);
  const [chartLoading, setChartLoading] = useState(false);
  const [livePoll, setLivePoll] = useState(true);
  const [liveQuotesMap, setLiveQuotesMap] = useState<Record<string, TwLiveQuote>>({});
  const chartSectionRef = useRef<HTMLDivElement>(null);

  const loadSymbolChart = useCallback(async (sym: string, scroll = false, mkt = market) => {
    setChartSymbol(sym);
    setChartLoading(true);
    if (scroll) {
      setTimeout(() => chartSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 40);
    }
    try {
      const res = await fetchTwStockAnalysis(sym, 1, 'short', mkt);
      setChartAnalysis(res);
    } catch {
      setChartAnalysis(null);
    } finally {
      setChartLoading(false);
    }
  }, [market]);

  const syncDrafts = (next: PaperTradingState) => {
    const drafts: Record<string, string> = {};
    for (const p of next.positions) {
      drafts[p.symbol] = String(p.trail_stop);
    }
    setStopDrafts(drafts);
  };

  const loadState = useCallback(async (refreshLive = false, mkt = market) => {
    setLoading(true);
    setError(null);
    try {
      const s = await fetchPaperState(refreshLive, mkt);
      setState(s);
      syncDrafts(s);
    } catch (err) {
      setError(err instanceof Error ? err.message : '無法讀取模擬帳戶');
    } finally {
      setLoading(false);
    }
  }, [market]);

  useEffect(() => {
    setCapitalInput(isUs ? 10_000 : 100_000);
    setTopNInput(isUs ? 180 : 200);
    setStrategyModeInput(isUs ? 'wave_compound' : 'tri_engine');
    setSizingModeInput(isUs ? 'equal' : 'inv_atr_mild');
    setOddLotInput(true);
    setFractionalInput(true);
    setStartDateInput('');
    setSelectedPnlDate(null);
    setState(null);
    setChartSymbol(null);
    setChartAnalysis(null);
    setLiveQuotesMap({});
    void loadState(false, market);
  }, [isUs, loadState, market]);

  // Live capital-tier allocation advisor whenever market or initial capital changes
  useEffect(() => {
    if (!Number.isFinite(capitalInput) || capitalInput <= 0) return;
    let active = true;
    const t = setTimeout(() => {
      void fetchPaperAllocationAdvice(market, capitalInput).then((res) => {
        if (active && res) setAllocAdvice(res);
      });
    }, 150);
    return () => {
      active = false;
      clearTimeout(t);
    };
  }, [capitalInput, market]);

  // Auto-select first open position, pre-armed watchlist, or top recommended candidate for live chart
  useEffect(() => {
    if (!state) return;
    const candidateSyms = [
      ...state.positions.map((p) => p.symbol),
      ...(state.tomorrow_plan?.buy_watchlist ?? []).map((w) => w.symbol),
      ...(state.tomorrow_plan?.recommended_candidates ?? []).map((r) => r.symbol),
    ];
    if (candidateSyms.length === 0) {
      setChartSymbol(null);
      setChartAnalysis(null);
      return;
    }
    const target = chartSymbol && candidateSyms.includes(chartSymbol) ? chartSymbol : candidateSyms[0];
    if (target !== chartSymbol || !chartAnalysis) {
      void loadSymbolChart(target, false, market);
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state, market]);

  const pollSymbols = useMemo(() => {
    const syms = new Set<string>();
    if (chartSymbol) syms.add(chartSymbol);
    for (const p of state?.positions ?? []) syms.add(p.symbol);
    for (const w of state?.tomorrow_plan?.buy_watchlist ?? []) syms.add(w.symbol);
    for (const r of (state?.tomorrow_plan?.recommended_candidates ?? []).slice(0, 4)) syms.add(r.symbol);
    return Array.from(syms);
  }, [chartSymbol, state]);

  // Poll live prices immediately and every 15s for chart, holdings, and watchlist
  useEffect(() => {
    if (!livePoll || pollSymbols.length === 0) return;
    const pollNow = () => {
      void fetchTwQuotes(pollSymbols, market)
        .then((list) => {
          if (!list.length) return;
          setLiveQuotesMap((prev) => {
            const next = { ...prev };
            for (const q of list) {
              if (q && q.price != null) next[q.symbol] = q;
            }
            return next;
          });
          if (!chartSymbol) return;
          const q = list.find((item) => item.symbol === chartSymbol);
          if (!q || q.price == null) return;
          const px = q.price;
          setChartAnalysis((prev) => {
            if (!prev || prev.symbol !== chartSymbol) return prev;
            const nextCandles = [...prev.candles];
            if (nextCandles.length > 0) {
              const last = nextCandles[nextCandles.length - 1];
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
    };
    pollNow();
    const timer = setInterval(pollNow, 15_000);
    return () => clearInterval(timer);
  }, [chartSymbol, livePoll, market, pollSymbols]);

  // Silently sync full paper state every 60s so post-close scheduled runs appear without manual reload
  useEffect(() => {
    if (!state?.initialized) return;
    const syncTimer = setInterval(() => {
      void fetchPaperState(false, market)
        .then((next) => {
          setState(next);
          syncDrafts(next);
        })
        .catch(() => {});
    }, 60_000);
    return () => clearInterval(syncTimer);
  }, [market, state?.initialized]);

  const handleStart = async () => {
    setBusy(true);
    setError(null);
    try {
      const s = await startPaperChallenge({
        initial_capital: capitalInput,
        target_days: targetDaysInput,
        odd_lot: oddLotInput,
        fractional: fractionalInput,
        sizing_mode: sizingModeInput,
        top_n: topNInput,
        hot_sector_filter: hotSectorInput,
        strategy_mode: strategyModeInput,
        market,
        start_date: startDateInput.trim() || null,
      });
      setState(s);
      setSelectedPnlDate(null);
      syncDrafts(s);
    } catch (err) {
      setError(err instanceof Error ? err.message : '啟動實戰模擬失敗');
    } finally {
      setBusy(false);
    }
  };

  const handleStep = async () => {
    setBusy(true);
    setError(null);
    try {
      const s = await stepPaperChallenge(market);
      setState(s);
      syncDrafts(s);
    } catch (err) {
      setError(err instanceof Error ? err.message : '執行盤後掃描失敗');
    } finally {
      setBusy(false);
    }
  };

  const handleRefreshLive = async () => {
    setBusy(true);
    setError(null);
    try {
      const s = await fetchPaperState(true, market);
      setState(s);
      syncDrafts(s);
    } catch (err) {
      setError(err instanceof Error ? err.message : '更新即時報價失敗');
    } finally {
      setBusy(false);
    }
  };

  const handleAdjustStop = async (symbol: string) => {
    const val = Number(stopDrafts[symbol]);
    if (!Number.isFinite(val) || val <= 0) return;
    setBusy(true);
    setError(null);
    try {
      const s = await adjustPaperStop(symbol, val, '使用者手動微調停損保護線', market);
      setState(s);
      syncDrafts(s);
    } catch (err) {
      setError(err instanceof Error ? err.message : '調整停損失敗');
    } finally {
      setBusy(false);
    }
  };

  const handleClosePosition = async (symbol: string) => {
    setBusy(true);
    setError(null);
    setBuyFeedback(null);
    try {
      const s = await closePaperPosition(symbol, market);
      setState(s);
      syncDrafts(s);
    } catch (err) {
      setError(err instanceof Error ? err.message : '手動平倉失敗');
    } finally {
      setBusy(false);
    }
  };

  const handleManualBuy = async (rec: PaperRecommendedCandidate) => {
    setBuyingSymbol(rec.symbol);
    setBusy(true);
    setError(null);
    setBuyFeedback(null);
    try {
      const sleeve = !isUs && rec.best_track === 'breakout' ? 'BO_33' : undefined;
      const s = await buyPaperPosition(rec.symbol, market, rec.planned_weight_pct, sleeve);
      setState(s);
      syncDrafts(s);
      const boughtPos = s.positions.find((p) => p.symbol === rec.symbol);
      setBuyFeedback(
        boughtPos
          ? `已自主模擬買進 ${boughtPos.symbol} ${boughtPos.name} ${boughtPos.shares.toLocaleString()} 股 @ ${fmtPx(boughtPos.entry_price)}，自動掛載收盤停損 ${fmtPx(boughtPos.trail_stop)} / 盤中止血 ${fmtPx(boughtPos.today_catastrophe_stop ?? rec.catastrophe_stop_price)}`
          : `已自主模擬買進 ${rec.symbol} ${rec.name}`,
      );
      void loadSymbolChart(rec.symbol, false, market);
    } catch (err) {
      setError(err instanceof Error ? err.message : `自主模擬買進 ${rec.symbol} 失敗`);
    } finally {
      setBuyingSymbol(null);
      setBusy(false);
    }
  };

  const handleToggleAutoSchedule = async () => {
    const nextEnabled = !(state?.auto_schedule?.enabled ?? true);
    setBusy(true);
    setError(null);
    try {
      const s = await togglePaperAutoSchedule(nextEnabled, market);
      setState(s);
    } catch (err) {
      setError(err instanceof Error ? err.message : '切換自動排程失敗');
    } finally {
      setBusy(false);
    }
  };

  const handleToggleAiAuto = async () => {
    const nextEnabled = !(state?.auto_ai_review_enabled ?? true);
    setBusy(true);
    setError(null);
    try {
      const s = await togglePaperAiAutoReview(nextEnabled, market);
      setState(s);
    } catch (err) {
      setError(err instanceof Error ? err.message : '切換 AI 自動檢討失敗');
    } finally {
      setBusy(false);
    }
  };

  const handleTriggerAiNow = async () => {
    setBusy(true);
    setError(null);
    try {
      const s = await triggerPaperAiReview(market);
      setState(s);
    } catch (err) {
      setError(err instanceof Error ? err.message : '呼叫 AI 策略檢討失敗');
    } finally {
      setBusy(false);
    }
  };

  const summary = state?.summary;
  const plan = state?.tomorrow_plan;
  const equityChartData = (state?.daily_snapshots ?? []).map((d) => ({
    time: d.date,
    equity: d.equity,
  }));

  const monitorTabs = useMemo(() => {
    if (!state) return [];
    const items: Array<{ symbol: string; name: string; kind: 'pos' | 'watch' | 'rec' }> = [];
    for (const p of state.positions) items.push({ symbol: p.symbol, name: p.name, kind: 'pos' });
    for (const w of state.tomorrow_plan?.buy_watchlist ?? []) {
      if (!items.some((x) => x.symbol === w.symbol)) items.push({ symbol: w.symbol, name: w.name, kind: 'watch' });
    }
    for (const r of state.tomorrow_plan?.recommended_candidates ?? []) {
      if (!items.some((x) => x.symbol === r.symbol)) items.push({ symbol: r.symbol, name: r.name, kind: 'rec' });
    }
    return items;
  }, [state]);

  const activePos = useMemo(
    () => state?.positions.find((p) => p.symbol === chartSymbol) ?? null,
    [chartSymbol, state],
  );
  const activeWatch = useMemo(
    () => state?.tomorrow_plan?.buy_watchlist.find((w) => w.symbol === chartSymbol) ?? null,
    [chartSymbol, state],
  );
  const activeRec = useMemo(
    () => state?.tomorrow_plan?.recommended_candidates?.find((r) => r.symbol === chartSymbol) ?? null,
    [chartSymbol, state],
  );
  const chartStockName = activePos?.name || activeWatch?.name || activeRec?.name || chartAnalysis?.name || '';
  const liveChartPrice =
    chartAnalysis?.live_quote?.price ?? activePos?.current_price ?? activeWatch?.signal_close ?? activeRec?.close ?? null;

  const activePriceLines = useMemo<TwPriceLine[]>(() => {
    const lines: TwPriceLine[] = [];
    if (liveChartPrice != null && liveChartPrice > 0) {
      lines.push({
        price: liveChartPrice,
        title: `即時現價 ${liveChartPrice.toFixed(2)}`,
        color: '#e5e7eb',
        lineStyle: 'solid',
        lineWidth: 2,
      });
    }
    if (activePos) {
      const stopP = activePos.today_stop_price ?? activePos.trail_stop;
      const catP = activePos.today_catastrophe_stop ?? Number((activePos.entry_price - 3 * activePos.entry_atr).toFixed(2));
      const ratchP = activePos.today_ratchet_trigger ?? Number((activePos.entry_price + (isUs ? 0.9 : 1.2) * activePos.entry_atr).toFixed(2));
      const targP = activePos.today_target_price ?? 0;
      lines.push({ price: activePos.entry_price, title: `進場成本 ${activePos.entry_price.toFixed(2)}`, color: '#38bdf8', lineStyle: 'dotted', lineWidth: 1 });
      if (stopP > 0) {
        lines.push({ price: stopP, title: `收盤停損 ${stopP.toFixed(2)}`, color: '#f97316', lineStyle: 'dashed', lineWidth: 2 });
      }
      if (catP > 0) {
        lines.push({ price: catP, title: `緊急止血 ${catP.toFixed(2)}`, color: '#ef4444', lineStyle: 'dashed', lineWidth: 2 });
      }
      if (ratchP > 0) {
        lines.push({ price: ratchP, title: `保本啟動 ${ratchP.toFixed(2)}`, color: '#facc15', lineStyle: 'dotted', lineWidth: 2 });
      }
      if (targP > 0) {
        lines.push({ price: targP, title: `固定停利 ${targP.toFixed(2)}`, color: '#22c55e', lineStyle: 'dashed', lineWidth: 2 });
      }
    } else if (activeWatch) {
      lines.push(
        { price: activeWatch.max_entry_price, title: `買進上限 ${activeWatch.max_entry_price.toFixed(2)}`, color: '#38bdf8', lineStyle: 'dotted', lineWidth: 2 },
        { price: activeWatch.preset_stop_price, title: `預設停損 ${activeWatch.preset_stop_price.toFixed(2)}`, color: '#ef4444', lineStyle: 'dashed', lineWidth: 2 },
        { price: activeWatch.preset_ratchet_price, title: `保本啟動 ${activeWatch.preset_ratchet_price.toFixed(2)}`, color: '#facc15', lineStyle: 'dotted', lineWidth: 2 },
      );
      if (activeWatch.preset_target_price > 0) {
        lines.push({ price: activeWatch.preset_target_price, title: `預設停利 ${activeWatch.preset_target_price.toFixed(2)}`, color: '#22c55e', lineStyle: 'dashed', lineWidth: 2 });
      }
    } else if (activeRec) {
      lines.push(
        { price: activeRec.preset_stop_price, title: `建議收盤停損 ${activeRec.preset_stop_price.toFixed(2)}`, color: '#f97316', lineStyle: 'dashed', lineWidth: 2 },
        { price: activeRec.catastrophe_stop_price, title: `盤中緊急止血 ${activeRec.catastrophe_stop_price.toFixed(2)}`, color: '#ef4444', lineStyle: 'dashed', lineWidth: 2 },
        { price: activeRec.preset_ratchet_price, title: `保本啟動 ${activeRec.preset_ratchet_price.toFixed(2)}`, color: '#facc15', lineStyle: 'dotted', lineWidth: 2 },
      );
    }
    return lines;
  }, [activePos, activeRec, activeWatch, isUs, liveChartPrice]);

  const fmtSignedMoney = useCallback(
    (v: number) => {
      const abs = Math.abs(v).toLocaleString(undefined, {
        minimumFractionDigits: isUs ? 2 : 0,
        maximumFractionDigits: isUs ? 2 : 0,
      });
      const sign = v > 0 ? '+' : v < 0 ? '-' : '';
      return isUs ? `${sign}$${abs}` : `${sign}${abs} 元`;
    },
    [isUs],
  );

  const pnlSnapshots = useMemo(() => (state?.daily_snapshots ?? []).slice().reverse(), [state?.daily_snapshots]);
  const activePnlSnap = useMemo(() => {
    if (pnlSnapshots.length === 0) return null;
    if (selectedPnlDate) {
      const found = pnlSnapshots.find((s) => s.date === selectedPnlDate);
      if (found) return found;
    }
    return pnlSnapshots[0];
  }, [pnlSnapshots, selectedPnlDate]);

  const activePnlRows: PaperStockDailyPnl[] = useMemo(() => {
    const isLatest = !selectedPnlDate || (pnlSnapshots.length > 0 && activePnlSnap?.date === pnlSnapshots[0]?.date);
    const base = activePnlSnap?.stock_pnl_breakdown
      ?? (isLatest && state?.today_stock_pnl ? state.today_stock_pnl : []);
    if (!isLatest || Object.keys(liveQuotesMap).length === 0) return base;
    const prevEq = activePnlSnap?.prev_equity || state?.initial_capital || 1;
    const curEqEst = state?.summary?.equity || prevEq;
    return base.map((row) => {
      if (row.status === 'CLOSED') return row;
      const q = liveQuotesMap[row.symbol];
      if (!q || q.price == null || q.price <= 0) return row;
      const liveP = q.price;
      const curVal = row.shares * liveP;
      const prevVal = row.status === 'NEW_BUY'
        ? (state?.positions.find((p) => p.symbol === row.symbol)?.entry_cost ?? row.shares * row.entry_price)
        : row.shares * row.prev_price;
      const todayPnl = curVal - prevVal;
      const todayRet = prevVal > 0 ? (todayPnl / prevVal) * 100 : 0;
      const contrib = prevEq > 0 ? (todayPnl / prevEq) * 100 : 0;
      const posRef = state?.positions.find((p) => p.symbol === row.symbol);
      const entryCost = posRef?.entry_cost ?? row.shares * row.entry_price;
      const sellRate = isUs ? 0 : (0.001425 * 0.6 + 0.003);
      const unrealPnl = curVal * (1 - sellRate) - entryCost;
      const unrealPct = entryCost > 0 ? (unrealPnl / entryCost) * 100 : 0;
      return {
        ...row,
        price: Number(liveP.toFixed(2)),
        market_value: Number(curVal.toFixed(isUs ? 2 : 0)),
        today_pnl: Number(todayPnl.toFixed(2)),
        today_return_pct: Number(todayRet.toFixed(2)),
        contribution_pct: Number(contrib.toFixed(2)),
        unrealized_pnl: Number(unrealPnl.toFixed(isUs ? 2 : 0)),
        unrealized_pct: Number(unrealPct.toFixed(2)),
        weight_pct: curEqEst > 0 ? Number(((curVal / curEqEst) * 100).toFixed(1)) : row.weight_pct,
      };
    });
  }, [activePnlSnap, isUs, liveQuotesMap, pnlSnapshots, selectedPnlDate, state?.initial_capital, state?.positions, state?.summary?.equity, state?.today_stock_pnl]);

  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title">10 日{isUs ? '美股' : '台股'}實戰模擬與盤後預掛系統</h1>
          <p className="page-sub">
            {isUs
              ? '依美股收盤分析篩出高期望值領頭羊（含財報前 4 日避險與零證交稅），預先設定隔日進退場價格與棘輪停損'
              : '依當天收盤分析篩出勝率最高標的，預先設定隔日進退場價格、動態棘輪停損與每日優化診斷'}
          </p>
        </div>
        {state?.initialized && (
          <div className="flex flex-wrap items-center gap-2">
            {state.auto_schedule && (
              <button
                type="button"
                onClick={handleToggleAutoSchedule}
                disabled={busy}
                className={cn(
                  'pill cursor-pointer border border-line px-3 py-1.5 text-xs',
                  state.auto_schedule.enabled ? 'is-up' : 'text-faint',
                )}
                title="點擊切換盤後自動推進與盤中每5分自動洗價"
              >
                <Clock className="size-3.5" />
                {state.auto_schedule.enabled
                  ? `自動排程開啟 · 下次 ${state.auto_schedule.next_run_taipei} 台北收盤後執行`
                  : '自動排程已暫停（點擊開啟）'}
              </button>
            )}
            <Link href="/replay-2026" className="btn btn-ghost">
              {isUs ? '2026 美股逐股圖表回放' : '2026 年初 10 萬逐股圖表回放'}
            </Link>
            <button type="button" onClick={handleRefreshLive} disabled={busy} className="btn btn-ghost">
              <RefreshCw className={cn('size-4', busy && 'animate-spin')} />
              刷新即時報價 &amp; 動態調停損
            </button>
            <button type="button" onClick={handleStep} disabled={busy} className="btn btn-primary">
              <Play className="size-4" />
              {busy ? '分析與撮合中...' : '手動立即推進一日'}
            </button>
          </div>
        )}
      </header>

      {error && (
        <div className="card border border-down/40 p-4 text-sm text-down">
          操作錯誤：{error}
        </div>
      )}

      {buyFeedback && (
        <div className="card flex items-center justify-between gap-3 border border-up/40 bg-up/5 p-3.5 text-sm text-up">
          <span className="font-semibold">✅ {buyFeedback}</span>
          <button
            type="button"
            onClick={() => setBuyFeedback(null)}
            className="text-xs text-muted-foreground hover:text-foreground"
          >
            關閉
          </button>
        </div>
      )}

      {/* 60-Second Daily Action Traffic-Light Banner (Shown first when initialized) */}
      {state?.initialized && summary && (
        <section className="card flex flex-wrap items-center justify-between gap-3 border-l-4 p-4" style={{
          borderLeftColor: (state.latest_breadth_pct ?? 0) >= 55 ? '#22c55e' : (state.latest_breadth_pct ?? 0) >= 40 ? '#f59e0b' : '#ef4444',
        }}>
          <div className="flex flex-col gap-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className={cn(
                'pill font-bold',
                (state.latest_breadth_pct ?? 0) >= 55 ? 'is-up' : (state.latest_breadth_pct ?? 0) >= 40 ? 'is-warn' : 'is-down',
              )}>
                {(state.latest_breadth_pct ?? 0) >= 55
                  ? '🟢 綠燈・積極操作'
                  : (state.latest_breadth_pct ?? 0) >= 40
                    ? '🟡 黃燈・防禦精選'
                    : '🔴 紅燈・空手避險'}
              </span>
              <span className="text-sm font-bold text-foreground">
                60 秒今日操作指令（大盤廣度 {state.latest_breadth_pct ?? '—'}%）
              </span>
            </div>
            <p className="text-xs text-muted-foreground">
              {(state.latest_breadth_pct ?? 0) < 40
                ? '市場廣度低於 40% 安全門檻，系統已自動封鎖明日新開多單，保留現金避開空頭下跌段。'
                : `目前持倉 ${state.positions.length} 檔 · 明日預排買進 ${plan?.buy_watchlist.length ?? 0} 檔 · 持倉出場規則 ${plan?.exit_watch_rules?.length ?? 0} 檔。請確認下方停損線與開盤買進上限。`}
            </p>
            {!isUs && plan?.sox_lead_signal?.available && (
              <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px]">
                <span className={cn('pill', plan.sox_lead_signal.early_b5_active ? 'is-up' : 'text-faint')}>
                  🌐 美股費半 ^SOX 跨市場傳導：
                  {plan.sox_lead_signal.early_b5_active
                    ? '啟動（B5 突破門檻提前放寬至 45%）'
                    : '待機（B5 維持 55%）'}
                </span>
                <span className="text-muted-foreground mono">
                  ^SOX {plan.sox_lead_signal.sox_close?.toFixed(1)} · 20D{' '}
                  {plan.sox_lead_signal.sox_ret20_pct != null
                    ? `${plan.sox_lead_signal.sox_ret20_pct >= 0 ? '+' : ''}${plan.sox_lead_signal.sox_ret20_pct.toFixed(1)}%`
                    : '—'}{' '}
                  ({plan.sox_lead_signal.sox_above_ema20 ? '≥EMA20' : '<EMA20'} · {plan.sox_lead_signal.sox_date})
                </span>
              </div>
            )}
            {isUs && plan?.us_macro_sweep?.available && (
              <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px]">
                <span className={cn('pill', plan.us_macro_sweep.sweep_active ? 'is-up' : 'is-warn')}>
                  🌍 趨勢宏觀 {plan.us_macro_sweep.etf_symbol ?? 'TQQQ'} 閒置停泊（零融資）：
                  {plan.us_macro_sweep.sweep_active
                    ? `綠燈啟動（${plan.us_macro_sweep.sweep_frac_pct}% 閒置現金停泊 ${plan.us_macro_sweep.etf_symbol ?? 'TQQQ'}）`
                    : '休眠（保留 100% 現金避險）'}
                </span>
                <span className="text-muted-foreground mono">
                  QQQ≥EMA50 {plan.us_macro_sweep.qqq_ok ? '✓' : '✗'} · VIX/VIX3M{' '}
                  {plan.us_macro_sweep.vix_ratio?.toFixed(2)} &lt; 1.05 {plan.us_macro_sweep.vix_ok ? '✓' : '✗'} (VIX{' '}
                  {plan.us_macro_sweep.vix?.toFixed(1)})
                </span>
              </div>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="pill is-brand mono">淨值 {summary.equity.toLocaleString()} {unitLabel}</span>
            <span className={cn('pill mono', summary.cum_return_pct >= 0 ? 'is-up' : 'is-down')}>
              累積 {summary.cum_return_pct >= 0 ? '+' : ''}{summary.cum_return_pct.toFixed(2)}%
            </span>
          </div>
        </section>
      )}

      {/* Capital Setup / Reset Panel (Collapsed cleanly once active so daily actions stay on top) */}
      {state?.initialized ? (
        <details className="card p-3.5">
          <summary className="flex cursor-pointer items-center justify-between text-xs font-semibold text-muted-foreground">
            <span>⚙️ 展開模擬帳戶重設與資金設定（目前本金 {state.initial_capital.toLocaleString()} {unitLabel} · {state.strategy_mode === 'tri_engine' ? '台股雙主引擎 TW-2E3（50M 3倉+50B+^SOX 3倉・共6倉）' : state.strategy_mode === 'dual_engine' ? (isUs ? '美股雙引擎 75/25' : '台股雙引擎 50/50 1x') : state.strategy_mode === 'wave_compound' ? (isUs ? '美股波段 US-X2（含 TQQQ 65% 宏觀停泊）' : '台股波段 C0') : '防禦短打 V0'}）</span>
            <span className="text-brand-ink">點擊展開</span>
          </summary>
          <div className="mt-3 flex flex-col gap-3">
            <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-5">
              <label className="flex flex-col gap-1">
                <span className="kicker">投入模擬資金（{isUs ? '美元 USD' : '新台幣 元'}）</span>
                <input
                  type="number"
                  min={isUs ? 5000 : 50000}
                  step={isUs ? 10000 : 100000}
                  value={capitalInput}
                  onChange={(e) => setCapitalInput(Number(e.target.value))}
                  className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="kicker">驗收天數目標（日）</span>
                <input
                  type="number"
                  min={1}
                  max={60}
                  value={targetDaysInput}
                  onChange={(e) => setTargetDaysInput(Number(e.target.value))}
                  className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="kicker">動態 PIT 母池家數</span>
                <input
                  type="number"
                  min={40}
                  max={isUs ? 180 : 220}
                  step={20}
                  value={topNInput}
                  onChange={(e) => setTopNInput(Number(e.target.value))}
                  className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="kicker">核心停利操盤模式</span>
                <select
                  value={strategyModeInput}
                  onChange={(e) => setStrategyModeInput(e.target.value as 'tri_engine' | 'dual_engine' | 'wave_compound' | 'defensive_short')}
                  className="h-9 rounded-[9px] border border-line bg-canvas px-3 text-[13px] text-foreground outline-none focus:border-brand"
                >
                  {isUs ? (
                    <>
                      <option value="wave_compound">
                        🔥 美股波段 US-X2 推薦（ATR≥1.8%+贏家120d+TQQQ 65%宏觀停泊・49.4% CAGR / MDD -23.6%）
                      </option>
                      <option value="dual_engine">
                        零融資雙引擎（75% 波段A1 + 25% 保護動能・37.1% CAGR / MDD -20.7%）
                      </option>
                    </>
                  ) : (
                    <>
                      <option value="tri_engine">
                        🏆 台股雙主引擎 1x TW-2E3 推薦（50M 3倉+50B+^SOX 3倉・54.5% CAGR / DSR 97.8%）
                      </option>
                      <option value="dual_engine">
                        台股雙引擎 1x（50%波段C0 + 50%中線防接刀・46.4% CAGR / MDD -33.0%）
                      </option>
                      <option value="wave_compound">
                        波段複利 C0（單引擎・動態ATR・35.4% CAGR / MDD -46.7%）
                      </option>
                    </>
                  )}
                  <option value="defensive_short">防禦短打 V0（5倉 Inv-ATR・EMA10快出）</option>
                </select>
              </label>
              <div className="flex items-end">
                <button type="button" onClick={handleStart} disabled={busy} className="btn btn-primary h-9 w-full">
                  <Flame className="size-4" />
                  {busy ? '啟動中...' : '重設並啟動新回合'}
                </button>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-4 text-xs text-muted-foreground">
              <label className="flex items-center gap-2">
                <span className="text-faint">部位分配：</span>
                <select
                  value={sizingModeInput}
                  onChange={(e) => setSizingModeInput(e.target.value as PaperSizingMode)}
                  className="h-8 rounded-[8px] border border-line bg-canvas px-2 text-xs text-foreground outline-none focus:border-brand"
                >
                  <option value="inv_atr_mild">
                    {isUs ? '波動率平價 InvATR_Mild (0.70–1.35x)' : '🛡️ 波動率平價 InvATR_Mild（台股推薦・MDD -28.9% / Sh 1.56）'}
                  </option>
                  <option value="equal">
                    {isUs ? '🏆 固定等權 Equal-Weight（美股推薦・33%×3）' : '固定等權 Equal-Weight（16.5%×6・最高報酬）'}
                  </option>
                </select>
              </label>
              <label className="flex items-center gap-2">
                <span className="text-faint">因果起日（選填）：</span>
                <input
                  type="date"
                  value={startDateInput}
                  onChange={(e) => setStartDateInput(e.target.value)}
                  className="h-8 rounded-[8px] border border-line bg-canvas px-2 text-xs text-foreground outline-none focus:border-brand"
                  title="指定過去某日（如上週五）起以零未來視角逐日回放進場，留空則從今日開始"
                />
              </label>
              {!isUs ? (
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={oddLotInput} onChange={(e) => setOddLotInput(e.target.checked)} className="size-4 accent-brand" />
                  允許盤中零股（10萬必開）
                </label>
              ) : (
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={fractionalInput} onChange={(e) => setFractionalInput(e.target.checked)} className="size-4 accent-brand" />
                  允許美股碎股（推薦・吃滿尾數現金）
                </label>
              )}
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={hotSectorInput} onChange={(e) => setHotSectorInput(e.target.checked)} className="size-4 accent-brand" />
                {isUs ? 'PIT Top-100 + GICS 熱門產業 + ATR≥1.8%' : 'PIT Top-100 + 熱門族群 + 投信20日買超 + ATR≥2.2%'}
              </label>
            </div>
            {allocAdvice && (
              <div className="rounded-[10px] border border-brand/30 bg-brand-soft/15 px-3 py-2.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-bold text-foreground">
                    💡 本金 {capitalInput.toLocaleString()} {unitLabel} 最適配置推薦：{allocAdvice.headline}
                  </span>
                  <span className="pill is-up text-[11px]">{allocAdvice.backtest_badge}</span>
                </div>
                <p className="mt-1 text-muted-foreground">
                  每槽預估配置：
                  <strong className="mono text-foreground">
                    {allocAdvice.slot_amount_range[0] !== allocAdvice.slot_amount_range[1]
                      ? `${allocAdvice.slot_amount_range[0].toLocaleString()} ~ ${allocAdvice.slot_amount_range[1].toLocaleString()} ${unitLabel}`
                      : `${allocAdvice.est_slot_amount.toLocaleString()} ${unitLabel}`}
                  </strong>
                  （共 {allocAdvice.recommended_max_positions} 槽{allocAdvice.tqqq_sweep_pct > 0 ? ` ＋ 閒置現金 ${allocAdvice.tqqq_sweep_pct}% TQQQ 泊車` : ''}）· {allocAdvice.rationale}
                </p>
              </div>
            )}
          </div>
        </details>
      ) : (
      <Panel
        title={`投入資金並啟動 10 日${isUs ? '美股' : '台股'}模擬驗收`}
        sub={isUs
          ? '採用已通過 2020–2026 嚴格因果 9 關審計之「美股波段複利 US-X2（ATR≥1.8% + 贏家120d + 趨勢宏觀停泊 TQQQ 65%・US-200 +1522.5% / 49.4% CAGR / Sh 1.39 / MDD -23.6% / Cal 2.10 / 零融資）」模型'
          : '採用已通過 2020–2026 嚴格因果 9 關審計之「🏆 台股雙主引擎 1x TW-2E3（50%中線ATR≥2.5% 3倉 + 50% B5起爆+^SOX傳導 3倉・共6倉・54.5% CAGR / Sh 1.75 / DSR 97.8%）」策略（含 0.3% 證交稅與滑價）'}
        action={(
          <button type="button" onClick={handleStart} disabled={busy} className="btn btn-primary">
            <Flame className="size-4" />
            {busy ? '啟動中...' : '投入資金並開始第 1 天'}
          </button>
        )}
      >
        <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-5">
          <label className="flex flex-col gap-1">
            <span className="kicker">投入模擬資金（{isUs ? '美元 USD' : '新台幣 元'}）</span>
            <input
              type="number"
              min={isUs ? 5000 : 50000}
              step={isUs ? 10000 : 100000}
              value={capitalInput}
              onChange={(e) => setCapitalInput(Number(e.target.value))}
              className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="kicker">驗收天數目標（日）</span>
            <input
              type="number"
              min={1}
              max={60}
              value={targetDaysInput}
              onChange={(e) => setTargetDaysInput(Number(e.target.value))}
              className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="kicker">動態 PIT 母池家數（從前 N 檔取當下 Top-100）</span>
            <input
              type="number"
              min={40}
              max={isUs ? 180 : 220}
              step={20}
              value={topNInput}
              onChange={(e) => setTopNInput(Number(e.target.value))}
              className="h-9 rounded-[9px] border border-line bg-canvas px-3 num text-[13px] text-foreground outline-none focus:border-brand"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="kicker">核心停利操盤模式</span>
            <select
              value={strategyModeInput}
              onChange={(e) => setStrategyModeInput(e.target.value as 'tri_engine' | 'dual_engine' | 'wave_compound' | 'defensive_short')}
              className="h-9 rounded-[9px] border border-line bg-canvas px-3 text-[13px] text-foreground outline-none focus:border-brand"
            >
              {isUs ? (
                <>
                  <option value="wave_compound">
                    🔥 美股波段 US-X2 推薦（ATR≥1.8%+贏家120d+TQQQ 65%宏觀停泊・49.4% CAGR / MDD -23.6%）
                  </option>
                  <option value="dual_engine">
                    零融資雙引擎（75% 波段A1 + 25% 保護動能・37.1% CAGR / MDD -20.7%）
                  </option>
                </>
              ) : (
                <>
                  <option value="tri_engine">
                    🏆 台股雙主引擎 1x TW-2E3 推薦（50M 3倉+50B+^SOX 3倉・54.5% CAGR / DSR 97.8%）
                  </option>
                  <option value="dual_engine">
                    台股雙引擎 1x（50%波段C0 + 50%中線防接刀・46.4% CAGR / MDD -33.0%）
                  </option>
                  <option value="wave_compound">
                    波段複利 C0（單引擎・動態ATR・35.4% CAGR / MDD -46.7%）
                  </option>
                </>
              )}
              <option value="defensive_short">防禦短打 V0（5倉 Inv-ATR・EMA10快出）</option>
            </select>
          </label>
          <div className="flex flex-col justify-end gap-2 pt-2 text-[13px] text-muted-foreground">
            {!isUs ? (
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={oddLotInput}
                  onChange={(e) => setOddLotInput(e.target.checked)}
                  className="size-4 accent-brand"
                />
                允許零股精準控倉
                {capitalInput < 500_000 && !oddLotInput && (
                  <span className="text-xs font-semibold text-warn">（⚠ 本金 &lt; 50 萬不開零股將買不到高價股）</span>
                )}
              </label>
            ) : (
              <span className="text-xs text-faint">美股模式：自動以 1 股為交易單位 · 財報前 4 日禁止買進</span>
            )}
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={hotSectorInput}
                onChange={(e) => setHotSectorInput(e.target.checked)}
                className="size-4 accent-brand"
              />
              {isUs ? 'PIT Top-100 + GICS 熱門產業 + ATR≥1.8%' : 'PIT Top-100 + 熱門族群 + 投信20日買超 + ATR≥2.2%'}
            </label>
          </div>
        </div>
      </Panel>
      )}

      {loading && !state ? (
        <div className="card p-8 text-center text-sm text-faint">載入模擬帳戶中...</div>
      ) : state?.initialized && summary ? (
        <>
          {/* Live Account Summary Bento */}
          <section className="hatch">
            <div className="section-head">
              <div>
                <h2 className="section-title">
                  模擬帳戶即時戰況（第 {summary.days_completed} / {summary.target_days} 天）
                </h2>
                <p className="section-sub">
                  初始本金 {state.initial_capital.toLocaleString()} {unitLabel} · 最後更新 {state.last_updated}
                </p>
              </div>
              <span className={cn('pill', state.status === 'COMPLETED_10D' ? 'is-up' : 'is-brand')}>
                {state.status === 'COMPLETED_10D' ? '已完成 10 日驗收' : '實戰追蹤進行中'}
              </span>
            </div>
            <div className="bento">
              <div className="bento-tile">
                <div className="bento-head"><span className="bento-ico"><TrendingUp /></span>目前總資產淨值</div>
                <div className="bento-value">{summary.equity.toLocaleString()}<small> {unitLabel}</small></div>
                <div className="bento-foot">可用現金 {summary.cash.toLocaleString()} {unitLabel}</div>
              </div>
              <div className="bento-tile">
                <div className="bento-head"><span className="bento-ico"><Zap /></span>累積 / 今日漲跌幅</div>
                <div className={cn('bento-value', summary.cum_return_pct >= 0 ? 'text-up' : 'text-down')}>
                  {summary.cum_return_pct >= 0 ? '+' : ''}{summary.cum_return_pct.toFixed(2)}<small>%</small>
                </div>
                <div className="bento-foot">
                  今日漲跌 {summary.daily_return_pct >= 0 ? '+' : ''}{summary.daily_return_pct.toFixed(2)}%
                </div>
              </div>
              <div className="bento-tile">
                <div className="bento-head"><span className="bento-ico"><Activity /></span>已實現 / 未實現損益</div>
                <div className={cn('bento-value', (summary.realized_pnl + summary.unrealized_pnl) >= 0 ? 'text-up' : 'text-down')}>
                  {(summary.realized_pnl + summary.unrealized_pnl) >= 0 ? '+' : ''}
                  {(summary.realized_pnl + summary.unrealized_pnl).toLocaleString()}
                </div>
                <div className="bento-foot">
                  已實現 {summary.realized_pnl.toLocaleString()} · 浮盈 {summary.unrealized_pnl.toLocaleString()}
                </div>
              </div>
              <div className="bento-tile">
                <div className="bento-head"><span className="bento-ico"><ShieldAlert /></span>平倉勝率 / 統計顯著性</div>
                <div className="bento-value">{summary.win_rate_pct.toFixed(1)}<small>%</small></div>
                <div className="bento-foot">
                  共 {summary.total_trades} 筆平倉 · 廣度 {state.latest_breadth_pct ?? '—'}%
                  {summary.lw_risk && summary.lw_risk.assets > 0 && ` · LW波動 ${summary.lw_risk.ann_vol_pct}%`}
                  {summary.statistical_audit && summary.statistical_audit.total_trades >= 2 && (
                    ` · 實單 t=${summary.statistical_audit.t_stat.toFixed(2)} (95% CI ${summary.statistical_audit.boot_ci_low_pct.toFixed(1)}%~${summary.statistical_audit.boot_ci_high_pct.toFixed(1)}%)`
                  )}
                </div>
                {summary.sealed_oos_benchmark && (
                  <div className="mt-1 text-[11px] text-faint">
                    Sealed OOS ({summary.sealed_oos_benchmark.period}): CAGR{' '}
                    {summary.sealed_oos_benchmark.cagr_pct?.toFixed(1) ?? '—'}% · Sharpe{' '}
                    {summary.sealed_oos_benchmark.sharpe?.toFixed(2) ?? '—'}
                    {summary.sealed_oos_benchmark.t_stat != null && (
                      <>
                        {' '}
                        · t={summary.sealed_oos_benchmark.t_stat.toFixed(2)} (p={summary.sealed_oos_benchmark.t_p_value?.toFixed(3)}, Bootstrap 95% CI{' '}
                        {summary.sealed_oos_benchmark.boot_ci_low_pct?.toFixed(1)}%~{summary.sealed_oos_benchmark.boot_ci_high_pct?.toFixed(1)}%)
                      </>
                    )}
                  </div>
                )}
              </div>
            </div>
          </section>

          {/* Daily Per-Stock PnL & Portfolio Attribution Panel (Updates every daily close & intraday MTM) */}
          {activePnlSnap && (
            <Panel
              title={`📊 每日個股收益與績效歸因（${activePnlSnap.date}）`}
              sub={`檢視當日每檔股票的損益貢獻（嚴格區分留倉／今日新買／今日平倉口徑） · 部位分配：${
                state.sizing_mode === 'inv_atr_mild' ? '波動率風險平價 InvATR_Mild' : '固定等權 Equal-Weight'
              }${isUs ? (state.fractional ? ' · 碎股' : ' · 整股') : (state.odd_lot ? ' · 盤中零股' : ' · 整張')}`}
              action={(
                <div className="flex flex-wrap items-center gap-1.5">
                  {pnlSnapshots.slice(0, 10).map((sn) => {
                    const isActive = sn.date === activePnlSnap.date;
                    return (
                      <button
                        key={sn.date}
                        type="button"
                        onClick={() => setSelectedPnlDate(sn.date)}
                        className={cn(
                          'btn h-7 px-2 mono text-[11px]',
                          isActive ? 'btn-primary' : 'btn-ghost',
                        )}
                      >
                        {sn.date.slice(5)}
                        <span className={cn('ms-1 text-[10px]', sn.daily_return_pct >= 0 ? 'text-up' : 'text-down')}>
                          {sn.daily_return_pct >= 0 ? '+' : ''}{sn.daily_return_pct.toFixed(1)}%
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}
            >
              {(() => {
                const dayPnl = activePnlSnap.daily_pnl ?? activePnlRows.reduce((acc, r) => acc + r.today_pnl, 0);
                const winCnt = activePnlRows.filter((r) => r.today_pnl > 0).length;
                const loseCnt = activePnlRows.filter((r) => r.today_pnl < 0).length;
                const topMover = activePnlRows.length > 0
                  ? activePnlRows.reduce((best, r) => (r.today_pnl > best.today_pnl ? r : best), activePnlRows[0])
                  : null;
                const gapOk = Math.abs(activePnlSnap.accounting_gap ?? 0) < (isUs ? 0.05 : 2);
                return (
                  <div className="flex flex-col gap-3">
                    <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                      <div className="rounded-[9px] border border-line bg-canvas p-2.5">
                        <span className="kicker">{activePnlSnap.date} 當日總損益</span>
                        <div className={cn('mt-1 num text-base font-bold', dayPnl >= 0 ? 'text-up' : 'text-down')}>
                          {fmtSignedMoney(dayPnl)}
                          <span className="ms-1.5 text-xs font-semibold">
                            ({activePnlSnap.daily_return_pct >= 0 ? '+' : ''}{activePnlSnap.daily_return_pct.toFixed(2)}%)
                          </span>
                        </div>
                        <span className="text-[10.5px] text-faint">
                          期末淨值 {activePnlSnap.equity.toLocaleString()} {unitLabel} · 現金 {activePnlSnap.cash.toLocaleString()} {unitLabel}
                        </span>
                      </div>
                      <div className="rounded-[9px] border border-line bg-canvas p-2.5">
                        <span className="kicker">當日個股勝敗分布</span>
                        <div className="mt-1 flex items-baseline gap-2 num text-base font-bold">
                          <span className="text-up">{winCnt} 檔賺</span>
                          <span className="text-faint">/</span>
                          <span className="text-down">{loseCnt} 檔賠</span>
                        </div>
                        <span className="text-[10.5px] text-faint">當日活躍標的共 {activePnlRows.length} 檔</span>
                      </div>
                      <div className="rounded-[9px] border border-line bg-canvas p-2.5">
                        <span className="kicker">當日最大收益貢獻</span>
                        <div className="mt-1 truncate text-sm font-bold text-foreground">
                          {topMover ? `${topMover.symbol} ${topMover.name}` : '當日空手觀望'}
                        </div>
                        <span className={cn('mono text-[11px]', (topMover?.today_pnl ?? 0) >= 0 ? 'text-up' : 'text-down')}>
                          {topMover
                            ? `${fmtSignedMoney(topMover.today_pnl)}（貢獻 ${topMover.contribution_pct >= 0 ? '+' : ''}${topMover.contribution_pct.toFixed(2)}%）`
                            : '現金 100% 待機'}
                        </span>
                      </div>
                      <div className="rounded-[9px] border border-line bg-canvas p-2.5">
                        <span className="kicker">帳本會計守恆驗算</span>
                        <div className="mt-1 flex items-center gap-1.5 text-sm font-bold">
                          <span className={cn('pill text-[11px]', gapOk ? 'is-up' : 'is-warn')}>
                            {gapOk ? '✓ Σ單股 = 總淨值變動' : `差額 ${(activePnlSnap.accounting_gap ?? 0).toFixed(2)}`}
                          </span>
                        </div>
                        <span className="text-[10.5px] text-faint">
                          累積總報酬 {activePnlSnap.cum_return_pct >= 0 ? '+' : ''}{activePnlSnap.cum_return_pct.toFixed(2)}%
                        </span>
                      </div>
                    </div>

                    {activePnlRows.length === 0 ? (
                      <p className="rounded-[9px] border border-line/70 bg-canvas/60 py-5 text-center text-xs text-faint">
                        {activePnlSnap.date} 為基準建倉掃描日或空手避險日（當日無成交與持倉，等待隔日開盤按預排策略進場）。
                      </p>
                    ) : (
                      <div className="overflow-x-auto">
                        <table className="data-table">
                          <thead>
                            <tr>
                              <th>代號 / 名稱</th>
                              <th>狀態 / 引擎</th>
                              <th className="is-num">股數</th>
                              <th className="is-num">昨收(成本) → 現價</th>
                              <th className="is-num">當日收益（金額 / %）</th>
                              <th className="is-num">總資產貢獻</th>
                              <th className="is-num">累積損益</th>
                              <th className="is-num">資金佔比</th>
                            </tr>
                          </thead>
                          <tbody>
                            {activePnlRows.map((row) => (
                              <tr
                                key={`${activePnlSnap.date}-${row.symbol}-${row.status}`}
                                onClick={() => void loadSymbolChart(row.symbol, true)}
                                className="cursor-pointer transition-colors hover:bg-hover/60"
                              >
                                <td>
                                  <span className="mono font-bold text-brand-ink">{row.symbol}</span>
                                  <span className="ms-1.5 text-xs text-foreground">{row.name}</span>
                                </td>
                                <td>
                                  <div className="flex flex-wrap items-center gap-1">
                                    <span className={cn(
                                      'pill text-[10.5px]',
                                      row.status === 'NEW_BUY' ? 'is-brand' : row.status === 'CLOSED' ? 'is-warn' : '',
                                    )}>
                                      {row.status === 'NEW_BUY' ? '今日新買' : row.status === 'CLOSED' ? '今日平倉' : '留倉'}
                                    </span>
                                    <span className="text-[11px] text-faint">{row.sleeve_label}</span>
                                  </div>
                                </td>
                                <td className="is-num mono">{row.shares.toLocaleString()}</td>
                                <td className="is-num mono text-xs">
                                  {row.prev_price.toFixed(2)} → <strong className="text-foreground">{row.price.toFixed(2)}</strong>
                                </td>
                                <td className="is-num">
                                  <span className={cn('pill mono font-bold', row.today_pnl >= 0 ? 'is-up' : 'is-down')}>
                                    {fmtSignedMoney(row.today_pnl)}
                                  </span>
                                  <div className={cn('mono text-[11px]', row.today_return_pct >= 0 ? 'text-up' : 'text-down')}>
                                    {row.today_return_pct >= 0 ? '+' : ''}{row.today_return_pct.toFixed(2)}%
                                  </div>
                                </td>
                                <td className="is-num">
                                  <span className={cn('mono text-xs font-semibold', row.contribution_pct >= 0 ? 'text-up' : 'text-down')}>
                                    {row.contribution_pct >= 0 ? '+' : ''}{row.contribution_pct.toFixed(2)}%
                                  </span>
                                </td>
                                <td className="is-num">
                                  {row.status === 'CLOSED' ? (
                                    <span className={cn('mono text-xs font-semibold', (row.realized_pnl ?? 0) >= 0 ? 'text-up' : 'text-down')}>
                                      已實現 {fmtSignedMoney(row.realized_pnl ?? 0)} ({(row.realized_pct ?? 0) >= 0 ? '+' : ''}{(row.realized_pct ?? 0).toFixed(2)}%)
                                    </span>
                                  ) : (
                                    <div>
                                      <span className={cn('mono text-xs font-semibold', row.unrealized_pnl >= 0 ? 'text-up' : 'text-down')}>
                                        {fmtSignedMoney(row.unrealized_pnl)}
                                      </span>
                                      <div className="mono text-[10.5px] text-faint">
                                        {row.unrealized_pct >= 0 ? '+' : ''}{row.unrealized_pct.toFixed(2)}%
                                      </div>
                                    </div>
                                  )}
                                </td>
                                <td className="is-num mono text-xs">
                                  {row.weight_pct > 0 ? `${row.weight_pct.toFixed(1)}%` : '—'}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                );
              })()}
            </Panel>
          )}

          {/* Pre-Armed Tomorrow Entry & Exit Rules (Generated from Today's Close) */}
          {plan && (
            <Panel
              title={`盤後預排：隔日進退場判斷機制（基準收盤日 ${plan.analysis_close_date ?? '—'}）`}
              sub={`收盤大盤廣度 ${plan.market_breadth_pct ?? '—'}% · ${plan.allow_new_entries ? (plan.bear_defense_active ? '廣度 < 55%，已啟動空頭領頭羊防禦（Ret60≥65% 且量增 ≥1.15x）' : '廣度充足，允許明日開盤依熱門族群預掛條件買進') : '廣度 < 40%，明日封鎖新開多單以防空頭風險'} · 單族群上限 2 倉 / Inv-ATR 定權 / 收盤停損 + 盤中 -3ATR 止血`}
            >
              <div className="flex flex-col gap-4">
                <div>
                  <p className="mb-2 text-xs font-bold text-brand-ink">
                    一、明日預備買進清單（依產業熱度 + OU 超賣深度 + 路徑效率{isUs ? ' + 90日 VPVR POC 支撐' : ''}結構評分排序，共 {plan.buy_watchlist.length} 檔）
                  </p>
                  {plan.buy_watchlist.length === 0 ? (
                    <p className="rounded-[10px] border border-line bg-canvas p-4 text-sm text-faint">
                      {!plan.allow_new_entries
                        ? `⚠️ 目前處於空頭防禦封鎖狀態：基準收盤日大盤廣度僅 ${plan.market_breadth_pct ?? '—'}%（低於 40% 安全門檻），系統已強制封鎖新開多單、保留現金避險。`
                        : `今日收盤後前 ${state.top_n} 大標的中，尚無同時滿足「熱門族群 PR≥65% + ATR%≥${isUs ? '1.5%' : '2.2%'} + 上升趨勢 + 短線超賣止穩」的結構買進訊號。`}
                    </p>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>代號 / 名稱</th>
                            <th>{isUs ? 'GICS 產業 / 下次財報 / ATR%' : '族群熱度 / 投信20日 / ATR%'}</th>
                            <th className="is-num">今日收盤</th>
                            <th className="is-num">歷史勝率 (筆數)</th>
                            <th className="is-num">開盤買進上限</th>
                            <th className="is-num" title={`依策略單倉權重 (${isUs ? 'A1' : 'C0'} 33% / V0 Inv-ATR) 計算的預計下單股數`}>預排股數</th>
                            <th className="is-num" title="進場後若收盤跌破此價即停損出場 (買價 - 2.2/2.1 ATR)">預設停損價</th>
                            <th className="is-num" title="買進後若漲至此價，系統自動把停損上移鎖在成本之上保本">保本啟動價</th>
                            <th className="is-num" title={`V0 為固定停利價；${isUs ? 'A1' : 'C0'} 波段複利不設上限改用移動追蹤停利`}>預設停利 / 追蹤</th>
                            <th>線圖</th>
                          </tr>
                        </thead>
                        <tbody>
                          {plan.buy_watchlist.map((c) => (
                            <tr key={c.symbol}>
                              <td>
                                <Link href={`/stocks/${c.symbol}`} className="mono font-bold text-brand-ink hover:underline">
                                  {c.symbol}
                                </Link>
                                <span className="ms-2 text-xs text-faint">{c.name}</span>
                              </td>
                              <td className="text-xs">
                                <span className="pill is-brand">
                                  {c.sector_name || '強勢族群'} {c.sector_rank_pct != null ? `PR${c.sector_rank_pct.toFixed(0)}` : ''}
                                </span>
                                {!isUs && c.trust_20d_ratio_pct != null && (
                                  <span className={cn('ms-1 pill', c.trust_20d_ratio_pct > 0 ? 'is-up' : 'is-warn')}>
                                    投信 {c.trust_20d_ratio_pct >= 0 ? '+' : ''}{c.trust_20d_ratio_pct.toFixed(2)}%
                                  </span>
                                )}
                                {isUs && c.next_earnings && (
                                  <span className="ms-1 pill is-warn">財報 {c.next_earnings}</span>
                                )}
                                {c.atr_pct != null && (
                                  <span className="ms-1 text-faint">({c.atr_pct.toFixed(1)}%)</span>
                                )}
                              </td>
                              <td className="is-num">{c.signal_close.toFixed(2)}</td>
                              <td className="is-num">
                                <span className={cn('pill', c.hist_win_rate_pct >= 50 ? 'is-up' : 'is-warn')}>
                                  {c.hist_win_rate_pct.toFixed(1)}% ({c.hist_trades}筆)
                                </span>
                              </td>
                              <td className="is-num font-semibold">≤ {c.max_entry_price.toFixed(2)}</td>
                              <td className="is-num">{c.planned_shares.toLocaleString()}</td>
                              <td className="is-num text-down">{c.preset_stop_price.toFixed(2)}</td>
                              <td className="is-num text-warn">{c.preset_ratchet_price.toFixed(2)}</td>
                              <td className="is-num text-up">
                                {c.preset_target_price > 0 ? c.preset_target_price.toFixed(2) : '移動停利 (無上限)'}
                              </td>
                              <td>
                                <button
                                  type="button"
                                  onClick={() => void loadSymbolChart(c.symbol, true)}
                                  className={cn('pill cursor-pointer', chartSymbol === c.symbol ? 'is-brand' : 'hover:bg-hover')}
                                >
                                  <CandlestickChart className="size-3.5" /> 看線圖
                                </button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>

                {plan.exit_watch_rules.length > 0 && (
                  <div>
                    <p className="mb-2 text-xs font-bold text-warn">
                      二、目前持倉當日 / 隔日明確停損停利價位（觸發任一價位即執行出場，避免錯過停損點）
                    </p>
                    <div className="flex flex-col gap-2">
                      {plan.exit_watch_rules.map((rule) => (
                        <div key={rule.symbol} className="rounded-[10px] border border-line bg-canvas p-3 text-sm">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div>
                              <span className="mono font-bold text-brand-ink">{rule.symbol} {rule.name}</span>
                              <span className="ms-2 text-xs text-faint">（已持有 {rule.hold_days}/{rule.max_hold_days} 天）</span>
                            </div>
                            <div className="flex flex-wrap gap-1.5 text-xs">
                              {rule.hard_stop_price > 0 ? (
                                <>
                                  <span className="pill is-down">今日收盤停損 &lt; {rule.hard_stop_price.toFixed(2)}</span>
                                  {rule.catastrophe_stop_price != null && rule.catastrophe_stop_price > 0 && (
                                    <span className="pill is-down">盤中緊急停損 ≤ {rule.catastrophe_stop_price.toFixed(2)}</span>
                                  )}
                                  {rule.ratchet_trigger_price > 0 && (
                                    <span className="pill is-warn">
                                      保本觸發 ≥ {rule.ratchet_trigger_price.toFixed(2)}（鎖 {rule.breakeven_lock_price.toFixed(2)}）
                                    </span>
                                  )}
                                  <span className="pill is-up">
                                    {rule.target_profit_price > 0
                                      ? `停利 ≥ ${rule.target_profit_price.toFixed(2)} / EMA10 ${rule.ema10_revert_price.toFixed(2)}`
                                      : '停利：無上限移動追蹤'}
                                  </span>
                                </>
                              ) : (
                                <span className="pill is-brand">宏觀4因子綠燈動態控管（訊號觸發或轉弱自動撤回現金）</span>
                              )}
                            </div>
                          </div>
                          <p className="mt-1.5 text-xs text-muted-foreground">{rule.rule_summary}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </Panel>
          )}

          {/* Always-On Structural Recommendations with Full Pass/Missing Breakdown + Manual Buy */}
          {plan?.recommended_candidates && plan.recommended_candidates.length > 0 && (
            <Panel
              title={`🎯 盤後結構推薦名單（完整達標項目・供你自主評估是否買進，共 ${plan.recommended_candidates.length} 檔）`}
              sub={
                !plan.allow_new_entries
                  ? `大盤廣度 ${plan.market_breadth_pct ?? '—'}% < 40%（系統自動買進已鎖定空手避險）；以下列出個股結構最強前 ${plan.recommended_candidates.length} 檔與已達標 / 尚缺條件，點選可看現價 5/10/20 日勝率，或由你自主決定模擬買進`
                  : `依「回踩 6 項」與「🚀 起爆突破 B5 6 項」雙軌結構達標率排序；點選可查看現價勝率診斷與 K 線，或一鍵自主模擬買進並自動掛載 -2.2 ATR / -3.0 ATR 停損`
              }
            >
              <div className="grid gap-3 md:grid-cols-2">
                {plan.recommended_candidates.map((rec) => {
                  const alreadyHeld = state.positions.some((p) => p.symbol === rec.symbol);
                  const liveRecPx = liveQuotesMap[rec.symbol]?.price ?? rec.close;
                  const bestPassed = rec.best_track === 'breakout' ? rec.breakout_passed : rec.pullback_passed;
                  const bestRate = rec.best_track === 'breakout' ? rec.breakout_rate_pct : rec.pullback_rate_pct;
                  const isBuyingThis = buyingSymbol === rec.symbol;
                  const isSelected = chartSymbol === rec.symbol;
                  const noCash = (summary?.cash ?? 0) < liveRecPx * (isUs || state.odd_lot ? 1 : 1000);
                  return (
                    <div
                      key={rec.symbol}
                      className={cn(
                        'flex flex-col justify-between gap-2.5 rounded-[12px] border bg-canvas/85 p-3.5 transition-colors',
                        isSelected ? 'border-brand ring-1 ring-brand/40' : 'border-line hover:border-brand/50',
                      )}
                    >
                      <div className="flex flex-col gap-2">
                        {/* Header: Symbol + Name + Sector + Track Badges */}
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Link
                              href={`/stocks/${rec.symbol}`}
                              className="mono text-sm font-bold text-brand-ink hover:underline"
                            >
                              {rec.symbol} {rec.name}
                            </Link>
                            <span className="pill text-[11px]">{rec.sector_name}</span>
                          </div>
                          <div className="flex flex-wrap items-center gap-1">
                            <span
                              className={cn(
                                'pill text-[11px] font-bold',
                                rec.pullback_passed >= 5 ? 'is-up' : rec.pullback_passed >= 4 ? 'is-warn' : 'text-faint',
                                rec.best_track === 'pullback' && 'ring-1 ring-brand/60',
                              )}
                            >
                              回踩 {rec.pullback_passed}/{rec.pullback_total} ({rec.pullback_rate_pct.toFixed(0)}%)
                            </span>
                            {(!isUs || rec.breakout_passed >= 4) && (
                              <span
                                className={cn(
                                  'pill text-[11px] font-bold',
                                  rec.breakout_passed >= 5 ? 'is-up' : rec.breakout_passed >= 4 ? 'is-warn' : 'text-faint',
                                  rec.best_track === 'breakout' && 'ring-1 ring-brand/60',
                                )}
                              >
                                🚀 B5 {rec.breakout_passed}/{rec.breakout_total} ({rec.breakout_rate_pct.toFixed(0)}%)
                              </span>
                            )}
                          </div>
                        </div>

                        {/* Verdict */}
                        <div className="flex flex-wrap items-center justify-between gap-1 text-xs">
                          <span
                            className={cn(
                              'pill text-[11px]',
                              rec.verdict_tone === 'up' ? 'is-up' : rec.verdict_tone === 'warn' ? 'is-warn' : 'is-down',
                            )}
                          >
                            <Sparkles className="size-3" />
                            {rec.verdict}
                          </span>
                          <span className="mono text-[11px] text-muted-foreground">
                            主力模式：{rec.best_track === 'breakout' ? '起爆突破 B5' : '趨勢回踩'}（{bestPassed}/6 · {bestRate.toFixed(0)}%）
                          </span>
                        </div>

                        {/* Passed & Missing Criteria Pills */}
                        <div className="flex flex-col gap-1.5 rounded-[8px] border border-line/70 bg-background/40 p-2.5 text-[11px]">
                          <div className="flex flex-wrap items-center gap-1">
                            <span className="font-semibold text-up">已達標：</span>
                            {rec.passed_checks.map((item) => (
                              <span
                                key={item}
                                className="inline-flex items-center gap-1 rounded-full bg-up/10 px-2 py-0.5 text-up"
                              >
                                <CheckCircle2 className="size-3 shrink-0" />
                                {item}
                              </span>
                            ))}
                          </div>
                          {rec.missing_checks.length > 0 && (
                            <div className="flex flex-wrap items-center gap-1">
                              <span className="font-semibold text-warn">尚缺／提醒：</span>
                              {rec.missing_checks.map((item) => (
                                <span
                                  key={item}
                                  className="inline-flex items-center gap-1 rounded-full bg-down/10 px-2 py-0.5 text-down"
                                >
                                  <XCircle className="size-3 shrink-0" />
                                  {item}
                                </span>
                              ))}
                            </div>
                          )}
                        </div>

                        {/* Price & Auto-Stop Blueprint Strip */}
                        <div className="grid grid-cols-2 gap-1.5 text-[11px] sm:grid-cols-4">
                          <div className="rounded-[6px] border border-line/60 px-2 py-1">
                            <div className="text-faint">參考現價</div>
                            <div className="mono font-bold text-foreground">{fmtPx(liveRecPx)}</div>
                          </div>
                          <div className="rounded-[6px] border border-line/60 px-2 py-1">
                            <div className="text-faint">收盤停損 (-2.2ATR)</div>
                            <div className="mono font-semibold text-down">{fmtPx(rec.preset_stop_price)}</div>
                          </div>
                          <div className="rounded-[6px] border border-line/60 px-2 py-1">
                            <div className="text-faint">保本啟動價</div>
                            <div className="mono font-semibold text-warn">{fmtPx(rec.preset_ratchet_price)}</div>
                          </div>
                          <div className="rounded-[6px] border border-line/60 px-2 py-1">
                            <div className="text-faint">建議單倉 ({rec.planned_weight_pct}%)</div>
                            <div className="mono font-semibold text-foreground">{rec.planned_shares.toLocaleString()} 股</div>
                          </div>
                        </div>
                      </div>

                      {/* Actions */}
                      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line/60 pt-2">
                        <span className="mono text-[11px] text-faint">
                          ATR {rec.atr_pct.toFixed(1)}% · ADX {rec.adx_14.toFixed(0)} · 距52W高 {rec.dist_52w_high_pct >= 0 ? '+' : ''}{rec.dist_52w_high_pct.toFixed(1)}%
                        </span>
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => void loadSymbolChart(rec.symbol, true)}
                            className={cn('btn btn-ghost h-8 px-2.5 text-xs', isSelected && 'text-brand-ink')}
                          >
                            <CandlestickChart className="size-3.5" />
                            現價勝率 &amp; K線
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleManualBuy(rec)}
                            disabled={busy || alreadyHeld || noCash}
                            className="btn btn-primary h-8 px-3 text-xs"
                            title={
                              alreadyHeld
                                ? '目前已持有此檔股票'
                                : noCash
                                  ? '模擬帳戶可用現金不足'
                                  : `以最新市價自主模擬買進約 ${rec.planned_weight_pct}% 資金並掛載自動停損`
                            }
                          >
                            <ShoppingCart className="size-3.5" />
                            {alreadyHeld
                              ? '已持有'
                              : isBuyingThis
                                ? '買進中...'
                                : noCash
                                  ? '現金不足'
                                  : '自主模擬買進'}
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </Panel>
          )}

          {/* Open Positions with Live Quote, Today Stop/Target Levels & Dynamic Stop Adjustment */}
          <Panel
            title={`目前模擬持倉部位與當日停損停利價（${state.positions.length} / ${state.max_positions} 檔）`}
            sub="明確標示「今日收盤停損線」、「盤中 -3ATR 緊急止血價」與「當日停利 / 保本啟動價」，避免盤中錯過停損"
          >
            {state.positions.length === 0 ? (
              <p className="py-6 text-center text-sm text-faint">
                目前空手持有現金，等待「執行預排買賣」於明日開盤條件符合時自動進場。
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>代號 / 名稱</th>
                      <th className="is-num">股數</th>
                      <th className="is-num">買進成本</th>
                      <th className="is-num">即時現價</th>
                      <th className="is-num">未實現損益</th>
                      <th className="is-num">當日停損線 (收盤 / 盤中緊急)</th>
                      <th className="is-num">當日保本 / 停利線</th>
                      <th>微調停損 / 平倉</th>
                    </tr>
                  </thead>
                  <tbody>
                    {state.positions.map((pos) => {
                      const stopP = pos.today_stop_price ?? pos.trail_stop;
                      const catStopP = pos.today_catastrophe_stop ?? Number((pos.entry_price - 3 * pos.entry_atr).toFixed(2));
                      const ratchetP = pos.today_ratchet_trigger ?? Number((pos.entry_price + (isUs ? 0.9 : 1.2) * pos.entry_atr).toFixed(2));
                      const targetP = pos.today_target_price ?? 0;
                      const livePosPrice = liveQuotesMap[pos.symbol]?.price ?? pos.current_price;
                      const liveStopDistPct = livePosPrice > 0 ? ((livePosPrice - stopP) / livePosPrice) * 100 : (pos.stop_distance_pct ?? 99);
                      const nearStop = liveStopDistPct <= 2.5;
                      return (
                        <tr key={pos.symbol}>
                          <td>
                            <Link href={`/stocks/${pos.symbol}`} className="mono font-bold text-brand-ink hover:underline">
                              {pos.symbol}
                            </Link>
                            <span className="ms-2 text-xs text-faint">{pos.name}</span>
                            <div className="text-[11px] text-faint">進場 {pos.entry_date} · 第 {pos.hold_days} 天</div>
                          </td>
                          <td className="is-num">{pos.shares.toLocaleString()}</td>
                          <td className="is-num">{fmtPx(pos.entry_price)}</td>
                          <td className="is-num font-semibold">{fmtPx(livePosPrice)}</td>
                          <td className="is-num">
                            <span className={cn('pill', (pos.unrealized_pct ?? 0) >= 0 ? 'is-up' : 'is-down')}>
                              {(pos.unrealized_pct ?? 0) >= 0 ? '+' : ''}{(pos.unrealized_pct ?? 0).toFixed(2)}%
                            </span>
                            <div className="text-[11px] text-faint">
                              累積 {fmtSignedMoney(pos.unrealized_pnl ?? 0)}
                            </div>
                            {pos.today_pnl != null && (
                              <div className={cn('mono text-[10.5px]', pos.today_pnl >= 0 ? 'text-up' : 'text-down')}>
                                今日 {fmtSignedMoney(pos.today_pnl)} ({(pos.today_return_pct ?? 0) >= 0 ? '+' : ''}{(pos.today_return_pct ?? 0).toFixed(2)}%)
                              </div>
                            )}
                          </td>
                          <td className="is-num">
                            <span className={cn('mono font-bold', nearStop ? 'text-down' : 'text-warn')}>
                              收盤 &lt; {stopP.toFixed(2)}
                            </span>
                            <div className={cn('text-[11px]', nearStop ? 'font-semibold text-down' : 'text-faint')}>
                              緩衝 {liveStopDistPct.toFixed(2)}% {nearStop ? '⚠ 逼近停損' : ''}
                            </div>
                            <div className="mono text-[11px] text-down/90">盤中緊急 ≤ {catStopP.toFixed(2)}</div>
                          </td>
                          <td className="is-num">
                            <span className="mono text-xs font-semibold text-up">
                              {targetP > 0 ? `固定停利 ≥ ${targetP.toFixed(2)}` : `追蹤停利 (高點-${pos.today_trail_mult ?? 2.2}ATR)`}
                            </span>
                            <div className="text-[11px] text-faint">保本觸發 ≥ {ratchetP.toFixed(2)}</div>
                          </td>
                        <td>
                          <div className="flex items-center gap-1.5">
                            <input
                              type="number"
                              step="0.5"
                              value={stopDrafts[pos.symbol] ?? String(pos.trail_stop)}
                              onChange={(e) => setStopDrafts((prev) => ({ ...prev, [pos.symbol]: e.target.value }))}
                              className="h-7 w-20 rounded-[6px] border border-line bg-canvas px-2 num text-xs text-foreground"
                            />
                            <button
                              type="button"
                              onClick={() => void handleAdjustStop(pos.symbol)}
                              disabled={busy}
                              className="btn btn-ghost h-7 px-2 text-xs"
                              title="套用新停損價"
                            >
                              <Sliders className="size-3" /> 調停損
                            </button>
                            <button
                              type="button"
                              onClick={() => void loadSymbolChart(pos.symbol, true)}
                              className={cn('btn btn-ghost h-7 px-2 text-xs', chartSymbol === pos.symbol && 'text-brand-ink')}
                            >
                              <CandlestickChart className="size-3" /> 線圖
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleClosePosition(pos.symbol)}
                              disabled={busy}
                              className="btn btn-ghost h-7 px-2 text-xs text-down"
                            >
                              平倉
                            </button>
                          </div>
                        </td>
                      </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>

          {/* Interactive Live Stock Price & Horizontal Stop/Target Chart */}
          {monitorTabs.length > 0 && (
            <div ref={chartSectionRef}>
              <Panel
                title={`即時股價 K 線、結構診斷與停損 / 停利線監控：${chartSymbol ?? ''} ${chartStockName}`}
                sub="白色實線 = 即時現價 · 橘/紅虛線 = 收盤停損與盤中 -3ATR 緊急止血 · 黃色點線 = 保本啟動價 · 藍/綠線 = 買進/停利線"
                action={(
                  <div className="flex flex-wrap items-center gap-2">
                    <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
                      <input
                        type="checkbox"
                        checked={livePoll}
                        onChange={(e) => setLivePoll(e.target.checked)}
                        className="size-3.5 accent-brand"
                      />
                      15 秒自動更新現價
                    </label>
                    {chartSymbol && (
                      <button
                        type="button"
                        onClick={() => void loadSymbolChart(chartSymbol, false)}
                        disabled={chartLoading}
                        className="btn btn-ghost h-8 px-2.5 text-xs"
                      >
                        <RefreshCw className={cn('size-3.5', chartLoading && 'animate-spin')} /> 刷新線圖
                      </button>
                    )}
                  </div>
                )}
              >
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap gap-1.5">
                    {monitorTabs.map((item) => (
                      <button
                        key={item.symbol}
                        type="button"
                        onClick={() => void loadSymbolChart(item.symbol, false)}
                        className={cn(
                          'pill cursor-pointer',
                          chartSymbol === item.symbol ? 'is-brand' : 'hover:bg-hover',
                        )}
                      >
                        <span className="mono font-bold">{item.symbol}</span> {item.name}
                        <span className="text-[10px] opacity-75">
                          ({item.kind === 'pos' ? '持倉中' : item.kind === 'watch' ? '明日預排' : '推薦觀察'})
                        </span>
                      </button>
                    ))}
                  </div>
                  {liveChartPrice != null && (
                    <div className="flex items-center gap-2 text-xs">
                      <span className="pill is-brand mono font-bold">
                        即時現價：{isUs ? `$${liveChartPrice.toFixed(2)}` : `${liveChartPrice.toFixed(2)} 元`}
                      </span>
                      {chartAnalysis?.live_quote?.change_pct != null && (
                        <span className={cn('pill', chartAnalysis.live_quote.change_pct >= 0 ? 'is-up' : 'is-down')}>
                          {chartAnalysis.live_quote.change_pct >= 0 ? '+' : ''}
                          {chartAnalysis.live_quote.change_pct.toFixed(2)}%
                        </span>
                      )}
                    </div>
                  )}
                </div>

                {chartSymbol && chartAnalysis?.entry_diagnostic && (
                  <div className="mb-3">
                    <StockEntryDiagnosticCard
                      symbol={chartSymbol}
                      name={chartStockName}
                      diagnostic={chartAnalysis.entry_diagnostic}
                      market={market}
                    />
                  </div>
                )}

                {activePriceLines.length > 0 && (
                  <div className="mb-3 flex flex-wrap gap-2 text-xs">
                    {activePriceLines.map((pl) => (
                      <span
                        key={pl.title}
                        className="inline-flex items-center gap-1.5 rounded-full border border-line bg-canvas px-2.5 py-0.5 mono"
                      >
                        <span className="size-2 rounded-full" style={{ backgroundColor: pl.color }} />
                        {pl.title}
                      </span>
                    ))}
                  </div>
                )}

                {chartLoading && !chartAnalysis ? (
                  <div className="p-10 text-center text-sm text-faint">載入即時股價與停損停利線圖中...</div>
                ) : chartAnalysis && chartAnalysis.candles.length > 0 ? (
                  <TwCandlestickChart
                    candles={chartAnalysis.candles}
                    markers={chartAnalysis.markers}
                    stopLine={activePos ? [] : chartAnalysis.stop_line}
                    priceLines={activePriceLines}
                    height={430}
                  />
                ) : (
                  <div className="p-8 text-center text-sm text-faint">暫無 {chartSymbol} K 線資料。</div>
                )}
              </Panel>
            </div>
          )}

          {equityChartData.length > 1 && (
            <Panel title={`10 日實戰淨值曲線（${isUs ? '美元 USD' : '新台幣'}）`} sub="每日追蹤真實報價與進出損益">
              <TwEquityChart data={equityChartData} height={260} />
            </Panel>
          )}

          <div className="grid gap-3">
            {/* Daily Observation Table */}
            <Panel title="每日觀察漲幅紀錄表（10 天驗收追蹤）" sub="每天記錄總淨值、單日漲跌、累積報酬，以及各檔股票買入成本與即時現價">
              {state.daily_snapshots.length === 0 ? (
                <p className="py-6 text-center text-sm text-faint">尚無每日紀錄。</p>
              ) : (
                <div className="max-h-[360px] overflow-auto">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>天數</th>
                        <th>日期</th>
                        <th className="is-num">總淨值 ({unitLabel})</th>
                        <th className="is-num">當日漲跌</th>
                        <th className="is-num">累積報酬</th>
                        <th>買入價 / 現價明細</th>
                        <th className="is-num">大盤廣度</th>
                      </tr>
                    </thead>
                    <tbody>
                      {state.daily_snapshots.map((d, idx) => {
                        const isLatestDay = idx === state.daily_snapshots.length - 1;
                        const holdings =
                          d.holdings && d.holdings.length > 0
                            ? d.holdings
                            : isLatestDay && state.positions.length > 0
                              ? state.positions.map((pos) => ({
                                  symbol: pos.symbol,
                                  name: pos.name,
                                  shares: pos.shares,
                                  entry_price: pos.entry_price,
                                  current_price: pos.current_price,
                                  return_pct: pos.unrealized_pct ?? 0,
                                }))
                              : [];
                        const closedTrades =
                          d.closed_trades && d.closed_trades.length > 0
                            ? d.closed_trades
                            : state.trades
                                .filter((t) => t.exit_date === d.date)
                                .map((t) => ({
                                  symbol: t.symbol,
                                  name: t.name,
                                  shares: t.shares,
                                  entry_price: t.entry_price,
                                  exit_price: t.exit_price,
                                  return_pct: t.return_pct,
                                  exit_reason: t.exit_reason,
                                }));

                        return (
                          <tr key={d.date}>
                            <td className="mono">第 {idx + 1} 天</td>
                            <td className="mono">{d.date}</td>
                            <td className="is-num">{d.equity.toLocaleString()}</td>
                            <td className="is-num">
                              <span className={cn('pill', d.daily_return_pct >= 0 ? 'is-up' : 'is-down')}>
                                {d.daily_return_pct >= 0 ? '+' : ''}{d.daily_return_pct.toFixed(2)}%
                              </span>
                            </td>
                            <td className="is-num">
                              <span className={cn('pill', d.cum_return_pct >= 0 ? 'is-up' : 'is-down')}>
                                {d.cum_return_pct >= 0 ? '+' : ''}{d.cum_return_pct.toFixed(2)}%
                              </span>
                            </td>
                            <td>
                              {holdings.length === 0 && closedTrades.length === 0 ? (
                                isLatestDay && (plan?.buy_watchlist?.length ?? 0) > 0 ? (
                                  <div className="flex flex-col gap-1">
                                    {plan!.buy_watchlist.map((w) => {
                                      const liveCur = liveQuotesMap[w.symbol]?.price ?? w.signal_close;
                                      return (
                                        <div key={w.symbol} className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs text-faint">
                                          <span className="pill">待買進</span>
                                          <Link href={`/stocks/${w.symbol}`} className="mono font-bold text-brand-ink hover:underline">
                                            {w.symbol}
                                          </Link>
                                          <span>
                                            {w.name}（明日 ≤ {fmtPx(w.max_entry_price)} 買 {w.planned_shares} 股 · 現價{' '}
                                            <span className="mono font-semibold text-foreground">{fmtPx(liveCur)}</span>）
                                          </span>
                                        </div>
                                      );
                                    })}
                                  </div>
                                ) : (
                                  <span className="text-xs text-faint">空手持有現金</span>
                                )
                              ) : (
                                <div className="flex flex-col gap-1">
                                  {holdings.map((h) => {
                                    const curPx = isLatestDay
                                      ? (liveQuotesMap[h.symbol]?.price ?? h.current_price)
                                      : h.current_price;
                                    const retPct =
                                      isLatestDay && liveQuotesMap[h.symbol]?.price != null && h.entry_price > 0
                                        ? ((curPx / h.entry_price - 1) * 100)
                                        : h.return_pct;
                                    return (
                                      <div key={h.symbol} className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs">
                                        <Link href={`/stocks/${h.symbol}`} className="mono font-bold text-brand-ink hover:underline">
                                          {h.symbol}
                                        </Link>
                                        <span className="text-faint">{h.name} ({h.shares}股)</span>
                                        <span className="mono">買入 {fmtPx(h.entry_price)}</span>
                                        <span className="text-faint">→</span>
                                        <span className="mono font-semibold text-foreground">現價 {fmtPx(curPx)}</span>
                                        <span className={cn('pill', retPct >= 0 ? 'is-up' : 'is-down')}>
                                          {retPct >= 0 ? '+' : ''}{retPct.toFixed(2)}%
                                        </span>
                                      </div>
                                    );
                                  })}
                                  {closedTrades.map((t, ti) => (
                                    <div key={`${t.symbol}-${ti}`} className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs">
                                      <span className="pill">已平倉</span>
                                      <Link href={`/stocks/${t.symbol}`} className="mono font-bold text-brand-ink hover:underline">
                                        {t.symbol}
                                      </Link>
                                      <span className="text-faint">{t.name} ({t.shares}股)</span>
                                      <span className="mono">買入 {fmtPx(t.entry_price)}</span>
                                      <span className="text-faint">→</span>
                                      <span className="mono font-semibold text-foreground">賣出 {fmtPx(t.exit_price)}</span>
                                      <span className={cn('pill', t.return_pct >= 0 ? 'is-up' : 'is-down')}>
                                        {t.return_pct >= 0 ? '+' : ''}{t.return_pct.toFixed(2)}%
                                      </span>
                                    </div>
                                  ))}
                                </div>
                              )}
                            </td>
                            <td className="is-num">{d.breadth_pct ?? '—'}%</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>

            {/* Realized Trades */}
            <Panel title="模擬已平倉成交明細" sub={isUs ? '已扣除雙邊滑價 10bps（零證交稅）' : '均已扣除手續費、0.3% 證交稅與滑價'}>
              {state.trades.length === 0 ? (
                <p className="py-6 text-center text-sm text-faint">目前尚無已平倉交易。</p>
              ) : (
                <div className="max-h-[320px] overflow-auto">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>代號</th>
                        <th>進出日期</th>
                        <th className="is-num">淨損益 ({unitLabel})</th>
                        <th className="is-num">報酬率</th>
                        <th>出場原因</th>
                      </tr>
                    </thead>
                    <tbody>
                      {state.trades.slice().reverse().map((tr, i) => (
                        <tr key={`${tr.symbol}-${tr.exit_date}-${i}`}>
                          <td className="mono font-bold">{tr.symbol} <span className="text-xs font-normal text-faint">{tr.name}</span></td>
                          <td className="mono text-xs">{tr.entry_date} → {tr.exit_date}</td>
                          <td className={cn('is-num font-semibold', tr.net_pnl >= 0 ? 'text-up' : 'text-down')}>
                            {tr.net_pnl >= 0 ? '+' : ''}{tr.net_pnl.toLocaleString()}
                          </td>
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

          {/* Post-Close AI Loss & Missed-Gainer Auto-Review Panel */}
          <Panel
            title="盤後虧損 / 漏抓大漲股 AI 自動診斷暨驗證門檻"
            sub="當日收盤虧損或未抓到漲幅 ≥ 5% 標的時自動呼叫 Antigravity AI 分析原因；調整候補必須重跑 IS/YTD 驗證嚴格優於原版才准導入"
            action={(
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={handleToggleAiAuto}
                  disabled={busy}
                  className={cn(
                    'pill cursor-pointer border border-line px-3 py-1 text-xs',
                    (state.auto_ai_review_enabled ?? true) ? 'is-up' : 'text-faint',
                  )}
                >
                  <Bot className="size-3.5" />
                  {(state.auto_ai_review_enabled ?? true) ? '收盤後自動呼叫 AI：開啟' : '收盤後自動呼叫 AI：暫停'}
                </button>
                <button type="button" onClick={handleTriggerAiNow} disabled={busy} className="btn btn-ghost h-8 px-2.5 text-xs">
                  <Bot className="size-3.5" /> 立即呼叫 AI 診斷今日
                </button>
              </div>
            )}
          >
            {!state.ai_reviews || state.ai_reviews.length === 0 ? (
              <p className="py-4 text-center text-sm text-faint">
                尚未有盤後 AI 檢討紀錄（當日收盤虧損或漏抓 ≥5% 大漲股時會自動觸發，也可點擊右上方按鈕立即掃描）。
              </p>
            ) : (
              <div className="flex flex-col gap-3">
                {state.ai_reviews.slice().reverse().map((rev) => (
                  <div key={rev.review_key} className="rounded-[10px] border border-line bg-canvas p-3 text-sm">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="mono font-bold text-brand-ink">
                        基準日 {rev.close_date} · {rev.timestamp}
                      </span>
                      <span
                        className={cn(
                          'pill',
                          rev.verdict === 'ANALYZED_PROMOTED'
                            ? 'is-up'
                            : rev.verdict === 'PENDING_AI_VALIDATION'
                              ? 'is-brand'
                              : 'text-faint',
                        )}
                      >
                        {rev.verdict}
                      </span>
                    </div>
                    {rev.trigger_reasons.length > 0 && (
                      <p className="mt-1 text-xs font-semibold text-warn">
                        觸發原因：{rev.trigger_reasons.join(' ｜ ')}
                      </p>
                    )}
                    <p className="mt-1 text-xs text-foreground">{rev.summary}</p>
                    {rev.missed_gainers && rev.missed_gainers.length > 0 && (
                      <div className="mt-2 overflow-x-auto">
                        <table className="data-table">
                          <thead>
                            <tr>
                              <th>漏抓大漲股 (≥5%)</th>
                              <th className="is-num">當日漲幅</th>
                              <th className="is-num">前收 → 今收</th>
                              <th>為何原策略沒抓到</th>
                            </tr>
                          </thead>
                          <tbody>
                            {rev.missed_gainers.map((g) => (
                              <tr key={g.symbol}>
                                <td className="mono font-bold">
                                  {g.symbol} <span className="font-normal text-faint">{g.name}</span>
                                </td>
                                <td className="is-num">
                                  <span className="pill is-up">+{g.gain_pct.toFixed(2)}%</span>
                                </td>
                                <td className="is-num mono text-xs">
                                  {fmtPx(g.prev_close)} → {fmtPx(g.close)}
                                </td>
                                <td className="text-xs text-faint">{g.reasons.join('；')}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Panel>

          {/* Autonomous Self-Optimization Journal */}
          <Panel
            title="策略自我診斷與動態調整日誌（同步寫入 LLM Wiki）"
            sub="每日自動檢視市場廣度、資金利用率與停損表現，動態提出調整建議"
          >
            {state.optimization_log.length === 0 ? (
              <p className="py-4 text-center text-sm text-faint">尚未產生診斷日誌。</p>
            ) : (
              <ul className="flex flex-col gap-2">
                {state.optimization_log.slice().reverse().map((log, i) => (
                  <li key={`${log.timestamp}-${i}`} className="rounded-[10px] border border-line bg-canvas p-3 text-sm">
                    <div className="flex items-center justify-between text-xs text-faint">
                      <span className="mono font-bold text-brand-ink">第 {log.day_no} 天 · {log.timestamp}</span>
                      <span>廣度 {log.breadth_pct}% · 累積 {log.cum_return_pct >= 0 ? '+' : ''}{log.cum_return_pct}%</span>
                    </div>
                    <p className="mt-1 text-foreground">{log.diagnosis}</p>
                    <p className="mt-0.5 text-xs text-brand-ink">建議動作：{log.recommendation}</p>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </>
      ) : null}
    </>
  );
}
