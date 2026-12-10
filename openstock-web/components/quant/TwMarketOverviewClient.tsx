'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { RefreshCw } from 'lucide-react';
import Panel from '@/components/Panel';
import {
  DEFAULT_TW_UNIVERSE,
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
  const [pulse, setPulse] = useState<TwLiveQuote[]>([]);
  const [items, setItems] = useState<SnapshotItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [qList, snap] = await Promise.all([
        fetchTwQuotes(['0050', ...DEFAULT_TW_UNIVERSE.slice(0, 7)], 'tw'),
        fetchMarketSnapshotList('tw', 60),
      ]);
      setPulse(qList);
      setItems(snap);
    } catch (err) {
      setError(err instanceof Error ? err.message : '無法讀取台股即時總覽');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const gainers = [...items].filter((x) => (x.change_pct ?? 0) > 0).sort((a, b) => (b.change_pct ?? 0) - (a.change_pct ?? 0)).slice(0, 12);
  const losers = [...items].filter((x) => (x.change_pct ?? 0) < 0).sort((a, b) => (a.change_pct ?? 0) - (b.change_pct ?? 0)).slice(0, 12);

  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title">台股市場即時總覽</h1>
          <p className="page-sub">台灣上市 / 上櫃核心權值脈搏、成交金額排行與當日強弱分佈（僅顯示台股標的）</p>
        </div>
        <button type="button" onClick={load} disabled={loading} className="btn btn-ghost">
          <RefreshCw className={cn('size-4', loading && 'animate-spin')} /> 更新台股報價
        </button>
      </header>

      {error && <div className="card border border-down/40 p-3 text-sm text-down">{error}</div>}

      <section className="hatch">
        <div className="section-head">
          <div>
            <h2 className="section-title">台股核心權值與 ETF 脈搏</h2>
            <p className="section-sub">TWSE MIS / OpenAPI 即時與最新收盤數據</p>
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
                  <span className="num text-lg font-bold">{q.price !== null ? `${q.price.toFixed(2)} 元` : '—'}</span>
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
        <Panel title="台股成交金額焦點排行" sub="流動性核心領頭羊（點選代號查看量化 K 線與進出點）">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead className="border-b border-line text-[11px] text-faint">
                <tr>
                  <th className="py-2 pr-3">代號</th>
                  <th className="py-2 pr-3">名稱</th>
                  <th className="py-2 pr-3 text-right">收盤 (元)</th>
                  <th className="py-2 pr-3 text-right">漲跌幅</th>
                  <th className="py-2 text-right">成交額 (億)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line/60">
                {items.slice(0, 15).map((r) => {
                  const pct = r.change_pct ?? 0;
                  return (
                    <tr key={r.symbol} className="hover:bg-hover/60">
                      <td className="py-2 pr-3 mono font-semibold text-brand-ink">
                        <Link href={`/stocks/${r.symbol}`} className="hover:underline">{r.symbol}</Link>
                      </td>
                      <td className="py-2 pr-3">{r.name}</td>
                      <td className="py-2 pr-3 text-right num">{r.close != null ? r.close.toFixed(2) : '—'}</td>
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

        <Panel title="台股強弱族群表現" sub="高成交額母池當日強勢領漲 vs 弱勢回檔">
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
