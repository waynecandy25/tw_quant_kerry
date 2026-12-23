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
  { symbol: 'TQQQ', name: 'ProShares UltraPro QQQ 3x', exchange: 'NASDAQ' },
  { symbol: 'QLD', name: 'ProShares Ultra QQQ 2x', exchange: 'NYSE' },
  { symbol: 'SOXL', name: 'Direxion 半導體 3x ETF', exchange: 'NYSE' },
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
  return /^\d{4,6}[A-Z]?(\.(TW|TWO))?$/i.test(symbol.trim());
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
  MOM_3ATR_TRAIL: '長線動能3ATR移動停利',
  MOM_BIWEEKLY_ROTATE: '長線動能雙週調倉輪動',
  MED_25ATR_TRAIL: '中線量化2.5ATR移動停利',
  MED_BREADTH_40: '大盤廣度<40%避險退場',
  MED_TIME_EXIT: '中線量化28天換血',
  BO_3ATR_TRAIL: '突破起爆3ATR移動停利',
  BO_BREADTH_40: '大盤廣度<40%突破避險退場',
  CATASTROPHE_STOP_3ATR: '盤中-3ATR急崩止血',
  CATASTROPHE_3ATR: '盤中-3ATR急崩止血',
  TIME_EXIT: '持有期滿出場',
  CHANDELIER_STOP: '吊燈移動停損',
  TIME_STOP: '時間停損換血',
  MACRO_RISK_OFF: '系統風險撤退',
  QQQ_SWEEP_TO_STOCK: '宏觀閒置停泊切換個股',
  QQQ_SWEEP_MACRO_OFF: '跨資產宏觀轉弱撤回現金',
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

export interface TwQuantSummary {
  adx_14: number;
  di_spread: number;
  cmf_20: number;
  obv_slope_20: number;
  mfi_14: number;
  dist_52w_high_pct: number;
  bb_kc_ratio: number;
  sharpe_mom_60: number;
  ret60_pct: number;
}

export interface TwStockAnalysis {
  symbol: string;
  name?: string;
  market?: MarketScope;
  horizon: 'short' | 'medium' | 'long';
  horizon_label: string;
  best_horizon: 'short' | 'medium' | 'long';
  horizon_comparison: TwHorizonComparisonRow[];
  quant_summary?: TwQuantSummary;
  live_quote: TwLiveQuote | null;
  entry_diagnostic?: TwStockEntryDiagnostic;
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

export interface TwStockEntryCheck {
  label: string;
  passed: boolean;
  value: string;
  threshold: string;
}

export interface TwStockEntryDiagnostic {
  passed_checks: number;
  total_checks: number;
  pass_rate_pct: number;
  checks: TwStockEntryCheck[];
  breakout_diagnostic?: {
    passed_checks: number;
    total_checks: number;
    pass_rate_pct: number;
    triggered: boolean;
    breadth_ok: boolean;
    checks: TwStockEntryCheck[];
  };
  market_breadth_pct: number | null;
  breadth_gate_blocked: boolean;
  verdict: string;
  verdict_tone: 'up' | 'warn' | 'down';
  verdict_reason: string;
  buy_now_forward: {
    state_label: string;
    sample_count: number;
    fwd_5d_win_rate_pct: number;
    fwd_5d_avg_return_pct: number;
    fwd_10d_win_rate_pct: number;
    fwd_10d_avg_return_pct: number;
    fwd_10d_wilson_lb_pct: number;
    fwd_20d_win_rate_pct: number;
    fwd_20d_avg_return_pct: number;
    round_trip_cost_pct: number;
  };
  buy_now_plan: {
    reference_price: number;
    atr: number;
    atr_pct: number;
    stop_loss_price: number;
    stop_loss_pct: number;
    catastrophe_stop_price: number;
    catastrophe_stop_pct: number;
    breakeven_trigger_price: number;
    breakeven_trigger_pct: number;
    target_2atr_price: number;
    target_2atr_pct: number;
    suggested_position_pct: number;
    strategy_win_rate_pct: number;
    strategy_oos_win_rate_pct: number;
    strategy_wilson_lb_pct: number;
    strategy_trades: number;
    strategy_profit_factor: number;
  };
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

export type TwScreenSortMode = 'return_priority' | 'win_rate';

export interface TwScreenedStock {
  symbol: string;
  name: string;
  sector_name?: string;
  best_horizon: 'short' | 'medium' | 'long';
  horizon_label: string;
  win_rate_pct: number;
  oos_win_rate_pct: number;
  wilson_lb_pct: number;
  total_trades: number;
  profit_factor: number;
  cagr_pct: number;
  total_return_pct?: number;
  sharpe?: number;
  return_priority_score?: number;
  ret60_pct?: number;
  adx_14?: number;
  cmf_20?: number;
  obv_slope_20?: number;
  mfi_14?: number;
  dist_52w_high_pct?: number;
  bb_kc_ratio?: number;
  sharpe_mom_60?: number;
  max_drawdown_pct: number;
  avg_hold_days: number;
  live_price: number | null;
  live_change_pct: number | null;
  next_action: TwRecommendation | null;
  open_position: TwOpenPosition | null;
}

export interface TwNearMissCandidate {
  symbol: string;
  name: string;
  sector_name?: string;
  best_horizon: 'short' | 'medium' | 'long';
  close: number;
  passed_checks: number;
  total_checks: number;
  missing_reasons: string[];
  win_rate_pct: number;
  wilson_lb_pct: number;
  total_trades: number;
  adx_14: number;
  cmf_20: number;
  dist_52w_high_pct: number;
  rsi_3: number;
}

export interface TwScreenResult {
  scanned_count: number;
  qualified_count: number;
  sort_by?: TwScreenSortMode;
  market_breadth_pct?: number;
  breadth_gate_blocked?: boolean;
  analysis_close_date?: string | null;
  near_miss_candidates?: TwNearMissCandidate[];
  best_overall_horizon: 'short' | 'medium' | 'long';
  horizon_summary: TwHorizonSummary[];
  qualified_stocks: TwScreenedStock[];
  portfolio_metrics: TwBacktestMetrics;
  portfolio_equity_curve: { time: string; equity: number }[];
  walkforward_metrics?: TwBacktestMetrics;
  walkforward_equity_curve?: { time: string; equity: number }[];
}

export interface StockSearchItem {
  symbol: string;
  name: string;
  sector: string;
  market: string;
  scope?: MarketScope;
  fuzzy?: boolean;
}

export class StockAnalysisError extends Error {
  suggestions: StockSearchItem[];

  constructor(message: string, suggestions: StockSearchItem[] = []) {
    super(message);
    this.name = 'StockAnalysisError';
    this.suggestions = suggestions;
  }
}

export async function searchQuantStocks(query: string, market: MarketScope = 'us', limit = 10): Promise<StockSearchItem[]> {
  try {
    const res = await fetch(
      `${QUANT_API_BASE}/api/stocks/search?market=${market}&q=${encodeURIComponent(query)}&limit=${limit}`,
      { cache: 'no-store' },
    );
    if (!res.ok) return [];
    const data = await res.json();
    return data.items ?? [];
  } catch {
    return [];
  }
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
  const trimmed = symbol.trim();
  const inferredMkt: MarketScope = isTaiwanSymbol(trimmed)
    ? 'tw'
    : /^[A-Za-z][A-Za-z0-9.-]{0,6}$/.test(trimmed)
      ? 'us'
      : (market ?? 'us');
  const res = await fetch(
    `${QUANT_API_BASE}/api/stock/${encodeURIComponent(trimmed)}/analysis?market=${inferredMkt}&years=${years}&horizon=${horizon}&live=true`,
    { cache: 'no-store' },
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new StockAnalysisError(
      err.error || `Analysis API failed (${res.status})`,
      Array.isArray(err.suggestions) ? err.suggestions : [],
    );
  }
  return res.json();
}

export async function screenHighWinrateUniverse(params: {
  top_n?: number;
  years?: number;
  min_win_rate_pct?: number;
  horizon?: TwHorizonType;
  market?: MarketScope;
  sort_by?: TwScreenSortMode;
  force_refresh?: boolean;
}): Promise<TwScreenResult> {
  let res: Response;
  try {
    res = await fetch(`${QUANT_API_BASE}/api/strategy/screen`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(params),
    });
  } catch {
    throw new Error(`無法連線至量化引擎 (${QUANT_API_BASE})，請確認後端 uvicorn 服務運行中`);
  }
  const rawText = await res.text();
  let payload: Record<string, unknown> = {};
  try {
    payload = rawText ? (JSON.parse(rawText) as Record<string, unknown>) : {};
  } catch {
    throw new Error(`後端回應異常 (${res.status})：${rawText.slice(0, 120) || '空白回應'}`);
  }
  if (!res.ok) {
    throw new Error(typeof payload.error === 'string' ? payload.error : `掃描 API 錯誤 (${res.status})`);
  }
  return payload as unknown as TwScreenResult;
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

export type PaperSizingMode = 'inv_atr_mild' | 'equal';

export interface PaperAllocationProfile {
  market: MarketScope;
  initial_capital: number;
  recommended_strategy_mode: 'tri_engine' | 'dual_engine' | 'wave_compound' | 'defensive_short';
  recommended_sizing_mode: PaperSizingMode;
  recommended_odd_lot: boolean;
  recommended_fractional: boolean;
  recommended_max_positions: number;
  base_slot_weight_pct: number;
  est_slot_amount: number;
  slot_amount_range: [number, number];
  tqqq_sweep_pct: number;
  headline: string;
  rationale: string;
  backtest_badge: string;
}

export interface PaperStockDailyPnl {
  symbol: string;
  name: string;
  sleeve: string;
  sleeve_label: string;
  status: 'HOLD' | 'NEW_BUY' | 'CLOSED';
  shares: number;
  entry_price: number;
  prev_price: number;
  price: number;
  market_value: number;
  weight_pct: number;
  today_pnl: number;
  today_return_pct: number;
  contribution_pct: number;
  unrealized_pnl: number;
  unrealized_pct: number;
  realized_pnl?: number | null;
  realized_pct?: number | null;
  exit_reason?: string;
  stop_distance_pct: number;
}

export interface PaperPosition {
  symbol: string;
  name: string;
  sleeve?: string;
  shares: number;
  entry_date: string;
  entry_price: number;
  prev_close_price?: number | null;
  current_price: number;
  entry_cost: number;
  entry_atr: number;
  trail_stop: number;
  max_price_seen: number;
  hold_days: number;
  quote_time?: string;
  market_value?: number;
  weight_pct?: number;
  today_pnl?: number;
  today_return_pct?: number;
  contribution_pct?: number;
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
  prev_equity?: number;
  daily_pnl?: number;
  equity_delta?: number;
  accounting_gap?: number;
  daily_return_pct: number;
  cum_return_pct: number;
  breadth_pct: number | null;
  open_count: number;
  holdings?: PaperSnapshotHolding[];
  closed_trades?: PaperSnapshotClosedTrade[];
  stock_pnl_breakdown?: PaperStockDailyPnl[];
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
  sleeve?: string;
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

export interface PaperRecommendedCandidate {
  symbol: string;
  name: string;
  sector_name: string;
  close: number;
  atr: number;
  atr_pct: number;
  planned_weight_pct: number;
  planned_shares: number;
  preset_stop_price: number;
  catastrophe_stop_price: number;
  preset_ratchet_price: number;
  pullback_passed: number;
  pullback_total: number;
  pullback_rate_pct: number;
  breakout_passed: number;
  breakout_total: number;
  breakout_rate_pct: number;
  best_track: 'pullback' | 'breakout';
  passed_checks: string[];
  missing_checks: string[];
  verdict: string;
  verdict_tone: 'up' | 'warn' | 'down';
  adx_14: number;
  cmf_20: number;
  dist_52w_high_pct: number;
  rsi_3: number;
}

export interface PaperSoxLeadSignal {
  available: boolean;
  early_b5_active: boolean;
  sox_date: string | null;
  sox_close: number | null;
  sox_ret20_pct: number | null;
  sox_above_ema20: boolean;
  effective_b5_breadth_min: number;
}

export interface PaperUsMacroSweep {
  available: boolean;
  sweep_active: boolean;
  etf_symbol?: string;
  qqq_ok: boolean;
  credit_ok: boolean;
  vix_ok: boolean;
  breadth_ok: boolean;
  vix: number | null;
  vix_ratio: number | null;
  qqq_close: number | null;
  tqqq_close?: number | null;
  sweep_frac_pct: number;
}

export interface PaperTomorrowPlan {
  analysis_close_date: string | null;
  generated_at: string | null;
  market_breadth_pct: number | null;
  allow_new_entries: boolean;
  bear_defense_active?: boolean;
  trust_filter_active?: boolean;
  sox_lead_signal?: PaperSoxLeadSignal | null;
  us_macro_sweep?: PaperUsMacroSweep | null;
  buy_watchlist: PaperBuyWatchItem[];
  recommended_candidates?: PaperRecommendedCandidate[];
  exit_watch_rules: PaperExitWatchRule[];
}

export interface PaperTradingState {
  initialized: boolean;
  market?: MarketScope;
  currency?: 'NTD' | 'USD';
  strategy_mode?: 'tri_engine' | 'dual_engine' | 'wave_compound' | 'defensive_short';
  initial_capital: number;
  cash: number;
  target_days: number;
  odd_lot: boolean;
  fractional?: boolean;
  sizing_mode?: PaperSizingMode;
  allocation_profile?: PaperAllocationProfile;
  replay_start_date?: string | null;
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
  today_stock_pnl?: PaperStockDailyPnl[];
  optimization_log: PaperOptimizationNote[];
  tomorrow_plan?: PaperTomorrowPlan;
  summary?: {
    equity: number;
    cash: number;
    invested_value: number;
    realized_pnl: number;
    unrealized_pnl: number;
    daily_pnl?: number;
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
  auto_ai_review_enabled?: boolean;
  ai_reviews?: Array<{
    review_key: string;
    market?: MarketScope;
    close_date: string;
    timestamp: string;
    status: string;
    trigger_reasons: string[];
    daily_return_pct?: number;
    cum_return_pct?: number;
    verdict: string;
    summary: string;
    missed_gainers: Array<{
      symbol: string;
      name: string;
      sector?: string;
      gain_pct: number;
      prev_close: number;
      close: number;
      prev_signal: boolean;
      reasons: string[];
    }>;
  }>;
}

export async function fetchPaperState(refresh = false, market: MarketScope = 'tw'): Promise<PaperTradingState> {
  const res = await fetch(`${QUANT_API_BASE}/api/paper/state?market=${market}&refresh=${refresh}`, { cache: 'no-store' });
  if (!res.ok) throw new Error(`讀取模擬帳戶失敗 (${res.status})`);
  return res.json();
}

export async function fetchPaperAllocationAdvice(
  market: MarketScope,
  capital: number,
): Promise<PaperAllocationProfile | null> {
  try {
    const res = await fetch(
      `${QUANT_API_BASE}/api/paper/recommend-allocation?market=${market}&capital=${encodeURIComponent(String(capital))}`,
      { cache: 'no-store' },
    );
    if (!res.ok) return null;
    return res.json();
  } catch {
    return null;
  }
}

export async function startPaperChallenge(params: {
  initial_capital: number;
  target_days: number;
  odd_lot: boolean;
  fractional?: boolean;
  sizing_mode?: PaperSizingMode;
  top_n: number;
  hot_sector_filter?: boolean;
  strategy_mode?: 'tri_engine' | 'dual_engine' | 'wave_compound' | 'defensive_short';
  market?: MarketScope;
  start_date?: string | null;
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

export async function triggerPaperAiReview(market: MarketScope = 'tw'): Promise<PaperTradingState> {
  const res = await fetch(`${QUANT_API_BASE}/api/paper/ai-review`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ market }),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `呼叫 AI 分析失敗 (${res.status})`);
  return data;
}

export async function togglePaperAiAutoReview(enabled: boolean, market: MarketScope = 'tw'): Promise<PaperTradingState> {
  const res = await fetch(`${QUANT_API_BASE}/api/paper/ai-review`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ enabled, market }),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `切換 AI 自動檢討失敗 (${res.status})`);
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

export async function buyPaperPosition(
  symbol: string,
  market: MarketScope = 'tw',
  weight_pct?: number,
  sleeve?: string,
): Promise<PaperTradingState> {
  const res = await fetch(`${QUANT_API_BASE}/api/paper/buy`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ symbol, market, weight_pct, sleeve }),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `自主模擬買進失敗 (${res.status})`);
  return data;
}

export interface ReplayTrade {
  symbol: string;
  name: string;
  sector: string;
  sleeve?: string;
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
  mode?: 'tri_engine' | 'dual_engine' | 'wave_compound' | 'defensive_short';
  market?: MarketScope;
} = {}): Promise<Replay2026Result> {
  const mkt = params.market ?? 'tw';
  const qs = new URLSearchParams({
    market: mkt,
    initial_capital: String(params.initial_capital ?? (mkt === 'us' ? 10000 : 100000)),
    odd_lot: String(params.odd_lot ?? true),
    start_date: params.start_date ?? '2026-01-01',
    mode: params.mode ?? (mkt === 'us' ? 'wave_compound' : 'tri_engine'),
  });
  const res = await fetch(`${QUANT_API_BASE}/api/replay/2026?${qs.toString()}`, { cache: 'no-store' });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `讀取 2026 回放失敗 (${res.status})`);
  return data;
}

export interface TwDaytradeStrategyRow {
  name: string;
  total_return_pct: number;
  cagr_pct: number;
  sharpe: number;
  max_drawdown_pct: number;
  win_rate_pct: number;
  profit_factor: number;
  total_trades: number;
  avg_return_pct: number;
  is_win_rate_pct: number;
  oos_win_rate_pct: number;
  oos_pf: number;
}

export interface TwDaytradeNaiveBenchmark {
  name: string;
  trades: number;
  gross_avg_pct: number;
  net_avg_pct: number;
  win_rate_pct: number;
  verdict: string;
}

export interface TwDaytradeWatchItem {
  symbol: string;
  name: string;
  sector: string;
  last_close: number;
  prev_close: number;
  sma60: number;
  atr_pct: number;
  rsi2: number;
  live_open: number | null;
  live_price: number | null;
  live_gap_pct: number | null;
  trigger_price: number;
  trigger_price_35: number;
  trigger_price_40: number;
  trigger_price_z15?: number;
  stop_price: number;
  planned_shares: number;
  quote_time: string;
}

export interface TwDaytradeTrade {
  symbol: string;
  name: string;
  sector: string;
  date: string;
  gap_pct: number;
  entry_price: number;
  exit_price: number;
  shares: number;
  net_pnl: number;
  return_pct: number;
  exit_reason: string;
}

export interface TwDaytradeResult {
  config: {
    initial_capital: number;
    gap_threshold_pct: number;
    stop_pct: number;
    slippage_bps: number;
    exclude_summer_div: boolean;
    rsi2_cap: number | null;
    long_only: boolean;
  };
  metrics: {
    final_equity: number;
    total_return_pct: number;
    cagr_pct: number;
    sharpe: number;
    sortino: number;
    calmar: number;
    max_drawdown_pct: number;
    win_rate_pct: number;
    profit_factor: number;
    total_trades: number;
    avg_return_pct: number;
    wilson_lb_pct: number;
    p_value: number;
    round_trip_cost_pct: number;
  };
  yearly_returns: { year: number; return_pct: number; end_equity: number }[];
  is_audit: { trades: number; win_rate_pct: number; profit_factor: number; avg_return_pct: number };
  oos_audit: { trades: number; win_rate_pct: number; profit_factor: number; avg_return_pct: number };
  equity_curve: { time: string; equity: number; drawdown_pct: number }[];
  recent_trades: TwDaytradeTrade[];
  stock_charts: {
    symbol: string;
    name: string;
    sector: string;
    trade_count: number;
    win_count: number;
    net_pnl: number;
    candles: TwCandle[];
    markers: TwMarker[];
    trades: TwDaytradeTrade[];
  }[];
  strategy_matrix: TwDaytradeStrategyRow[];
  naive_benchmarks: TwDaytradeNaiveBenchmark[];
  live_desk: {
    eligible_sma60_count: number;
    triggered_today: TwDaytradeWatchItem[];
    premarket_watch: TwDaytradeWatchItem[];
  };
}

export async function fetchTwDaytradeAnalysis(params: {
  initial_capital?: number;
  gap_threshold_pct?: number;
  z_gap_threshold?: number | null;
  stop_pct?: number;
  slippage_bps?: number;
  exclude_summer_div?: boolean;
  rsi2_cap?: number | null;
} = {}): Promise<TwDaytradeResult> {
  const qs = new URLSearchParams({
    initial_capital: String(params.initial_capital ?? 1_000_000),
    gap_threshold_pct: String(params.gap_threshold_pct ?? -4.0),
    stop_pct: String(params.stop_pct ?? 0.0),
    slippage_bps: String(params.slippage_bps ?? 10.0),
    exclude_summer_div: String(params.exclude_summer_div ?? false),
  });
  if (params.z_gap_threshold != null) {
    qs.set('z_gap_threshold', String(params.z_gap_threshold));
  }
  if (params.rsi2_cap != null) {
    qs.set('rsi2_cap', String(params.rsi2_cap));
  }
  const res = await fetch(`${QUANT_API_BASE}/api/daytrade/analyze?${qs.toString()}`, { cache: 'no-store' });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `讀取台股當沖分析失敗 (${res.status})`);
  return data;
}
