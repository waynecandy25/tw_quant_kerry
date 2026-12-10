import { cookies } from "next/headers";
import { getSession } from "@/lib/better-auth/auth";
import { redirect } from "next/navigation";
import { NextIntlClientProvider } from "next-intl";
import { getLocale } from "next-intl/server";
import HtmlLang from "@/components/HtmlLang";
import AppShell from "@/components/shell/AppShell";
import DonatePopup from "@/components/DonatePopup";
import { searchStocks } from "@/lib/actions/finnhub.actions";
import { getUserWatchlist } from "@/lib/actions/watchlist.actions";
import {
    DEFAULT_TW_WATCHLIST,
    DEFAULT_US_WATCHLIST,
    MARKET_SCOPE_COOKIE,
    type MarketScope,
    TW_STOCK_CATALOG,
    US_STOCK_CATALOG,
    isSymbolInMarket,
} from "@/lib/tw-quant";

const Layout = async ({ children }: { children: React.ReactNode }) => {
    const localMode = !process.env.MONGODB_URI;
    const locale = await getLocale();
    const rawMarket = (await cookies()).get(MARKET_SCOPE_COOKIE)?.value;
    const marketScope: MarketScope = rawMarket === 'us' ? 'us' : 'tw';

    let user: User;
    let watchlist: { symbol: string; company: string }[];
    let initialStocks: StockWithWatchlistStatus[];

    if (localMode) {
        const isUs = marketScope === 'us';
        user = {
            id: 'local-tw-quant',
            name: isUs ? '美股量化引擎' : '台股量化引擎',
            email: '本地即時模式',
        };
        watchlist = isUs ? DEFAULT_US_WATCHLIST : DEFAULT_TW_WATCHLIST;
        const catalog = isUs ? US_STOCK_CATALOG : TW_STOCK_CATALOG;
        initialStocks = catalog.map((s) => ({
            symbol: s.symbol,
            name: s.name,
            exchange: s.exchange,
            type: isUs ? 'US Stock' : 'TW Stock',
            isInWatchlist: watchlist.some((w) => w.symbol === s.symbol),
        }));
    } else {
        const session = await getSession();
        if (!session?.user) redirect('/sign-in');

        user = {
            id: session.user.id,
            name: session.user.name,
            email: session.user.email,
        };

        const [stocksRes, watchlistRes] = await Promise.all([
            searchStocks(),
            getUserWatchlist(),
        ]);
        initialStocks = (marketScope === 'tw'
            ? TW_STOCK_CATALOG.map((s) => ({ symbol: s.symbol, name: s.name, exchange: s.exchange, type: 'TW Stock', isInWatchlist: false }))
            : stocksRes.filter((s) => isSymbolInMarket(s.symbol, 'us')));
        watchlist = watchlistRes
            .map(({ symbol, company }: { symbol: string; company: string }) => ({ symbol, company }))
            .filter((item: { symbol: string }) => isSymbolInMarket(item.symbol, marketScope));
    }

    return (
        <NextIntlClientProvider>
            <HtmlLang locale={locale} />
            <AppShell
                user={user}
                watchlist={watchlist}
                initialStocks={initialStocks}
                marketScope={marketScope}
            >
                {children}
            </AppShell>
            {!localMode && <DonatePopup />}
        </NextIntlClientProvider>
    )
}
export default Layout
