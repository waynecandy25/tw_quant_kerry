# LLM Wiki Schema — Taiwan Quant Research & Strategy Self-Optimization

Inspired by Andrej Karpathy's `llm-wiki.md` pattern: compile empirical market observations, backtest runs, mathematical proofs, and falsified hypotheses into an interconnected, compounding knowledge base rather than stateless one-off chats.

## Directory Layout

- `raw/` — **Immutable source layer.** Raw JSON/CSV backtest dumps, market snapshots, and API diagnostics. Never edit files here after creation.
- `wiki/` — **Compiled knowledge layer.** Markdown pages maintained and cross-linked with `[[wikilinks]]`.
  - `wiki/index.md` — Master catalog of every page with one-line summaries. Read this first on any query.
  - `wiki/log.md` — Append-only chronological audit trail (`INGEST`, `OPTIMIZE`, `LINT`, `REJECT`).
  - `wiki/concepts/` — Mathematical & microstructure invariants (`[[taiwan-microstructure]]`, `[[winrate-vs-payoff-duality]]`, etc.).
  - `wiki/strategies/` — Strategy specifications, current status (`PROPOSED`, `VERIFIED`, `REJECTED`), and exact parameter provenance.
  - `wiki/experiments/` — Controlled A/B empirical comparisons linking back to `raw/` runs.
  - `wiki/stocks/` — Verified high-win-rate Taiwan equities and regime notes.

## Mathematical Promotion Gates (Falsification Rules)

A strategy or parameter variant may only be promoted to **`VERIFIED`** in `wiki/strategies/` when evaluated on a liquid universe ($N \ge 30$ stocks, $\ge 3$ years, T+1 open execution, $\pm 10\%$ limit locks, $0.3\%$ tax + fees + slippage) and meeting ALL of:

1. **Aggregate Win Rate** $\ge 50.0\%$
2. **Out-of-Sample (last 35%) Mean Win Rate** $\ge 50.0\%$
3. **Wilson 95% Lower Bound** $\ge 48.0\%$ (guards against small-sample luck)
4. **Aggregate Profit Factor** $\ge 1.25$ (guards against negative-skew blowout)

Any variant that fails OOS or degrades Profit Factor must be logged with status **`REJECTED`** and its failure mechanism documented so future optimization passes never repeat it.

## Operations

- **Ingest**: Save raw backtest output to `raw/run_NNN_*.json` $\rightarrow$ update/create `wiki/experiments/`, `wiki/strategies/`, `wiki/stocks/` $\rightarrow$ update `wiki/index.md` $\rightarrow$ append to `wiki/log.md`.
- **Optimize**: Formulate a causal hypothesis from `wiki/` bottlenecks $\rightarrow$ run controlled ablation against baseline $\rightarrow$ ingest result $\rightarrow$ promote only if OOS & Profit Factor both improve without increasing parameter count unnecessarily.
- **Lint**: Run `quant_engine.wiki_optimizer.lint_wiki()` to check for broken `[[wikilinks]]`, orphan pages, unindexed files, or stale metrics contradicting `raw/`.
