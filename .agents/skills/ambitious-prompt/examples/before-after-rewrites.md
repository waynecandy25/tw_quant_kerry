# Before / After Prompt Rewrites (Ambitious Prompt Examples)

Use these patterns as calibration references when rewriting user prompts.

---

## Example 1 — Business Review / Churn (Acme Inc Pattern)

### Before (Speed-Only, Low Altitude, Shallow Depth)
> 幫我根據這份 Q3 報表整理一份季報簡報，並分析客戶流失率為什麼變高。

### After (Altitude + Depth + Range + Outside Judge)
- **Altitude**: Skip static slide filling → produce the 3 most urgent capital/headcount decisions AND design an early-warning system proven to catch problems earlier than quarterly reviews.
- **Depth**: Start from raw event/billing logs (not pre-aggregated slides), run survival/cohort modeling in Python, adversarially test the team's assumption ("churn is onboarding"), and validate a newly discovered leading signal on held-out Q3 data.
- **Range**:
  - *Verb*: "讓忙碌的決策者在 30 分鐘內看清因果並在不確定下重新配置資源"
  - *Crew (Methods)*: Data Scientist (Cox/cohort survival model) + Investigative Journalist (causal narrative & contradictions) + Short Seller / Forensic Accountant Red Team (hunt for hidden revenue recognition / cohort masking).
- **Outside Judge**: Out-of-time validation (train on Q1–Q2 logs, predict Q3 churn AUC/lift) + historical lead-time comparison (how many weeks earlier the new system would have flagged prior drops).

---

## Example 2 — Software Engineering / Performance & Reliability

### Before (Single Task, Timid Target)
> 幫我修這個頁面載入很慢（要 10 秒）的問題，順便修一下 log 裡的這個 crash。

### After (Altitude + Unreasonable Target + Automated Outside Judge)
- **Altitude**: Don't just patch one crash → wire crash-log triage + commit mapping + reproducible regression tests so this class of crash cannot ship again.
- **Depth**:
  - Raw inputs: Chrome DevTools trace / flamegraph, SQL `EXPLAIN ANALYZE`, bundle stats, raw crash stack traces.
  - Unreasonable target: Not `10s → 5s`, push for **`< 200ms` p95 interactive load** (or prove the exact physical/network floor preventing it).
  - Adversarial check: Verify whether the assumed bottleneck (frontend render vs DB query vs N+1 API waterfall) actually accounts for >80% of wall-clock latency in profiler data.
- **Range**:
  - *Crew (Methods)*: Systems Performance Engineer (flamegraph + critical-path elimination) + Database Internals Specialist (index/query plan) + SRE Chaos Tester (fault injection & regression harness).
- **Outside Judge**: Automated Lighthouse / Playwright p95 timing script + `EXPLAIN ANALYZE` before/after + zero-crash integration test suite run in CI.

---

## Example 3 — Quantitative Strategy Research

### Before (Vague Role-Play, No Outside Judge)
> 你是華爾街最厲害的交易員，幫我把這個選股策略改得更賺錢，報酬率越高越好。

### After (Invariants Locked + Cross-Domain Range + Strict OOS Outside Judge)
- **Hard Invariants**: Long-only `1x` cash (zero margin, zero shorting), `MDD <= -30%`, strict `T` close → `T+1` open causality, realistic fee/tax/slippage.
- **Altitude**: Don't tweak one indicator parameter — audit the entire capital-utilization lifecycle (entry selection, idle-cash opportunity cost, exit convexity, macro regime gating) as a single discrete cash wallet.
- **Depth**:
  - Raw materials: Full multi-year OHLCV parquets, institutional chip flows, cross-asset macro series (`^SOX`, `QQQ`, `VIX`, `VIX3M`, credit spreads).
  - Unreasonable target: Seek `2x`–`5x` cumulative return improvement while strictly preserving `MDD <= -30%`.
  - Adversarial assumption check: Test whether the current strategy actually leaks alpha to idle cash, premature exits, or false-positive macro filters.
- **Range**:
  - *Verb*: "在不爆倉的前提下，把有限現股資金持續集中於高凸性正期望值事件，並消除資金閒置與尾部回撤"
  - *Crew (Methods)*: Cross-Market Macro Strategist (volatility term structure / supply-chain lead-lag) + Risk/Convexity Engineer (discrete wallet & drawdown geometry) + Quant Red Team / Forensic Auditor (Deflated Sharpe Ratio, leave-top-3-winners-out, 1.5x cost stress, dual-universe & out-of-sample walk-forward falsification).
- **Outside Judge**: Executable Python audit script enforcing 9/9 pass/fail gates (OOS positive, 1.5x cost stress, L3O positive, parameter plateau without cliff, DSR, MDD guardrail, fresh YTD check). Any candidate failing even 1 gate is auto-rejected.
