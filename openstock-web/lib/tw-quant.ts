export const QUANT_API_BASE =
  process.env.NEXT_PUBLIC_QUANT_API_URL ||
  process.env.QUANT_API_URL ||
  'http://127.0.0.1:8000';

export type MarketScope = 'tw' | 'us';
export const MARKET_SCOPE_COOKIE = 'openstock-market-scope';

export const US_STOCK_CATALOG: { symbol: string; name: string; exchange: string }[] = [
  { symbol: 'NVDA', name: 'NVIDIA 輝達', exchange: 'NASDAQ' },
  { symbol: 'AAPL', name: 'Apple 蘋果', exchange: 'NASDAQ' },
  { symbol: 'MSFT', name: 'Microsoft 微軟', exchange: 'NASDAQ' },
  { symbol: 'AVGO', name: 'Broadcom 博通', exchange: 'NASDAQ' },
  { symbol: 'AMD', name: 'AMD 超微', exchange: 'NASDAQ' },
  { symbol: 'GOOGL', name: 'Alphabet Google', exchange: 'NASDAQ' },
  { symbol: 'AMZN', name: 'Amazon 亞馬遜', exchange: 'NASDAQ' },
  { symbol: 'META', name: 'Meta Platforms', exchange: 'NASDAQ' },
  { symbol: 'TSLA', name: 'Tesla 特斯拉', exchange: 'NASDAQ' },
  { symbol: 'NFLX', name: 'Netflix 網飛', exchange: 'NASDAQ' },
  { symbol: 'PLTR', name: 'Palantir', exchange: 'NASDAQ' },
  { symbol: 'CRWD', name: 'CrowdStrike', exchange: 'NASDAQ' },
  { symbol: 'ANET', name: 'Arista Networks', exchange: 'NYSE' },
  { symbol: 'MU', name: 'Micron 美光', exchange: 'NASDAQ' },
  { symbol: 'MRVL', name: 'Marvell 邁威爾', exchange: 'NASDAQ' },
  { symbol: 'TSM', name: 'TSMC ADR 台積電', exchange: 'NYSE' },
  { symbol: 'ASML', name: 'ASML 艾司摩爾', exchange: 'NASDAQ' },
  { symbol: 'ARM', name: 'Arm Holdings 安謀', exchange: 'NASDAQ' },
  { symbol: 'LLY', name: 'Eli Lilly 禮來', exchange: 'NYSE' },
  { symbol: 'COST', name: 'Costco 好市多', exchange: 'NASDAQ' },
  { symbol: 'WMT', name: 'Walmart 沃爾瑪', exchange: 'NYSE' },
  { symbol: 'JPM', name: 'JPMorgan 摩根大通', exchange: 'NYSE' },
  { symbol: 'GS', name: 'Goldman Sachs 高盛', exchange: 'NYSE' },
  { symbol: 'V', name: 'Visa', exchange: 'NYSE' },
  { symbol: 'GE', name: 'GE Aerospace 奇異航太', exchange: 'NYSE' },
  { symbol: 'CEG', name: 'Constellation Energy', exchange: 'NASDAQ' },
  { symbol: 'VST', name: 'Vistra 維斯特拉', exchange: 'NYSE' },
  { symbol: 'SPY', name: 'SPDR S&P 500 ETF', exchange: 'NYSE' },
  { symbol: 'QQQ', name: 'Invesco QQQ ETF', exchange: 'NASDAQ' },
];

export const DEFAULT_US_WATCHLIST = US_STOCK_CATALOG.slice(0, 8).map((s) => ({
  symbol: s.symbol,
  company: s.name,
}));

export const DEFAULT_US_UNIVERSE = [
  'NVDA', 'AVGO', 'AMD', 'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'META',
  'TSLA', 'NFLX', 'PLTR', 'CRWD', 'ANET', 'MU', 'LLY',
];

export const TW_STOCK_CATALOG: { symbol: string; name: string; exchange: string }[] = [
  { symbol: '2330', name: '台積電 TSMC', exchange: 'TWSE' },
  { symbol: '2454', name: '聯發科 MediaTek', exchange: 'TWSE' },
  { symbol: '2317', name: '鴻海 Hon Hai', exchange: 'TWSE' },
  { symbol: '2382', name: '廣達 Quanta', exchange: 'TWSE' },
  { symbol: '3231', name: '緯創 Wistron', exchange: 'TWSE' },
  { symbol: '2308', name: '台達電 Delta', exchange: 'TWSE' },
  { symbol: '3711', name: '日月光投控 ASE', exchange: 'TWSE' },
  { symbol: '3017', name: '奇鋐 AVC', exchange: 'TWSE' },
  { symbol: '3661', name: '世芯-KY Alchip', exchange: 'TWSE' },
  { symbol: '6669', name: '緯穎 Wiwynn', exchange: 'TWSE' },
  { symbol: '3034', name: '聯詠 Novatek', exchange: 'TWSE' },
  { symbol: '2379', name: '瑞昱 Realtek', exchange: 'TWSE' },
  { symbol: '3008', name: '大立光 Largan', exchange: 'TWSE' },
  { symbol: '2345', name: '智邦 Accton', exchange: 'TWSE' },
  { symbol: '5274', name: '信驊 ASPEED', exchange: 'TPEx' },
  { symbol: '8069', name: '元太 E Ink', exchange: 'TPEx' },
  { symbol: '3529', name: '力旺 eMemory', exchange: 'TPEx' },
  { symbol: '2603', name: '長榮 Evergreen', exchange: 'TWSE' },
  { symbol: '2881', name: '富邦金 Fubon', exchange: 'TWSE' },
  { symbol: '2882', name: '國泰金 Cathay', exchange: 'TWSE' },
  { symbol: '2303', name: '聯電 UMC', exchange: 'TWSE' },
  { symbol: '0050', name: '元大台灣50 ETF', exchange: 'TWSE' },
];

export const DEFAULT_TW_WATCHLIST = TW_STOCK_CATALOG.slice(0, 8).map((s) => ({
  symbol: s.symbol,
  company: s.name,
}));

export const DEFAULT_TW_UNIVERSE = [
  '2330', '2454', '2317', '2382', '3231', '2308', '3711', '3017',
  '3661', '6669', '3034', '2379', '3008', '2345', '8069',
];

export type TwHorizonType = 'auto' | 'short' | 'medium' | 'long';

export function isTaiwanSymbol(symbol: string): boolean {
  return /^\d{4,6}(\.(TW|TWO))?$/i.test(symbol.trim());
}

export function normalizeTwCode(symbol: string): string {
  return symbol.trim().toUpperCase().replace(/\.(TWO|TW)$/i, '');
}

export function getTwStockName(symbol: string): string {
  const bare = normalizeTwCode(symbol);
  return (
    TW_STOCK_CATALOG.find((s) => s.symbol === bare)?.name ??
    US_STOCK_CATALOG.find((s) => s.symbol === bare)?.name ??
    bare
  );
}

export function isSymbolInMarket(symbol: string, market: MarketScope): boolean {
  return market === 'tw' ? isTaiwanSymbol(symbol) : !isTaiwanSymbol(symbol);
}

export function formatCurrencyValue(val: number, market: MarketScope, decimals?: number): string {
  const d = decimals ?? (market === 'us' ? 2 : 0);
  const absStr = Math.abs(val).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
  const sign = val < 0 ? '-' : '';
  return market === 'us' ? `${sign}$${absStr}` : `${sign}${absStr} 元`;
}

const EXIT_REASON_LABELS: Record<string, string> = {
  EMA10_REVERT: '均線回歸停利',
  TARGET_PROFIT: '達標停利',
  STOP_RATCHET: '保本棘輪停損',
  CHANDELIER_WAVE: '波段移動停利追蹤',
  CATASTROPHE_STOP_3ATR: '盤中-3ATR急崩止血',
  CATASTROPHE_3ATR: '盤中-3ATR急崩止血',
  TIME_EXIT: '持有期滿出場',
  CHANDELIER_STOP: '吊燈移動停損',
  TIME_STOP: '時間停損換血',
  MACRO_RISK_OFF: '系統風險撤退',
  MANUAL_EXIT: '手動平倉出場',
};

export function formatExitReasonZh(reason: string): string {
  return EXIT_REASON_LABELS[reason] ?? reason;
}

export function formatHorizonZh(horizon?: string): string {
  if (horizon === 'short') return '短線 OU 回歸';
  if (horizon === 'medium') return '中線回踩續攻';
  if (horizon === 'long') return '長線結構棘輪';
  return '自動最佳週期';
}

export interface TwLiveQuote {
  symbol: string;
  name: string;
  market: string;
  price: number | null;
  prev_close: number | null;
  open: number | null;
  high: number | null;
  low: number | null;
  volume_shares: number;
  change: number | null;
  change_pct: number | null;
  best_bids: number[];
  best_asks: number[];
  timestamp: string;
  is_delayed_or_closed: boolean;
}

export interface TwCandle {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface TwMarker {
  time: string;
  position: 'aboveBar' | 'belowBar';
  color: string;
  shape: 'arrowUp' | 'arrowDown';
  text: string;
}

export interface TwLinePoint {
  time: string;
  value: number;
}

export interface TwPriceLine {
  price: number;
  title: string;
  color: string;
  lineStyle?: 'solid' | 'dashed' | 'dotted';
  lineWidth?: 1 | 2 | 3;
}

export interface TwIndicatorPoint {
  time: string;
  hurst: number | null;
  risk_adj_mom: number | null;
  atr: number | null;
  vcp_ratio: number | null;
  trust_net: number | null;
  foreign_net: number | null;
}

export interface TwBacktestMetrics {
  final_equity?: number;
  total_return_pct?: number;
  cagr_pct?: number;
  annual_vol_pct?: number;
  sharpe?: number;
  sortino?: number;
  calmar?: number;
  max_drawdown_pct?: number;
  win_rate_pct?: number;
  profit_factor?: number;
  total_trades?: number;
  avg_hold_days?: number;
  avg_capital_utilization_pct?: number;
}

export interface TwHorizonComparisonRow extends TwBacktestMetrics {
  horizon: 'short' | 'medium' | 'long';
  label: string;
  wilson_lb_pct: number;
  oos_win_rate_pct: number;
}

export interface TwTradeRecord {
  symbol: string;
  horizon?: string;
  entry_date: string;
  exit_date: string;
  entry_price: number;
  exit_price: number;
  shares: number;
  hold_days: number;
  net_pnl: number;
  return_pct: number;
  exit_reason: string;
}

export interface TwRecommendation {
  symbol: string;
  action: 'BUY' | 'SELL';
  horizon?: string;
  score?: number;
  ref_close?: number;
  est_stop?: number;
  hurst?: number;
  risk_adj_mom?: number;
  reason?: string;
}

export interface TwOpenPosition {
  symbol: string;
  horizon?: string;
  shares: number;
  entry_date: string;
  entry_price: number;
  last_close: number;
  trail_stop: number;
  hold_days: number;
  unrealized_pct: number;
  pending_exit?: string | null;
}

export interface TwStockAnalysis {
  symbol: string;
  horizon: 'short' | 'medium' | 'long';
  horizon_label: string;
  best_horizon: 'short' | 'medium' | 'long';
  horizon_comparison: TwHorizonComparisonRow[];
  live_quote: TwLiveQuote | null;
  metrics: TwBacktestMetrics;
  oos_metrics: TwBacktestMetrics;
  wilson_lb_pct: number;
  open_positions: TwOpenPosition[];
  recommendations: TwRecommendation[];
  candles: TwCandle[];
  indicators: TwIndicatorPoint[];
  markers: TwMarker[];
  stop_line: TwLinePoint[];
  trades: TwTradeRecord[];
}

export interface TwPortfolioBacktestResult {
  universe_loaded: string[];
  universe_failed: string[];
  metrics: TwBacktestMetrics;
  open_positions: TwOpenPosition[];
  recommendations: TwRecommendation[];
  equity_curve: { time: string; equity: number; exposure: number }[];
  trades: TwTradeRecord[];
  walk_forward: Array<TwBacktestMetrics & { start: string; end: string }>;
}

export interface TwHorizonSummary {
  horizon: 'short' | 'medium' | 'long';
  label: string;
  total_trades: number;
  aggregate_win_rate_pct: number;
  wilson_lb_pct: number;
  mean_oos_win_rate_pct: number;
  aggregate_profit_factor: number;
  stocks_above_50_pct: number;
  avg_hold_days: number;
}

export interface TwScreenedStock {
  symbol: string;
  name: string;
  best_horizon: 'short' | 'medium' | 'long';
  horizon_label: string;
  win_rate_pct: number;
  oos_win_rate_pct: number;
  wilson_lb_pct: number;
  total_trades: number;
  profit_factor: number;
  cagr_pct: number;
  max_drawdown_pct: number;
  avg_hold_days: number;
  live_price: number | null;
  live_change_pct: number | null;
  next_action: TwRecommendation | null;
  open_position: TwOpenPosition | null;
}

export interface TwScreenResult {
  scanned_count: number;
  qualified_count: number;
  best_overall_horizon: 'short' | 'medium' | 'long';
  horizon_summary: TwHorizonSummary[];
  qualified_stocks: TwScreenedStock[];
  portfolio_metrics: TwBacktestMetrics;
  portfolio_equity_curve: { time: string; equity: number }[];
  walkforward_metrics?: TwBacktestMetrics;
  walkforward_equity_curve?: { time: string; equity: number }[];
}

export async function fetchTwQuotes(symbols: string[], market: MarketScope = 'tw'): Promise<TwLiveQuote[]> {
  const res = await fetch(
    `${QUANT_API_BASE}/api/quotes?market=${market}&symbols=${encodeURIComponent(symbols.join(','))}`,
    { cache: 'no-store' },
  );
  if (!res.ok) throw new Error(`Quotes API failed (${res.status})`);
  const data = await res.json();
  return data.quotes ?? [];
}

export async function fetchMarketSnapshotList(market: MarketScope = 'tw', limit = 60): Promise<Array<{
  symbol: string;
  name: string;
  sector?: string;
  market?: string;
  date?: string;
  open?: number | null;
  high?: number | null;
  low?: number | null;
  close?: number | null;
  change?: number | null;
  change_pct?: number | null;
  volume?: number | null;
  turnover?: number | null;
}>> {
  const res = await fetch(`${QUANT_API_BASE}/api/market/snapshot?market=${market}&limit=${limit}`, { cache: 'no-store' });
  if (!res.ok) throw new Error(`Snapshot API failed (${res.status})`);
  const data = await res.json();
  return data.items ?? [];
}

export async function fetchTwStockAnalysis(
  symbol: string,
  years = 3,
  horizon: TwHorizonType = 'auto',
  market?: MarketScope,
): Promise<TwStockAnalysis> {
  const mkt = market ?? (isTaiwanSymbol(symbol) ? 'tw' : 'us');
  const res = await fetch(
    `${QUANT_API_BASE}/api/stock/${encodeURIComponent(symbol)}/analysis?market=${mkt}&years=${years}&horizon=${horizon}&live=true`,
    { cache: 'no-store' },
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error || `Analysis API failed (${res.status})`);
  }
  return res.json();
}

export async function screenHighWinrateUniverse(params: {
  top_n?: number;
  years?: number;
  min_win_rate_pct?: number;
  horizon?: TwHorizonType;
  market?: MarketScope;
}): Promise<TwScreenResult> {
  const res = await fetch(`${QUANT_API_BASE}/api/strategy/screen`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  const payload = await res.json();
  if (!res.ok) throw new Error(payload.error || `Screen API failed (${res.status})`);
  return payload;
}

export interface TwAuditHorizonRow {
  horizon: 'short' | 'medium' | 'long';
  label: string;
  total_trades: number;
  sample_adequate: boolean;
  win_rate_pct: number;
  wilson_lb_pct: number;
  binomial_p_value: number;
  profit_factor: number;
  avg_hold_days: number;
}

export interface TwAuditReport {
  conservative_costs: { fee_discount: number; tax_rate: number; slippage_bps: number };
  rule_justifications: Record<string, string>;
  trial_registry: {
    total_trials: number;
    trials: Array<{ trial_no: number; name: string; phase: string; timestamp: string }>;
  };
  latest_in_sample: {
    trial_name: string;
    universe_count: number;
    full_in_sample: { window: string; horizons: TwAuditHorizonRow[] };
    bad_weather_2020_covid: { window: string; horizons: TwAuditHorizonRow[] };
    bad_weather_2022_bear: { window: string; horizons: TwAuditHorizonRow[] };
    bad_weather_2022_portfolio: { return_pct?: number; max_drawdown_pct?: number };
    in_sample_walkforward_portfolio: TwBacktestMetrics;
  } | null;
  sealed_oos: {
    trial_name: string;
    cumulative_trial_no: number;
    config_hash: string;
    executed_at: string;
    universe_count: number;
    oos_horizons: { window: string; horizons: TwAuditHorizonRow[] };
    oos_walkforward_portfolio: TwBacktestMetrics;
    oos_walkforward_curve: { time: string; equity: number }[];
  } | null;
}

export async function fetchAuditReport(): Promise<TwAuditReport> {
  const res = await fetch(`${QUANT_API_BASE}/api/audit/report`, { cache: 'no-store' });
  if (!res.ok) throw new Error(`Audit API failed (${res.status})`);
  return res.json();
}

export interface PaperStopHistoryItem {
  time: string;
  old_stop: number;
  new_stop: number;
  reason: string;
}

export interface PaperPosition {
  symbol: string;
  name: string;
  shares: number;
  entry_date: string;
  entry_price: number;
  current_price: number;
  entry_cost: number;
  entry_atr: number;
  trail_stop: number;
  max_price_seen: number;
  hold_days: number;
  quote_time?: string;
  market_value?: number;
  unrealized_pnl?: number;
  unrealized_pct?: number;
  stop_distance_pct?: number;
  today_stop_price?: number;
  today_catastrophe_stop?: number;
  today_ratchet_trigger?: number;
  today_breakeven_price?: number;
  today_target_price?: number;
  today_trail_mult?: number;
  stop_history?: PaperStopHistoryItem[];
}

export interface PaperTrade {
  symbol: string;
  name: string;
  entry_date: string;
  exit_date: string;
  entry_price: number;
  exit_price: number;
  shares: number;
  hold_days: number;
  net_pnl: number;
  return_pct: number;
  exit_reason: string;
}

export interface PaperSnapshotHolding {
  symbol: string;
  name: string;
  shares: number;
  entry_price: number;
  current_price: number;
  return_pct: number;
}

export interface PaperSnapshotClosedTrade {
  symbol: string;
  name: string;
  shares: number;
  entry_price: number;
  exit_price: number;
  return_pct: number;
  exit_reason: string;
}

export interface PaperSnapshot {
  date: string;
  timestamp: string;
  equity: number;
  cash: number;
  invested_value: number;
  daily_return_pct: number;
  cum_return_pct: number;
  breadth_pct: number | null;
  open_count: number;
  holdings?: PaperSnapshotHolding[];
  closed_trades?: PaperSnapshotClosedTrade[];
}

export interface PaperOptimizationNote {
  timestamp: string;
  day_no: number;
  breadth_pct: number;
  equity: number;
  cum_return_pct: number;
  diagnosis: string;
  recommendation: string;
}

export interface PaperBuyWatchItem {
  symbol: string;
  name: string;
  sector_name?: string;
  sector_rank_pct?: number;
  ret60_rank_pct?: number;
  vol_surge?: number;
  trust_20d_ratio_pct?: number;
  planned_weight_pct?: number;
  atr_pct?: number;
  signal_close: number;
  max_entry_price: number;
  atr: number;
  planned_shares: number;
  preset_stop_price: number;
  preset_ratchet_price: number;
  preset_target_price: number;
  hist_win_rate_pct: number;
  wilson_lb_pct: number;
  hist_trades: number;
  hist_pf: number;
  score: number;
  next_earnings?: string | null;
  entry_rule: string;
}

export interface PaperExitWatchRule {
  symbol: string;
  name: string;
  hold_days: number;
  max_hold_days: number;
  hard_stop_price: number;
  catastrophe_stop_price?: number;
  ratchet_trigger_price: number;
  breakeven_lock_price: number;
  target_profit_price: number;
  ema10_revert_price: number;
  rule_summary: string;
}

export interface PaperTomorrowPlan {
  analysis_close_date: string | null;
  generated_at: string | null;
  market_breadth_pct: number | null;
  allow_new_entries: boolean;
  bear_defense_active?: boolean;
  trust_filter_active?: boolean;
  buy_watchlist: PaperBuyWatchItem[];
  exit_watch_rules: PaperExitWatchRule[];
}

export interface PaperTradingState {
  initialized: boolean;
  market?: MarketScope;
  currency?: 'NTD' | 'USD';
  strategy_mode?: 'wave_compound' | 'defensive_short';
  initial_capital: number;
  cash: number;
  target_days: number;
  odd_lot: boolean;
  max_positions: number;
  top_n: number;
  hot_sector_filter?: boolean;
  started_at: string | null;
  last_updated: string | null;
  day_count: number;
  status: string;
  latest_breadth_pct: number | null;
  positions: PaperPosition[];
  trades: PaperTrade[];
  daily_snapshots: PaperSnapshot[];
  optimization_log: PaperOptimizationNote[];
  tomorrow_plan?: PaperTomorrowPlan;
  summary?: {
    equity: number;
    cash: number;
    invested_value: number;
    realized_pnl: number;
    unrealized_pnl: number;
    cum_return_pct: number;
    daily_return_pct: number;
    win_rate_pct: number;
    total_trades: number;
    open_count: number;
    days_completed: number;
    target_days: number;
    lw_risk?: {
      ann_vol_pct: number;
      diversification_ratio: number;
      assets: number;
    };
    statistical_audit?: {
      total_trades: number;
      wins: number;
      win_rate_pct: number;
      wilson_lb_pct: number;
      binomial_p_value: number;
      mean_return_pct: number;
      std_return_pct: number;
      t_stat: number;
      t_p_value: number;
      fdr_p_value: number;
      total_trials: number;
      boot_ci_low_pct: number;
      boot_ci_high_pct: number;
      significant_at_5pct: boolean;
    };
    sealed_oos_benchmark?: {
      market: string;
      period: string;
      cagr_pct?: number;
      sharpe?: number;
      max_drawdown_pct?: number;
      win_rate_pct?: number;
      profit_factor?: number;
      wilson_lb_pct?: number;
      binomial_p_value?: number;
      t_stat?: number;
      t_p_value?: number;
      fdr_p_value?: number;
      boot_ci_low_pct?: number;
      boot_ci_high_pct?: number;
      total_trades?: number;
      significant_at_5pct?: boolean;
    } | null;
  };
  auto_schedule?: {
    enabled: boolean;
    market_tz: string;
    trigger_local: string;
    next_run_taipei: string;
    is_market_open_now: boolean;
    should_run_post_close?: boolean;
    last_auto_market_date?: string | null;
    last_auto_run_at?: string | null;
  };
}

export async function fetchPaperState(refresh = false, market: MarketScope = 'tw'): Promise<PaperTradingState> {
  const res = await fetch(`${QUANT_API_BASE}/api/paper/state?market=${market}&refresh=${refresh}`, { cache: 'no-store' });
  if (!res.ok) throw new Error(`讀取模擬帳戶失敗 (${res.status})`);
  return res.json();
}

export async function startPaperChallenge(params: {
  initial_capital: number;
  target_days: number;
  odd_lot: boolean;
  top_n: number;
  hot_sector_filter?: boolean;
  strategy_mode?: 'wave_compound' | 'defensive_short';
  market?: MarketScope;
}): Promise<PaperTradingState> {
  const res = await fetch(`${QUANT_API_BASE}/api/paper/start`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...params, auto_run_day1: true }),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `啟動模擬失敗 (${res.status})`);
  return data;
}

export async function stepPaperChallenge(market: MarketScope = 'tw'): Promise<PaperTradingState> {
  const res = await fetch(`${QUANT_API_BASE}/api/paper/step`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ market }),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `執行今日策略失敗 (${res.status})`);
  return data;
}

export async function togglePaperAutoSchedule(enabled: boolean, market: MarketScope = 'tw'): Promise<PaperTradingState> {
  const res = await fetch(`${QUANT_API_BASE}/api/paper/schedule`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ enabled, market }),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `切換自動排程失敗 (${res.status})`);
  return data;
}

export async function adjustPaperStop(
  symbol: string,
  new_stop: number,
  reason: string,
  market: MarketScope = 'tw',
): Promise<PaperTradingState> {
  const res = await fetch(`${QUANT_API_BASE}/api/paper/adjust-stop`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ symbol, new_stop, reason, market }),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `調整停損失敗 (${res.status})`);
  return data;
}

export async function closePaperPosition(symbol: string, market: MarketScope = 'tw'): Promise<PaperTradingState> {
  const res = await fetch(`${QUANT_API_BASE}/api/paper/close`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ symbol, market }),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `手動平倉失敗 (${res.status})`);
  return data;
}

export interface ReplayTrade {
  symbol: string;
  name: string;
  sector: string;
  entry_date: string;
  exit_date: string;
  entry_price: number;
  exit_price: number;
  shares: number;
  hold_days: number;
  net_pnl: number;
  return_pct: number;
  exit_reason: string;
}

export interface ReplayStockChart {
  symbol: string;
  name: string;
  sector: string;
  trade_count: number;
  win_count: number;
  net_pnl: number;
  candles: TwCandle[];
  markers: TwMarker[];
  stop_line: TwLinePoint[];
  trades: ReplayTrade[];
}

export interface ReplayMetrics {
  final_equity: number;
  total_return_pct: number;
  cagr_pct: number;
  sharpe: number;
  max_drawdown_pct: number;
  win_rate_pct: number;
  wilson_lb_pct: number;
  profit_factor: number;
  total_trades: number;
  avg_exposure_pct: number;
  initial_capital: number;
  odd_lot: boolean;
  mode?: string;
  market?: MarketScope;
  currency?: 'NTD' | 'USD';
  open_count: number;
  start_date: string;
  end_date: string;
}

export interface Replay2026Result {
  metrics: ReplayMetrics;
  comparison_other_lot_mode: ReplayMetrics;
  comparison_other_strategy_mode?: ReplayMetrics;
  equity_curve: { time: string; equity: number; exposure_pct: number; breadth_pct: number }[];
  trades: ReplayTrade[];
  open_positions: { symbol: string; name: string; entry_date: string; entry_price: number; last_price: number; shares: number }[];
  stock_charts: ReplayStockChart[];
}

export async function fetchReplay2026(params: {
  initial_capital?: number;
  odd_lot?: boolean;
  start_date?: string;
  mode?: 'wave_compound' | 'defensive_short';
  market?: MarketScope;
} = {}): Promise<Replay2026Result> {
  const mkt = params.market ?? 'tw';
  const qs = new URLSearchParams({
    market: mkt,
    initial_capital: String(params.initial_capital ?? (mkt === 'us' ? 10000 : 100000)),
    odd_lot: String(params.odd_lot ?? true),
    start_date: params.start_date ?? '2026-01-01',
    mode: params.mode ?? 'wave_compound',
  });
  const res = await fetch(`${QUANT_API_BASE}/api/replay/2026?${qs.toString()}`, { cache: 'no-store' });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `讀取 2026 回放失敗 (${res.status})`);
  return data;
}
