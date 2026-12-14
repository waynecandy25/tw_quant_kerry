'use client';

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { Activity, Flame, LayoutDashboard, Menu, Plus, Star, X } from "lucide-react";
import { openSearch } from "@/components/SearchCommand";
import { cn } from "@/lib/utils";
import { MarketScopeToggle, useMarketScope } from "@/components/quant/MarketScopeProvider";
import { isSymbolInMarket } from "@/lib/tw-quant";

const PINNED = ['/quant', '/paper-trade', '/replay-2026', '/dashboard', '/watchlist'];
const HIDDEN_PATHS = new Set(['/daytrade']);
const STORAGE_KEY = 'openstock-tabs';
const MAX_TABS = 12;

// Message keys under TabBar.pages
const PAGE_LABELS: Record<string, 'quant' | 'paperTrade' | 'overview' | 'watchlist' | 'profile'> = {
    '/quant': 'quant',
    '/paper-trade': 'paperTrade',
    '/dashboard': 'overview',
    '/watchlist': 'watchlist',
    '/profile': 'profile',
};

// Pages become browser-style tabs; stock pages are labelled by their symbol.
const stockSymbol = (path: string) => {
    const stock = path.match(/^\/stocks\/([^/]+)$/);
    return stock ? decodeURIComponent(stock[1]).toUpperCase() : null;
};

const withTab = (tabs: string[], path: string) => {
    if (!(stockSymbol(path) || PAGE_LABELS[path]) || tabs.includes(path)) return tabs;
    const next = [...tabs, path];
    const extra = next.length - MAX_TABS;
    return extra > 0 ? next.filter((t, i) => PINNED.includes(t) || i >= extra + PINNED.length) : next;
};

const TabBar = ({ onMenu }: { onMenu: () => void }) => {
    const t = useTranslations('TabBar');
    const pathname = usePathname();
    const router = useRouter();
    const { market } = useMarketScope();
    const isUs = market === 'us';
    const [tabs, setTabs] = useState(() => withTab(PINNED, pathname));
    const tabRefs = useRef(new Map<string, HTMLDivElement>());
    const [glider, setGlider] = useState<{ x: number; w: number } | null>(null);

    const visibleTabs = tabs.filter((path) => {
        const sym = stockSymbol(path);
        return sym ? isSymbolInMarket(sym, market) : true;
    });

    // Restore tabs from the last visit (per-browser convenience only)
    useEffect(() => {
        try {
            const saved: unknown = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '[]');
            if (Array.isArray(saved)) {
                setTabs((current) =>
                    saved
                        .filter((p): p is string => typeof p === 'string' && !HIDDEN_PATHS.has(p))
                        .reduce(withTab, current)
                        .filter((p) => !HIDDEN_PATHS.has(p)),
                );
            }
        } catch { /* storage unavailable */ }
    }, []);

    useEffect(() => setTabs((current) => withTab(current, pathname)), [pathname]);

    useEffect(() => {
        try { localStorage.setItem(STORAGE_KEY, JSON.stringify(tabs)); } catch { /* storage unavailable */ }
    }, [tabs]);

    useLayoutEffect(() => {
        const el = tabRefs.current.get(pathname);
        if (!el) return setGlider(null);
        setGlider({ x: el.offsetLeft - 11, w: el.offsetWidth + 22 });
        el.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    }, [pathname, tabs]);

    const tabLabel = (path: string) => {
        const sym = stockSymbol(path);
        if (sym) return sym;
        if (path === '/quant') return isUs ? '美股量化' : '台股量化';
        if (path === '/paper-trade') return isUs ? '實戰模擬 (USD)' : '實戰模擬 (NTD)';
        if (path === '/replay-2026') return '2026 回放';
        if (path === '/dashboard') return isUs ? '美股總覽' : '台股總覽';
        return PAGE_LABELS[path] ? t(`pages.${PAGE_LABELS[path]}`) : null;
    };

    const closeTab = (path: string) => {
        const index = tabs.indexOf(path);
        const next = tabs.filter((t) => t !== path);
        setTabs(next);
        if (path === pathname) router.push(next[Math.max(0, index - 1)] ?? '/dashboard');
    };

    return (
        <div className="tabbar">
            <button type="button" onClick={onMenu} className="chrome-btn lg:hidden" aria-label={t('openMenu')}>
                <Menu />
            </button>

            <div className="tabs ps-3 pe-3">
                <div
                    className={cn('tab-glider', glider && 'is-ready')}
                    style={glider ? { transform: `translateX(${glider.x}px)`, width: glider.w } : undefined}
                    aria-hidden
                >
                    <svg className="tab-glider-curve is-left" viewBox="0 0 12 12"><path d="M12 0v12H0c6.627 0 12-5.373 12-12z" /></svg>
                    <div className="tab-glider-body" />
                    <svg className="tab-glider-curve is-right" viewBox="0 0 12 12"><path d="M12 0v12H0c6.627 0 12-5.373 12-12z" /></svg>
                </div>

                {visibleTabs.map((path) => {
                    const pinned = PINNED.includes(path);
                    const isStock = path.startsWith('/stocks/');
                    const active = path === pathname;
                    return (
                        <div
                            key={path}
                            ref={(el) => { if (el) tabRefs.current.set(path, el); else tabRefs.current.delete(path); }}
                            className={cn('tab', active && 'is-active', pinned && 'pe-4')}
                        >
                            {/* Stretched link: the whole tab navigates, while the close button stays a real, focusable button */}
                            <Link href={path} aria-current={active ? 'page' : undefined} className="flex min-w-0 flex-1 items-center gap-2 before:absolute before:inset-0 before:content-['']">
                                {path === '/quant' && <Activity />}
                                {path === '/paper-trade' && <Flame />}
                                {path === '/dashboard' && <LayoutDashboard />}
                                {path === '/watchlist' && <Star />}
                                <span className={cn('tab-label', isStock && 'mono text-[13px]')}>{tabLabel(path)}</span>
                            </Link>
                            {!pinned && (
                                <button
                                    type="button"
                                    aria-label={t('closeTab', { label: tabLabel(path) ?? path })}
                                    className="tab-close relative z-10"
                                    onClick={() => closeTab(path)}
                                >
                                    <X />
                                </button>
                            )}
                        </div>
                    );
                })}
            </div>

            <button type="button" onClick={openSearch} className="chrome-btn -ms-2" aria-label={t('openStock')} title={t('openStockHint')}>
                <Plus />
            </button>
            <div className="ms-auto hidden pe-2 sm:block">
                <MarketScopeToggle compact />
            </div>
        </div>
    );
};

export default TabBar;
