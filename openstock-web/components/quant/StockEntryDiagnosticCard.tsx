'use client';

import { useState } from 'react';
import type { MarketScope, TwStockEntryDiagnostic } from '@/lib/tw-quant';
import { cn } from '@/lib/utils';

interface Props {
  symbol: string;
  name?: string;
  diagnostic: TwStockEntryDiagnostic;
  market: MarketScope;
}

export default function StockEntryDiagnosticCard({ symbol, name, diagnostic, market }: Props) {
  const isUs = market === 'us';
  const fmtPx = (v: number) => (isUs ? `$${v.toFixed(2)}` : `${v.toFixed(2)} 元`);
  const displayTitle = name && name !== symbol ? `${symbol} ${name}` : symbol;
  const fwd = diagnostic.buy_now_forward;
  const plan = diagnostic.buy_now_plan;
  const bo = diagnostic.breakout_diagnostic;
  const [track, setTrack] = useState<'pullback' | 'breakout'>(
    !isUs && bo && bo.passed_checks > diagnostic.passed_checks ? 'breakout' : 'pullback',
  );

  const activeChecks = track === 'breakout' && bo ? bo.checks : diagnostic.checks;
  const activeRate = track === 'breakout' && bo ? bo.pass_rate_pct : diagnostic.pass_rate_pct;

  const toneClass =
    diagnostic.verdict_tone === 'up'
      ? 'is-up'
      : diagnostic.verdict_tone === 'warn'
        ? 'is-warn'
        : 'is-down';

  const borderTone =
    diagnostic.verdict_tone === 'up'
      ? 'border-l-up'
      : diagnostic.verdict_tone === 'warn'
        ? 'border-l-warn'
        : 'border-l-down';

  return (
    <div className={cn('flex flex-col gap-3 rounded-[12px] border border-line border-l-4 bg-canvas/90 p-3.5', borderTone)}>
      {/* 1. Dual-Track Structure Pass Rate (Pullback + Breakout B5) + Verdict */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setTrack('pullback')}
            className={cn(
              'pill cursor-pointer font-bold transition-all',
              diagnostic.pass_rate_pct >= 80 ? 'is-up' : diagnostic.pass_rate_pct >= 50 ? 'is-warn' : 'is-down',
              track === 'pullback' && 'ring-2 ring-brand/70',
            )}
          >
            回踩達標 {diagnostic.passed_checks}/{diagnostic.total_checks}（{diagnostic.pass_rate_pct.toFixed(0)}%）
          </button>
          {bo && (
            <button
              type="button"
              onClick={() => setTrack('breakout')}
              className={cn(
                'pill cursor-pointer font-bold transition-all',
                bo.pass_rate_pct >= 80 ? 'is-up' : bo.pass_rate_pct >= 50 ? 'is-warn' : 'is-down',
                track === 'breakout' && 'ring-2 ring-brand/70',
              )}
            >
              🚀 起爆突破 B5 {bo.passed_checks}/{bo.total_checks}（{bo.pass_rate_pct.toFixed(0)}%）
            </button>
          )}
          <span className={cn('pill', toneClass)}>{diagnostic.verdict}</span>
          {diagnostic.market_breadth_pct != null && (
            <span className={cn('pill text-[11px]', diagnostic.breadth_gate_blocked ? 'is-down' : 'is-up')}>
              大盤廣度 {diagnostic.market_breadth_pct.toFixed(1)}%
            </span>
          )}
        </div>
        <span className="mono text-xs text-muted-foreground">
          <strong className="text-foreground">{displayTitle}</strong> 參考現價 <strong className="text-foreground">{fmtPx(plan.reference_price)}</strong>（ATR {plan.atr_pct.toFixed(2)}%）
        </span>
      </div>

      {/* Progress Bar + Verdict Explanation */}
      <div className="flex flex-col gap-1.5">
        <div className="h-1.5 w-full overflow-hidden rounded-full bg-hover">
          <div
            className={cn(
              'h-full rounded-full transition-all',
              activeRate >= 80 ? 'bg-up' : activeRate >= 50 ? 'bg-warn' : 'bg-down',
            )}
            style={{ width: `${Math.min(100, Math.max(4, activeRate))}%` }}
          />
        </div>
        <p className="text-xs text-muted-foreground">
          {diagnostic.verdict_reason}
          {bo && (
            <span className="ms-1.5 text-[11px] text-faint">
              （目前檢視：{track === 'breakout' ? '🚀 B5 強勢起爆突破 6 項檢核 · 需大盤廣度≥55%' : '📉 多頭回踩買點 6 項檢核 · 需大盤廣度≥40%'}）
            </span>
          )}
        </p>
      </div>

      {/* 6-Item Structure Checklist (Switchable Pullback vs Breakout B5) */}
      <div className="grid gap-1.5 sm:grid-cols-2 lg:grid-cols-3">
        {activeChecks.map((chk) => (
          <div
            key={chk.label}
            className={cn(
              'flex flex-col gap-0.5 rounded-[8px] border px-2.5 py-1.5 text-xs',
              chk.passed ? 'border-up/30 bg-up/5' : 'border-down/25 bg-down/5',
            )}
          >
            <div className="flex items-center justify-between gap-1">
              <span className="font-semibold text-foreground">
                {chk.passed ? '✓' : '✗'} {chk.label}
              </span>
              <span className={cn('text-[10.5px] font-semibold', chk.passed ? 'text-up' : 'text-down')}>
                {chk.passed ? '達標' : '未達'}
              </span>
            </div>
            <span className="mono text-[11px] text-muted-foreground">{chk.value}</span>
            <span className="text-[10px] text-faint">門檻：{chk.threshold}</span>
          </div>
        ))}
      </div>

      {/* 2. Buy-Now Condition-Matched Forward Win Rate vs Strategy Entry */}
      <div className="rounded-[10px] border border-line bg-surface p-3">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-bold text-foreground">
            若現在以 {fmtPx(plan.reference_price)} 直接買進的歷史勝率（已扣來回成本 {fwd.round_trip_cost_pct}%）
          </span>
          <span className="text-[11px] text-faint">
            目前位階：{fwd.state_label} · 歷史同位階樣本 {fwd.sample_count} 次
          </span>
        </div>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-[8px] border border-line bg-canvas p-2.5">
            <span className="kicker">現價買進・5 日勝率</span>
            <div className="mt-1 flex items-baseline gap-1.5">
              <span className={cn('num text-base font-bold', fwd.fwd_5d_win_rate_pct >= 55 ? 'text-up' : fwd.fwd_5d_win_rate_pct >= 45 ? 'text-warn' : 'text-down')}>
                {fwd.sample_count > 0 ? `${fwd.fwd_5d_win_rate_pct.toFixed(1)}%` : '樣本不足'}
              </span>
              {fwd.sample_count > 0 && (
                <span className={cn('mono text-[11px]', fwd.fwd_5d_avg_return_pct >= 0 ? 'text-up' : 'text-down')}>
                  均 {fwd.fwd_5d_avg_return_pct >= 0 ? '+' : ''}{fwd.fwd_5d_avg_return_pct.toFixed(2)}%
                </span>
              )}
            </div>
          </div>
          <div className="rounded-[8px] border border-line bg-canvas p-2.5">
            <span className="kicker">現價買進・10 日勝率</span>
            <div className="mt-1 flex items-baseline gap-1.5">
              <span className={cn('num text-base font-bold', fwd.fwd_10d_win_rate_pct >= 55 ? 'text-up' : fwd.fwd_10d_win_rate_pct >= 45 ? 'text-warn' : 'text-down')}>
                {fwd.sample_count > 0 ? `${fwd.fwd_10d_win_rate_pct.toFixed(1)}%` : '樣本不足'}
              </span>
              {fwd.sample_count > 0 && (
                <span className={cn('mono text-[11px]', fwd.fwd_10d_avg_return_pct >= 0 ? 'text-up' : 'text-down')}>
                  均 {fwd.fwd_10d_avg_return_pct >= 0 ? '+' : ''}{fwd.fwd_10d_avg_return_pct.toFixed(2)}%
                </span>
              )}
            </div>
            {fwd.sample_count > 0 && (
              <span className="text-[10.5px] text-faint">95% 信賴下界 {fwd.fwd_10d_wilson_lb_pct.toFixed(1)}%</span>
            )}
          </div>
          <div className="rounded-[8px] border border-line bg-canvas p-2.5">
            <span className="kicker">現價買進・20 日勝率</span>
            <div className="mt-1 flex items-baseline gap-1.5">
              <span className={cn('num text-base font-bold', fwd.fwd_20d_win_rate_pct >= 55 ? 'text-up' : fwd.fwd_20d_win_rate_pct >= 45 ? 'text-warn' : 'text-down')}>
                {fwd.sample_count > 0 ? `${fwd.fwd_20d_win_rate_pct.toFixed(1)}%` : '樣本不足'}
              </span>
              {fwd.sample_count > 0 && (
                <span className={cn('mono text-[11px]', fwd.fwd_20d_avg_return_pct >= 0 ? 'text-up' : 'text-down')}>
                  均 {fwd.fwd_20d_avg_return_pct >= 0 ? '+' : ''}{fwd.fwd_20d_avg_return_pct.toFixed(2)}%
                </span>
              )}
            </div>
          </div>
          <div className="rounded-[8px] border border-brand/30 bg-brand-soft/15 p-2.5">
            <span className="kicker text-brand-ink">對比：等策略訊號進場</span>
            <div className="mt-1 flex items-baseline gap-1.5">
              <span className={cn('num text-base font-bold', plan.strategy_win_rate_pct >= 50 ? 'text-up' : 'text-down')}>
                {plan.strategy_win_rate_pct.toFixed(1)}%
              </span>
              <span className="mono text-[11px] text-muted-foreground">
                PF {plan.strategy_profit_factor.toFixed(2)} · {plan.strategy_trades}筆
              </span>
            </div>
            <span className="text-[10.5px] text-faint">
              樣本外 {plan.strategy_oos_win_rate_pct.toFixed(0)}% · 下界 {plan.strategy_wilson_lb_pct.toFixed(1)}%
            </span>
          </div>
        </div>
      </div>

      {/* 3. Risk/Reward Stop & Target Blueprint if Buying Now */}
      <div className="grid gap-2 text-xs sm:grid-cols-2 lg:grid-cols-5">
        <div className="rounded-[8px] border border-down/30 bg-down/5 px-2.5 py-2">
          <span className="text-[10.5px] text-faint">收盤停損線 (-2.2 ATR)</span>
          <p className="mono font-bold text-down">
            {fmtPx(plan.stop_loss_price)} <span className="text-[11px]">({plan.stop_loss_pct.toFixed(1)}%)</span>
          </p>
        </div>
        <div className="rounded-[8px] border border-down/30 bg-down/5 px-2.5 py-2">
          <span className="text-[10.5px] text-faint">盤中急崩止血 (-3.0 ATR)</span>
          <p className="mono font-bold text-down">
            {fmtPx(plan.catastrophe_stop_price)} <span className="text-[11px]">({plan.catastrophe_stop_pct.toFixed(1)}%)</span>
          </p>
        </div>
        <div className="rounded-[8px] border border-warn/30 bg-warn/5 px-2.5 py-2">
          <span className="text-[10.5px] text-faint">保本啟動價 (+{isUs ? '0.9' : '1.2'} ATR)</span>
          <p className="mono font-bold text-warn">
            {fmtPx(plan.breakeven_trigger_price)} <span className="text-[11px]">(+{plan.breakeven_trigger_pct.toFixed(1)}%)</span>
          </p>
        </div>
        <div className="rounded-[8px] border border-up/30 bg-up/5 px-2.5 py-2">
          <span className="text-[10.5px] text-faint">波段目標參考 (+2.0 ATR)</span>
          <p className="mono font-bold text-up">
            {fmtPx(plan.target_2atr_price)} <span className="text-[11px]">(+{plan.target_2atr_pct.toFixed(1)}%)</span>
          </p>
        </div>
        <div className="rounded-[8px] border border-line bg-surface px-2.5 py-2">
          <span className="text-[10.5px] text-faint">建議單槽現股倉位</span>
          <p className="mono font-bold text-brand-ink">
            {plan.suggested_position_pct}% <span className="text-[10.5px] font-normal text-faint">({isUs ? '美股 A1 1x' : '台股三引擎 1x'})</span>
          </p>
        </div>
      </div>
    </div>
  );
}
