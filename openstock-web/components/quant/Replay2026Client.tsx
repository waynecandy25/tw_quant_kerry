'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import {
  Activity,
  ArrowDownRight,
  ArrowUpRight,
  Calendar,
  CandlestickChart,
  RefreshCw,
  ShieldAlert,
  TrendingUp,
  Zap,
} from 'lucide-react';
import Panel from '@/components/Panel';
import TwCandlestickChart from '@/components/quant/TwCandlestickChart';
import { useMarketScope } from '@/components/quant/MarketScopeProvider';
import { type Replay2026Result, fetchReplay2026, formatExitReasonZh } from '@/lib/tw-quant';
import { cn } from '@/lib/utils';

type ChartFilter = 'all' | 'win' | 'loss';
type TimelineKindFilter = 'all' | 'buy' | 'sell' | 'regime';
type StrategyMode = 'tri_engine' | 'dual_engine' | 'wave_compound' | 'defensive_short';

interface TimelineAction {
  id: string;
  date: string;
  kind: 'buy' | 'sell' | 'regime';
  symbol?: string;
  name?: string;
  sector?: string;
  sleeve?: string;
  price?: number;
  entryPrice?: number;
  shares?: number;
  holdDays?: number;
  returnPct?: number;
  netPnl?: number;
  exitReason?: string;
  outcomeHint?: string;
  outcomePositive?: boolean;
  regimeMessage?: string;
  regimeTone?: 'up' | 'down';
}

interface TimelineDayGroup {
  date: string;
  month: number;
  equity: number | null;
  cumReturnPct: number | null;
  exposurePct: number | null;
  breadthPct: number | null;
  actions: TimelineAction[];
  heldAfterClose: Array<{ symbol: string; name: string }>;
}

export default function Replay2026Client() {
  const { market } = useMarketScope();
  const isUs = market === 'us';
  const unitLabel = isUs ? 'USD' : '元';
  const fmtPx = useCallback((v: number) => (isUs ? `$${v.toFixed(2)}` : `${v.toFixed(2)} 元`), [isUs]);

  const [capitalInput, setCapitalInput] = useState(isUs ? 10_000 : 100_000);
  const [oddLotInput, setOddLotInput] = useState(true);
  const [strategyMode, setStrategyMode] = useState<StrategyMode>(isUs ? 'wave_compound' : 'tri_engine');
  const [startMonth, setStartMonth] = useState<number>(1);
  const [filterMode, setFilterMode] = useState<ChartFilter>('all');
  const [timelineMonth, setTimelineMonth] = useState<number | 'all'>('all');
  const [timelineKind, setTimelineKind] = useState<TimelineKindFilter>('all');
  const [highlightedSymbol, setHighlightedSymbol] = useState<string | null>(null);
  const [data, setData] = useState<Replay2026Result | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const maxMonth = useMemo(() => {
    const now = new Date();
    return now.getFullYear() > 2026 ? 12 : Math.max(1, Math.min(12, now.getMonth() + 1));
  }, []);
  const startDateStr = `2026-${String(startMonth).padStart(2, '0')}-01`;

  const runReplay = useCallback(async (cap: number, odd: boolean, mode: StrategyMode, mkt = market, month = startMonth) => {
    setLoading(true);
    setError(null);
    setTimelineMonth('all');
    const sDate = `2026-${String(month).padStart(2, '0')}-01`;
    try {
      const res = await fetchReplay2026({ initial_capital: cap, odd_lot: odd, start_date: sDate, mode, market: mkt });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : '讀取 2026 因果回放失敗');
    } finally {
      setLoading(false);
    }
  }, [market, startMonth]);

  const latestCfgRef = useRef({ strategyMode, startMonth, runReplay });
  latestCfgRef.current = { strategyMode, startMonth, runReplay };

  useEffect(() => {
    const defaultCap = isUs ? 10_000 : 100_000;
    const defaultMode: StrategyMode = isUs ? 'wave_compound' : 'tri_engine';
    setCapitalInput(defaultCap);
    setStrategyMode(defaultMode);
    setData(null);
    const { startMonth: mo, runReplay: fn } = latestCfgRef.current;
    void fn(defaultCap, true, defaultMode, market, mo);
  }, [isUs, market]);

  // Build chronological play-by-play timeline from startMonth -> endDate
  const timelineGroups = useMemo<TimelineDayGroup[]>(() => {
    if (!data) return [];
    const eqByDate = new Map(data.equity_curve.map((pt) => [pt.time, pt]));
    const initCap = data.metrics.initial_capital || 1;
    const actionsByDate = new Map<string, TimelineAction[]>();

    const pushAction = (date: string, act: TimelineAction) => {
      const list = actionsByDate.get(date);
      if (list) list.push(act);
      else actionsByDate.set(date, [act]);
    };

    // 1. Trade buy & sell events (exact chronological order)
    data.trades.forEach((tr, idx) => {
      pushAction(tr.entry_date, {
        id: `buy-${tr.symbol}-${tr.entry_date}-${idx}`,
        date: tr.entry_date,
        kind: 'buy',
        symbol: tr.symbol,
        name: tr.name,
        sector: tr.sector,
        sleeve: tr.sleeve,
        price: tr.entry_price,
        shares: tr.shares,
        outcomeHint: `${tr.exit_date.slice(5)} 出場 ${tr.return_pct >= 0 ? '+' : ''}${tr.return_pct.toFixed(1)}%（抱 ${tr.hold_days} 天）`,
        outcomePositive: tr.return_pct >= 0,
      });
      pushAction(tr.exit_date, {
        id: `sell-${tr.symbol}-${tr.exit_date}-${idx}`,
        date: tr.exit_date,
        kind: 'sell',
        symbol: tr.symbol,
        name: tr.name,
        sector: tr.sector,
        sleeve: tr.sleeve,
        entryPrice: tr.entry_price,
        price: tr.exit_price,
        shares: tr.shares,
        holdDays: tr.hold_days,
        returnPct: tr.return_pct,
        netPnl: tr.net_pnl,
        exitReason: tr.exit_reason,
      });
    });

    // 2. Currently still-open positions at end of replay
    (data.open_positions ?? []).forEach((op, idx) => {
      const retPct = op.entry_price > 0 ? ((op.last_price / op.entry_price) - 1) * 100 : 0;
      pushAction(op.entry_date, {
        id: `open-${op.symbol}-${op.entry_date}-${idx}`,
        date: op.entry_date,
        kind: 'buy',
        symbol: op.symbol,
        name: op.name,
        price: op.entry_price,
        shares: op.shares,
        outcomeHint: `至今持有中（現價 ${op.last_price.toFixed(2)}，${retPct >= 0 ? '+' : ''}${retPct.toFixed(1)}%）`,
        outcomePositive: retPct >= 0,
      });
    });

    // 3. Market breadth 40% regime shift events (explains why strategy goes to cash / resumes)
    let prevBelow40: boolean | null = null;
    for (const pt of data.equity_curve) {
      const isBelow40 = pt.breadth_pct < 40;
      if (prevBelow40 === null) {
        if (isBelow40) {
          pushAction(pt.time, {
            id: `regime-init-${pt.time}`,
            date: pt.time,
            kind: 'regime',
            regimeTone: 'down',
            regimeMessage: `入場初期大盤廣度僅 ${pt.breadth_pct.toFixed(1)}%（< 40%）：系統啟動紅燈防禦，暫時空手觀望不開新多單`,
          });
        }
      } else if (isBelow40 !== prevBelow40) {
        pushAction(pt.time, {
          id: `regime-${pt.time}`,
          date: pt.time,
          kind: 'regime',
          regimeTone: isBelow40 ? 'down' : 'up',
          regimeMessage: isBelow40
            ? `大盤廣度跌破 40%（降至 ${pt.breadth_pct.toFixed(1)}%）：啟動紅燈防禦鎖定，暫停新開多單、保留現金避開下跌段`
            : `大盤廣度重返 40% 以上（回升至 ${pt.breadth_pct.toFixed(1)}%）：解除紅燈鎖定，恢復選股與開盤進場`,
        });
      }
      prevBelow40 = isBelow40;
    }

    // Helper: compute which stocks are held right after close on `dt`
    const allIntervals = [
      ...data.trades.map((t) => ({ symbol: t.symbol, name: t.name, start: t.entry_date, end: t.exit_date })),
      ...(data.open_positions ?? []).map((o) => ({ symbol: o.symbol, name: o.name, start: o.entry_date, end: '9999-12-31' })),
    ];

    const dates = Array.from(actionsByDate.keys()).sort();
    const orderWeight: Record<TimelineAction['kind'], number> = { sell: 0, buy: 1, regime: 2 };

    return dates.map((dt) => {
      const pt = eqByDate.get(dt);
      const acts = (actionsByDate.get(dt) ?? []).slice().sort((a, b) => orderWeight[a.kind] - orderWeight[b.kind]);
      const heldMap = new Map<string, string>();
      for (const iv of allIntervals) {
        // Bought on or before dt, and NOT yet exited on or before dt
        if (iv.start <= dt && iv.end > dt) {
          heldMap.set(iv.symbol, iv.name);
        }
      }
      const heldAfterClose = Array.from(heldMap.entries()).map(([symbol, name]) => ({ symbol, name }));
      return {
        date: dt,
        month: Number(dt.slice(5, 7)),
        equity: pt ? pt.equity : null,
        cumReturnPct: pt ? ((pt.equity / initCap) - 1) * 100 : null,
        exposurePct: pt ? pt.exposure_pct : null,
        breadthPct: pt ? pt.breadth_pct : null,
        actions: acts,
        heldAfterClose,
      };
    });
  }, [data]);

  // Monthly summary badges for quick navigation
  const monthSummaries = useMemo(() => {
    const map = new Map<number, { month: number; buys: number; sells: number; pnl: number; hadRedLight: boolean }>();
    for (const g of timelineGroups) {
      const cur = map.get(g.month) ?? { month: g.month, buys: 0, sells: 0, pnl: 0, hadRedLight: false };
      for (const a of g.actions) {
        if (a.kind === 'buy') cur.buys += 1;
        if (a.kind === 'sell') {
          cur.sells += 1;
          cur.pnl += a.netPnl ?? 0;
        }
        if (a.kind === 'regime' && a.regimeTone === 'down') cur.hadRedLight = true;
      }
      if ((g.breadthPct ?? 100) < 40) cur.hadRedLight = true;
      map.set(g.month, cur);
    }
    return Array.from(map.values()).sort((a, b) => a.month - b.month);
  }, [timelineGroups]);

  const visibleTimeline = useMemo(() => {
    return timelineGroups
      .filter((g) => timelineMonth === 'all' || g.month === timelineMonth)
      .map((g) => ({
        ...g,
        actions: timelineKind === 'all' ? g.actions : g.actions.filter((a) => a.kind === timelineKind),
      }))
      .filter((g) => g.actions.length > 0);
  }, [timelineGroups, timelineKind, timelineMonth]);

  const jumpToStockChart = (sym: string) => {
    setFilterMode('all');
    setHighlightedSymbol(sym);
    setTimeout(() => {
      const el = document.getElementById(`chart-${sym}`);
      el?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, 60);
    setTimeout(() => setHighlightedSymbol((prev) => (prev === sym ? null : prev)), 2500);
  };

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
          <p className="kicker mb-1.5">{startDateStr} ~ 至今 · {isUs ? '🇺🇸 美股' : '🇹🇼 台股'}嚴格因果 T+1 模擬（絕不使用起買日之後的未來資訊）</p>
          <h1 className="text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
            2026 年 {startMonth} 月起 {isUs ? '美股' : '台股'}操盤時間軸回放
          </h1>
          <p className="mt-1.5 max-w-3xl text-sm text-muted-foreground">
            {strategyMode === 'tri_engine'
              ? '目前啟用【🏆 台股雙主引擎 1x TW-2E3（50% 中線ATR≥2.5% 3倉 + 50% B5起爆+^SOX傳導 3倉・共6倉・嚴格現股1x）】：9關審計全過（7年 +1946.0% / 54.5% CAGR / Sh 1.75 / MDD -29.9% / OOS +489.6% / DSR 97.8%）。'
              : strategyMode === 'dual_engine'
                ? isUs
                  ? '目前啟用【美股零融資雙引擎（75% 波段A1 + 25% 52W高點保護動能・禁止放空）】：7年嚴格因果 37.1% CAGR・Sharpe 1.34・MDD -20.7%・OOS +208.7%。'
                  : '目前啟用【台股雙引擎 1x（50% 波段C0 + 50% 中線防接刀 Bias60≤45%・現股1x）】：7年嚴格因果 +1313.8%（46.4% CAGR・Sharpe 1.54・MDD -33.0%・7年零負年・OOS +237.0%）。'
                : strategyMode === 'wave_compound'
                  ? isUs
                    ? '目前啟用【🔥 美股波段複利 US-X2（ATR≥1.8% + 贏家120d + 趨勢宏觀停泊 TQQQ 65%・嚴格零融資）】：QQQ≥EMA50 且 VIX/VIX3M<1.05 時自動將65%閒置現金停泊 TQQQ，三母池9關全過（US-200 +1522.5% / 49.4% CAGR / Sh 1.39 / MDD -23.6% / Cal 2.10）。'
                    : '目前啟用【台股單引擎波段複利模式 C0 + EMA20 護城河】：PIT Top-100 + 熱門族群 PR≥65% + 投信買超，滾動動態 ATR 追蹤且站上 EMA20 續抱（7年 35.4% CAGR・MDD -46.7%）。'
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
                void runReplay(capitalInput, oddLotInput, next, market, startMonth);
              }}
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
              <option value="defensive_short">防禦高勝率短打模式 V0（5倉 Inv-ATR）</option>
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className="kicker">起始入場月份</span>
            <select
              value={startMonth}
              onChange={(e) => {
                const nextM = Number(e.target.value);
                setStartMonth(nextM);
                void runReplay(capitalInput, oddLotInput, strategyMode, market, nextM);
              }}
              className="h-9 rounded-[9px] border border-line bg-canvas px-3 text-[13px] text-foreground outline-none focus:border-brand"
            >
              {Array.from({ length: maxMonth }, (_, i) => i + 1).map((mo) => (
                <option key={mo} value={mo}>
                  2026 年 {mo} 月起 ({`${mo}`.padStart(2, '0')}/01)
                </option>
              ))}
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
            onClick={() => runReplay(capitalInput, oddLotInput, strategyMode, market, startMonth)}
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
        <div className="card p-10 text-center text-sm text-faint">正在依 2026 年逐日行情因果回放每一筆交易與時間軸...</div>
      ) : data && m ? (
        <>
          <section className="hatch">
            <div className="section-head">
              <div>
                <h2 className="section-title">
                  {m.start_date} ~ {m.end_date} 操盤總結（{isUs ? '美股 1 股起買' : m.odd_lot ? '零股精準控倉' : '僅整張 1000 股'}）
                </h2>
                <p className="section-sub">
                  {!isUs && `對照組（${alt?.odd_lot ? '開零股' : '不開零股'}）：期間成交 ${alt?.total_trades ?? 0} 筆 · 期末 ${alt?.final_equity.toLocaleString() ?? '—'} ${unitLabel} ｜ `}
                  {altStrat && `另一模式（${isUs ? (strategyMode === 'wave_compound' ? '零融資雙引擎' : '純短波段 A1') : (strategyMode === 'tri_engine' ? '台股雙引擎 1x' : '台股三引擎 1x')}）：期末 ${altStrat.final_equity.toLocaleString()} ${unitLabel} (${altStrat.total_return_pct >= 0 ? '+' : ''}${altStrat.total_return_pct.toFixed(1)}% · MDD ${altStrat.max_drawdown_pct.toFixed(1)}%)`}
                </p>
              </div>
              <span className={cn('pill', m.win_rate_pct >= 50 ? 'is-up' : 'is-warn')}>
                {data.stock_charts.length} 檔標的 · 共 {m.total_trades} 筆平倉{(m.open_count ?? 0) > 0 ? ` · 持倉中 ${m.open_count} 檔` : ''}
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
                <div className="bento-foot">大盤廣度 &lt; 40% 自動空手避險</div>
              </div>
            </div>
          </section>

          {/* Chronological Play-by-Play Strategy Action Timeline (Replaces Equity Curve) */}
          <Panel
            title={`📅 策略操盤時間軸（2026 年 ${startMonth} 月起，逐日還原每個買賣與控倉決策）`}
            sub="依時間先後順序拆解策略每天在做什麼：先賣出出場、再開盤買進新標的，並同步顯示當時的大盤紅綠燈、淨值進度與收盤後持倉名單"
            action={(
              <div className="flex flex-wrap gap-1.5">
                {([
                  ['all', '全部動作'],
                  ['buy', '只看買進'],
                  ['sell', '只看賣出'],
                  ['regime', '紅綠燈切換'],
                ] as const).map(([k, lbl]) => (
                  <button
                    key={k}
                    type="button"
                    onClick={() => setTimelineKind(k)}
                    className={cn('pill cursor-pointer', timelineKind === k ? 'is-brand' : 'hover:bg-hover')}
                  >
                    {lbl}
                  </button>
                ))}
              </div>
            )}
          >
            {/* Monthly Quick-Jump Strip */}
            {monthSummaries.length > 0 && (
              <div className="mb-4 flex flex-wrap items-center gap-1.5 rounded-[10px] border border-line bg-canvas/80 p-2.5 text-xs">
                <span className="me-1 inline-flex items-center gap-1 font-semibold text-muted-foreground">
                  <Calendar className="size-3.5" /> 月份篩選：
                </span>
                <button
                  type="button"
                  onClick={() => setTimelineMonth('all')}
                  className={cn('pill cursor-pointer', timelineMonth === 'all' ? 'is-brand font-bold' : 'hover:bg-hover')}
                >
                  全部（{timelineGroups.length} 個操作日）
                </button>
                {monthSummaries.map((ms) => (
                  <button
                    key={ms.month}
                    type="button"
                    onClick={() => setTimelineMonth(ms.month)}
                    className={cn(
                      'pill cursor-pointer',
                      timelineMonth === ms.month ? 'is-brand font-bold' : 'hover:bg-hover',
                    )}
                  >
                    <span>{ms.month} 月</span>
                    <span className="opacity-75">買{ms.buys}/賣{ms.sells}</span>
                    {ms.sells > 0 && (
                      <span className={cn('mono font-semibold', ms.pnl >= 0 ? 'text-up' : 'text-down')}>
                        {ms.pnl >= 0 ? '+' : ''}{ms.pnl.toLocaleString()}
                      </span>
                    )}
                    {ms.hadRedLight && <span title="該月曾觸發大盤廣度<40%紅燈防禦">🔴</span>}
                  </button>
                ))}
              </div>
            )}

            {visibleTimeline.length === 0 ? (
              <p className="py-8 text-center text-sm text-faint">此篩選條件下沒有操盤紀錄。</p>
            ) : (
              <div className="relative flex flex-col gap-4 border-l-2 border-line/80 pl-4 sm:pl-6">
                {visibleTimeline.map((day) => {
                  const brd = day.breadthPct ?? 50;
                  const lightLabel =
                    brd >= 55 ? `🟢 綠燈 ${brd.toFixed(0)}%` : brd >= 40 ? `🟡 黃燈 ${brd.toFixed(0)}%` : `🔴 紅燈避險 ${brd.toFixed(0)}%`;
                  const lightClass = brd >= 55 ? 'is-up' : brd >= 40 ? 'is-warn' : 'is-down';
                  return (
                    <div key={day.date} className="relative rounded-[12px] border border-line bg-canvas/90 p-3.5">
                      {/* Timeline dot */}
                      <span
                        className="absolute -left-[23px] top-4 size-3 rounded-full border-2 border-background sm:-left-[31px]"
                        style={{
                          backgroundColor: brd >= 55 ? '#22c55e' : brd >= 40 ? '#f59e0b' : '#ef4444',
                        }}
                      />

                      {/* Date Header + Account Status Snapshot */}
                      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2 border-b border-line/60 pb-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="mono text-sm font-bold text-foreground">{day.date}</span>
                          <span className={cn('pill text-[11px]', lightClass)}>{lightLabel}</span>
                          <span className="text-xs text-faint">
                            共 {day.actions.length} 個動作
                          </span>
                        </div>
                        {day.equity != null && day.cumReturnPct != null && (
                          <div className="flex flex-wrap items-center gap-2 text-xs">
                            <span className="mono text-muted-foreground">
                              當日淨值 <strong className="text-foreground">{day.equity.toLocaleString()} {unitLabel}</strong>
                            </span>
                            <span className={cn('pill mono', day.cumReturnPct >= 0 ? 'is-up' : 'is-down')}>
                              累積 {day.cumReturnPct >= 0 ? '+' : ''}{day.cumReturnPct.toFixed(1)}%
                            </span>
                            {day.exposurePct != null && (
                              <span className="pill mono text-[11px]">持股水位 {day.exposurePct.toFixed(0)}%</span>
                            )}
                          </div>
                        )}
                      </div>

                      {/* Day Actions (Sell -> Buy -> Regime Shift) */}
                      <div className="flex flex-col gap-2">
                        {day.actions.map((act) => {
                          if (act.kind === 'regime') {
                            return (
                              <div
                                key={act.id}
                                className={cn(
                                  'flex items-center gap-2 rounded-[8px] border px-3 py-2 text-xs font-medium',
                                  act.regimeTone === 'down'
                                    ? 'border-down/35 bg-down/5 text-down'
                                    : 'border-up/35 bg-up/5 text-up',
                                )}
                              >
                                <ShieldAlert className="size-4 shrink-0" />
                                <span>{act.regimeMessage}</span>
                              </div>
                            );
                          }

                          if (act.kind === 'buy') {
                            const estCost = (act.price ?? 0) * (act.shares ?? 0);
                            return (
                              <div
                                key={act.id}
                                className="flex flex-wrap items-center justify-between gap-2 rounded-[8px] border border-brand/25 bg-brand/5 px-3 py-2 text-xs"
                              >
                                <div className="flex flex-wrap items-center gap-2">
                                  <span className="pill is-brand font-bold">
                                    <ArrowUpRight className="size-3.5" /> 開盤買進
                                  </span>
                                  <Link
                                    href={`/stocks/${act.symbol}`}
                                    className="mono text-sm font-bold text-brand-ink hover:underline"
                                  >
                                    {act.symbol} {act.name}
                                  </Link>
                                  {act.sleeve && <span className="pill text-[11px]">{act.sleeve}</span>}
                                  {act.sector && <span className="text-faint">{act.sector}</span>}
                                  <span className="mono text-foreground">
                                    買 <strong>{act.shares?.toLocaleString()}</strong> 股 @ <strong>{fmtPx(act.price ?? 0)}</strong>
                                    <span className="ms-1 text-faint">（投入約 {Math.round(estCost).toLocaleString()} {unitLabel}）</span>
                                  </span>
                                </div>
                                <div className="flex flex-wrap items-center gap-2">
                                  {act.outcomeHint && (
                                    <span className={cn('pill text-[11px]', act.outcomePositive ? 'is-up' : 'is-down')}>
                                      結果：{act.outcomeHint}
                                    </span>
                                  )}
                                  {act.symbol && (
                                    <button
                                      type="button"
                                      onClick={() => jumpToStockChart(act.symbol!)}
                                      className="btn btn-ghost h-7 px-2 text-[11px]"
                                    >
                                      <CandlestickChart className="size-3.5" /> 看 K 線
                                    </button>
                                  )}
                                </div>
                              </div>
                            );
                          }

                          // Sell action
                          const isWin = (act.netPnl ?? 0) >= 0;
                          return (
                            <div
                              key={act.id}
                              className={cn(
                                'flex flex-wrap items-center justify-between gap-2 rounded-[8px] border px-3 py-2 text-xs',
                                isWin ? 'border-up/30 bg-up/5' : 'border-down/30 bg-down/5',
                              )}
                            >
                              <div className="flex flex-wrap items-center gap-2">
                                <span className={cn('pill font-bold', isWin ? 'is-up' : 'is-down')}>
                                  <ArrowDownRight className="size-3.5" /> {isWin ? '獲利出場' : '停損出場'}
                                </span>
                                <Link
                                  href={`/stocks/${act.symbol}`}
                                  className="mono text-sm font-bold text-foreground hover:underline"
                                >
                                  {act.symbol} {act.name}
                                </Link>
                                {act.sleeve && <span className="pill text-[11px]">{act.sleeve}</span>}
                                <span className="mono text-muted-foreground">
                                  買 {fmtPx(act.entryPrice ?? 0)} → 賣 <strong className="text-foreground">{fmtPx(act.price ?? 0)}</strong>
                                  <span className="ms-1">（抱 {act.holdDays} 天 · {act.shares?.toLocaleString()} 股）</span>
                                </span>
                                {act.exitReason && (
                                  <span className="pill text-[11px] text-muted-foreground">
                                    原因：{formatExitReasonZh(act.exitReason)}
                                  </span>
                                )}
                              </div>
                              <div className="flex flex-wrap items-center gap-2">
                                <span className={cn('pill mono font-bold', isWin ? 'is-up' : 'is-down')}>
                                  {(act.returnPct ?? 0) >= 0 ? '+' : ''}{(act.returnPct ?? 0).toFixed(2)}%
                                  （{(act.netPnl ?? 0) >= 0 ? '+' : ''}{(act.netPnl ?? 0).toLocaleString()} {unitLabel}）
                                </span>
                                {act.symbol && (
                                  <button
                                    type="button"
                                    onClick={() => jumpToStockChart(act.symbol!)}
                                    className="btn btn-ghost h-7 px-2 text-[11px]"
                                  >
                                    <CandlestickChart className="size-3.5" /> 看 K 線
                                  </button>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>

                      {/* End-of-Day Holdings Strip */}
                      <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-line/50 pt-2 text-[11px] text-muted-foreground">
                        <span className="font-semibold">當日收盤後手上持股（{day.heldAfterClose.length} 檔）：</span>
                        {day.heldAfterClose.length === 0 ? (
                          <span className="text-faint">空手持有 100% 現金</span>
                        ) : (
                          day.heldAfterClose.map((h) => (
                            <button
                              key={h.symbol}
                              type="button"
                              onClick={() => jumpToStockChart(h.symbol)}
                              className="cursor-pointer rounded-full border border-line bg-background/60 px-2 py-0.5 mono hover:border-brand hover:text-brand-ink"
                            >
                              {h.symbol} {h.name}
                            </button>
                          ))
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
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
                  <div
                    key={sc.symbol}
                    id={`chart-${sc.symbol}`}
                    className={cn(
                      'rounded-[12px] border bg-canvas p-4 transition-all',
                      highlightedSymbol === sc.symbol ? 'border-brand ring-2 ring-brand/60' : 'border-line',
                    )}
                  >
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
