'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { RefreshCw, Star, Trash2 } from 'lucide-react';
import Panel from '@/components/Panel';
import { useMarketScope } from '@/components/quant/MarketScopeProvider';
import {
  DEFAULT_TW_WATCHLIST,
  DEFAULT_US_WATCHLIST,
  type MarketScope,
  type TwLiveQuote,
  fetchTwQuotes,
  isSymbolInMarket,
} from '@/lib/tw-quant';
import { cn } from '@/lib/utils';

const LOCAL_WATCHLIST_KEY = 'openstock-local-watchlist-v1';

export default function LocalWatchlistClient() {
  const { market } = useMarketScope();
  const isUs = market === 'us';
  const [symbols, setSymbols] = useState<string[]>([]);
  const [quotes, setQuotes] = useState<TwLiveQuote[]>([]);
  const [newSym, setNewSym] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadListForMarket = useCallback((mkt: MarketScope): string[] => {
    const defaults = (mkt === 'us' ? DEFAULT_US_WATCHLIST : DEFAULT_TW_WATCHLIST).map((x) => x.symbol);
    try {
      const raw = localStorage.getItem(`${LOCAL_WATCHLIST_KEY}-${mkt}`);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed) && parsed.length > 0) {
          return parsed.filter((s): s is string => typeof s === 'string' && isSymbolInMarket(s, mkt));
        }
      }
    } catch {
      // ignore storage errors
    }
    return defaults;
  }, []);

  const refreshQuotes = useCallback(async (syms: string[], mkt: MarketScope) => {
    if (syms.length === 0) {
      setQuotes([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const list = await fetchTwQuotes(syms, mkt);
      setQuotes(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : '無法更新自選股即時報價');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const syms = loadListForMarket(market);
    setSymbols(syms);
    void refreshQuotes(syms, market);
  }, [loadListForMarket, market, refreshQuotes]);

  const addSymbol = () => {
    const clean = newSym.trim().toUpperCase().replace(/\.(TW|TWO)$/i, '');
    if (!clean || !isSymbolInMarket(clean, market) || symbols.includes(clean)) return;
    const next = [clean, ...symbols];
    setSymbols(next);
    setNewSym('');
    try {
      localStorage.setItem(`${LOCAL_WATCHLIST_KEY}-${market}`, JSON.stringify(next));
    } catch {
      // ignore
    }
    void refreshQuotes(next, market);
  };

  const removeSymbol = (sym: string) => {
    const next = symbols.filter((s) => s !== sym);
    setSymbols(next);
    setQuotes((prev) => prev.filter((q) => q.symbol !== sym));
    try {
      localStorage.setItem(`${LOCAL_WATCHLIST_KEY}-${market}`, JSON.stringify(next));
    } catch {
      // ignore
    }
  };

  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title">{isUs ? '美股自選觀察清單' : '台股自選觀察清單'}</h1>
          <p className="page-sub">
            {isUs ? '僅顯示美股追蹤標的與美元即時行情（切換台股模式後自動隔離）' : '僅顯示台股追蹤標的與新台幣即時行情（切換美股模式後自動隔離）'}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={newSym}
            onChange={(e) => setNewSym(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && addSymbol()}
            placeholder={isUs ? '新增美股代號如 PLTR' : '新增台股代號如 6515'}
            className="h-9 w-44 rounded-[9px] border border-line bg-canvas px-3 text-[13px] text-foreground outline-none focus:border-brand"
          />
          <button type="button" onClick={addSymbol} className="btn btn-primary">
            <Star className="size-4" /> 加入自選
          </button>
          <button type="button" onClick={() => refreshQuotes(symbols, market)} disabled={loading} className="btn btn-ghost">
            <RefreshCw className={cn('size-4', loading && 'animate-spin')} /> 更新報價
          </button>
        </div>
      </header>

      {error && <div className="card border border-down/40 p-3 text-sm text-down">{error}</div>}

      <Panel title={`${isUs ? '美股' : '台股'}自選標的 (${symbols.length})`} sub="點擊代號可進入完整數學回測與進出場 K 線圖">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-[13px]">
            <thead className="border-b border-line text-[11px] text-faint">
              <tr>
                <th className="py-2 pr-3">代號</th>
                <th className="py-2 pr-3">名稱</th>
                <th className="py-2 pr-3">市場</th>
                <th className="py-2 pr-3 text-right">現價 ({isUs ? 'USD' : '元'})</th>
                <th className="py-2 pr-3 text-right">漲跌幅</th>
                <th className="py-2 pr-3 text-right">成交量</th>
                <th className="py-2 text-right">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line/60">
              {symbols.map((sym) => {
                const q = quotes.find((item) => item.symbol === sym);
                const pct = q?.change_pct ?? 0;
                return (
                  <tr key={sym} className="hover:bg-hover/60">
                    <td className="py-2.5 pr-3 mono font-semibold text-brand-ink">
                      <Link href={`/stocks/${sym}`} className="hover:underline">{sym}</Link>
                    </td>
                    <td className="py-2.5 pr-3">{q?.name ?? sym}</td>
                    <td className="py-2.5 pr-3 text-xs text-faint">{q?.market ?? (isUs ? 'US' : 'TWSE')}</td>
                    <td className="py-2.5 pr-3 text-right num font-semibold">
                      {q?.price != null ? (isUs ? `$${q.price.toFixed(2)}` : `${q.price.toFixed(2)}`) : '—'}
                    </td>
                    <td className={cn('py-2.5 pr-3 text-right num font-semibold', pct > 0 && 'text-up', pct < 0 && 'text-down')}>
                      {q?.change_pct != null ? `${pct > 0 ? '+' : ''}${pct.toFixed(2)}%` : '—'}
                    </td>
                    <td className="py-2.5 pr-3 text-right num text-muted-foreground">
                      {q?.volume_shares ? q.volume_shares.toLocaleString() : '—'}
                    </td>
                    <td className="py-2.5 text-right">
                      <button
                        type="button"
                        onClick={() => removeSymbol(sym)}
                        className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs text-faint hover:bg-down/10 hover:text-down"
                        title="移除"
                      >
                        <Trash2 className="size-3.5" />
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Panel>
    </>
  );
}
