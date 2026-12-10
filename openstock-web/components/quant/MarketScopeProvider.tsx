'use client';

import React, { createContext, useCallback, useContext, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { MARKET_SCOPE_COOKIE, type MarketScope, isSymbolInMarket } from '@/lib/tw-quant';
import { MARKET_COOKIE } from '@/lib/markets';
import { cn } from '@/lib/utils';

type MarketScopeCtx = {
  market: MarketScope;
  setMarket: (next: MarketScope) => void;
};

const MarketScopeContext = createContext<MarketScopeCtx>({
  market: 'tw',
  setMarket: () => {},
});

export function useMarketScope() {
  return useContext(MarketScopeContext);
}

export function MarketScopeProvider({
  initialMarket,
  children,
}: {
  initialMarket: MarketScope;
  children: React.ReactNode;
}) {
  const [market, setMarketState] = useState<MarketScope>(initialMarket);
  const router = useRouter();
  const pathname = usePathname();

  const setMarket = useCallback(
    (next: MarketScope) => {
      if (next === market) return;
      document.cookie = `${MARKET_SCOPE_COOKIE}=${next}; path=/; max-age=31536000; samesite=lax`;
      document.cookie = `${MARKET_COOKIE}=${next}; path=/; max-age=31536000; samesite=lax`;
      setMarketState(next);

      const stockMatch = pathname.match(/^\/stocks\/([^/]+)$/);
      if (stockMatch) {
        const sym = decodeURIComponent(stockMatch[1]);
        if (!isSymbolInMarket(sym, next)) {
          router.push('/quant');
          router.refresh();
          return;
        }
      }
      router.refresh();
    },
    [market, pathname, router],
  );

  return (
    <MarketScopeContext.Provider value={{ market, setMarket }}>
      {children}
    </MarketScopeContext.Provider>
  );
}

export function MarketScopeToggle({ compact = false }: { compact?: boolean }) {
  const { market, setMarket } = useMarketScope();
  return (
    <div
      role="group"
      aria-label="市場切換"
      className={cn(
        'grid grid-cols-2 rounded-[10px] border border-line bg-canvas p-0.5',
        compact ? 'w-36' : 'w-full',
      )}
    >
      <button
        type="button"
        onClick={() => setMarket('tw')}
        className={cn(
          'flex h-7 items-center justify-center gap-1 rounded-[8px] px-2 text-[12px] font-semibold transition-colors',
          market === 'tw'
            ? 'bg-brand-soft text-brand-ink shadow-[inset_0_0_0_1px_oklch(0.8_0.13_176/0.45)]'
            : 'text-muted-foreground hover:text-foreground',
        )}
      >
        🇹🇼 台股
      </button>
      <button
        type="button"
        onClick={() => setMarket('us')}
        className={cn(
          'flex h-7 items-center justify-center gap-1 rounded-[8px] px-2 text-[12px] font-semibold transition-colors',
          market === 'us'
            ? 'bg-brand-soft text-brand-ink shadow-[inset_0_0_0_1px_oklch(0.8_0.13_176/0.45)]'
            : 'text-muted-foreground hover:text-foreground',
        )}
      >
        🇺🇸 美股
      </button>
    </div>
  );
}
