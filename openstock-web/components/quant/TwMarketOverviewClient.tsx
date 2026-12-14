'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { RefreshCw, Search } from 'lucide-react';
import Panel from '@/components/Panel';
import { useMarketScope } from '@/components/quant/MarketScopeProvider';
import {
  DEFAULT_TW_UNIVERSE,
  DEFAULT_US_UNIVERSE,
  type TwLiveQuote,
  fetchMarketSnapshotList,
  fetchTwQuotes,
} from '@/lib/tw-quant';
import { cn } from '@/lib/utils';

type SnapshotItem = {
  symbol: string;
  name: string;
  sector?: string;
  market?: string;
  date?: string;
  close?: number | null;
  change?: number | null;
  change_pct?: number | null;
  volume?: number | null;
  turnover?: number | null;
};

export default function TwMarketOverviewClient() {
  const { market } = useMarketScope();
  const isUs = market === 'us';
  const [pulse, setPulse] = useState<TwLiveQuote[]>([]);
  const [items, setItems] = useState<SnapshotItem[]>([]);
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (mkt = market) => {
    setLoading(true);
    setError(null);
    const pulseSyms = mkt === 'us'
      ? ['SPY', 'QQQ', ...DEFAULT_US_UNIVERSE.slice(0, 6)]
      : ['0050', ...DEFAULT_TW_UNIVERSE.slice(0, 7)];
    try {
      const [qList, snap] = await Promise.all([
        fetchTwQuotes(pulseSyms, mkt),
        fetchMarketSnapshotList(mkt, 60),
      ]);
      setPulse(qList);
      setItems(snap);
    } catch (err) {
      setError(err instanceof Error ? err.message : `無法讀取${mkt === 'us' ? '美股' : '台股'}即時總覽`);
    } finally {
      setLoading(false);
    }
  }, [market]);

  useEffect(() => {
    setQuery('');
    void load(market);
  }, [load, market]);

  const filteredItems = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (x) =>
        x.symbol.toLowerCase().includes(q)
        || x.name.toLowerCase().includes(q)
        || (x.sector ?? '').toLowerCase().includes(q),
    );
  }, [items, query]);

  const gainers = [...filteredItems].filter((x) => (x.change_pct ?? 0) > 0).sort((a, b) => (b.change_pct ?? 0) - (a.change_pct ?? 0)).slice(0, 12);
  const losers = [...filteredItems].filter((x) => (x.change_pct ?? 0) < 0).sort((a, b) => (a.change_pct ?? 0) - (b.change_pct ?? 0)).slice(0, 12);

  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title">{isUs ? '美股市場即時總覽' : '台股市場即時總覽'}</h1>
          <p className="page-sub">
            {isUs
              ? 'S&P 500 + Nasdaq 100 核心科技與大型權值脈搏、成交量能排行與當日強弱分佈'
              : '台灣上市 / 上櫃核心權值脈搏、成交金額排行與當日強弱分佈'}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-faint" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={isUs ? '搜尋美股代號 / 產業' : '搜尋台股代號 / 名稱'}
              className="h-9 rounded-[9px] border border-line bg-canvas ps-8 pe-3 text-[13px] text-foreground outline-none focus:border-brand"
            />
          </div>
          <Link href="/quant" className="btn btn-primary">進入量化選股雷達</Link>
          <button type="button" onClick={() => void load(market)} disabled={loading} className="btn btn-ghost">
            <RefreshCw className={cn('size-4', loading && 'animate-spin')} /> 更新{isUs ? '美股' : '台股'}報價
          </button>
        </div>
      </header>

      {error && <div className="card border border-down/40 p-3 text-sm text-down">{error}</div>}

      <section className="hatch">
        <div className="section-head">
          <div>
            <h2 className="section-title">{isUs ? '美股核心指數與領頭羊脈搏' : '台股核心權值與 ETF 脈搏'}</h2>
            <p className="section-sub">{isUs ? 'Yahoo Finance 即時 / 最新收盤數據' : 'TWSE MIS / OpenAPI 即時與最新收盤數據'}</p>
          </div>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {pulse.map((q) => {
            const pct = q.change_pct ?? 0;
            return (
              <Link key={q.symbol} href={`/stocks/${q.symbol}`} className="card p-3.5 transition-colors hover:bg-hover">
                <div className="flex items-center justify-between gap-2">
                  <span className="mono text-xs font-semibold text-brand-ink">{q.symbol}</span>
                  <span className="text-[11px] text-faint">{q.market}</span>
                </div>
                <p className="mt-0.5 truncate text-[13px] font-medium text-foreground">{q.name}</p>
                <div className="mt-2 flex items-baseline justify-between gap-2">
                  <span className="num text-lg font-bold">{q.price !== null ? (isUs ? `$${q.price.toFixed(2)}` : `${q.price.toFixed(2)} 元`) : '—'}</span>
                  <span className={cn('pill', pct > 0 && 'is-up', pct < 0 && 'is-down')}>
                    {pct > 0 ? '+' : ''}{pct.toFixed(2)}%
                  </span>
                </div>
              </Link>
            );
          })}
        </div>
      </section>

      <div className="grid gap-3 xl:grid-cols-2">
        <Panel title={isUs ? '美股成交金額焦點排行' : '台股成交金額焦點排行'} sub="流動性核心領頭羊（點選代號查看量化 K 線與進出點）">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead className="border-b border-line text-[11px] text-faint">
                <tr>
                  <th className="py-2 pr-3">代號</th>
                  <th className="py-2 pr-3">名稱</th>
                  <th className="py-2 pr-3 text-right">{isUs ? '收盤 (USD)' : '收盤 (元)'}</th>
                  <th className="py-2 pr-3 text-right">漲跌幅</th>
                  <th className="py-2 text-right">{isUs ? '成交額 (億美元)' : '成交額 (億)'}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line/60">
                {filteredItems.slice(0, 15).map((r) => {
                  const pct = r.change_pct ?? 0;
                  return (
                    <tr key={r.symbol} className="hover:bg-hover/60">
                      <td className="py-2 pr-3 mono font-semibold text-brand-ink">
                        <Link href={`/stocks/${r.symbol}`} className="hover:underline">{r.symbol}</Link>
                      </td>
                      <td className="py-2 pr-3">{r.name}</td>
                      <td className="py-2 pr-3 text-right num">{r.close != null ? (isUs ? `$${r.close.toFixed(2)}` : r.close.toFixed(2)) : '—'}</td>
                      <td className={cn('py-2 pr-3 text-right num font-semibold', pct > 0 && 'text-up', pct < 0 && 'text-down')}>
                        {pct > 0 ? '+' : ''}{pct.toFixed(2)}%
                      </td>
                      <td className="py-2 text-right num text-muted-foreground">
                        {r.turnover != null ? (r.turnover / 1e8).toFixed(2) : '—'}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Panel>

        <Panel title={isUs ? '美股強弱表現' : '台股強弱族群表現'} sub="高成交額母池當日強勢領漲 vs 弱勢回檔">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <p className="kicker mb-2 text-up">強勢領漲</p>
              <div className="flex flex-col divide-y divide-line/60">
                {gainers.map((r) => (
                  <Link key={r.symbol} href={`/stocks/${r.symbol}`} className="flex items-center justify-between py-1.5 text-[12.5px] hover:bg-hover/60">
                    <span className="truncate"><span className="mono font-semibold text-brand-ink">{r.symbol}</span> {r.name}</span>
                    <span className="num font-semibold text-up">+{Number(r.change_pct ?? 0).toFixed(2)}%</span>
                  </Link>
                ))}
              </div>
            </div>
            <div>
              <p className="kicker mb-2 text-down">弱勢修正</p>
              <div className="flex flex-col divide-y divide-line/60">
                {losers.map((r) => (
                  <Link key={r.symbol} href={`/stocks/${r.symbol}`} className="flex items-center justify-between py-1.5 text-[12.5px] hover:bg-hover/60">
                    <span className="truncate"><span className="mono font-semibold text-brand-ink">{r.symbol}</span> {r.name}</span>
                    <span className="num font-semibold text-down">{Number(r.change_pct ?? 0).toFixed(2)}%</span>
                  </Link>
                ))}
              </div>
            </div>
          </div>
        </Panel>
      </div>
    </>
  );
}
