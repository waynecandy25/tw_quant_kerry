"""LLM Wiki compiler, experiment runner, and integrity linter for Taiwan quant self-optimization."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
from typing import Optional

from quant_engine.data_sources import fetch_liquid_tw_universe, fetch_universe_histories
from quant_engine.strategies import screen_high_winrate_stocks

ROOT_DIR = Path(__file__).resolve().parent.parent
WIKI_ROOT = ROOT_DIR / "llm-wiki"
RAW_DIR = WIKI_ROOT / "raw"
WIKI_DIR = WIKI_ROOT / "wiki"


def ensure_wiki_layout() -> None:
    for sub in (RAW_DIR, WIKI_DIR, WIKI_DIR / "concepts", WIKI_DIR / "strategies", WIKI_DIR / "experiments", WIKI_DIR / "stocks"):
        sub.mkdir(parents=True, exist_ok=True)


def save_raw_run(run_id: str, payload: dict) -> Path:
    """Persist an immutable raw backtest/screen artifact to llm-wiki/raw/."""
    ensure_wiki_layout()
    target = RAW_DIR / f"{run_id}.json"
    if target.exists():
        raise FileExistsError(f"Immutable raw artifact already exists: {target}")
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def append_wiki_log(action: str, title: str, details: str) -> None:
    """Append an entry to llm-wiki/wiki/log.md in Karpathy LLM Wiki chronological format."""
    ensure_wiki_layout()
    log_path = WIKI_DIR / "log.md"
    if not log_path.exists():
        log_path.write_text("# LLM Wiki Chronological Log\n\n", encoding="utf-8")
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    entry = f"## [{ts}] {action} | {title}\n{details.strip()}\n\n"
    with log_path.open("a", encoding="utf-8") as f:
        f.write(entry)


def lint_wiki() -> dict:
    """Audit llm-wiki/wiki/ for broken [[wikilinks]], unindexed pages, and orphan files."""
    ensure_wiki_layout()
    md_files = sorted(WIKI_DIR.rglob("*.md"))
    stems = {p.stem for p in md_files}
    rel_paths = {p.relative_to(WIKI_DIR).as_posix() for p in md_files}

    index_path = WIKI_DIR / "index.md"
    index_text = index_path.read_text(encoding="utf-8") if index_path.exists() else ""

    broken_links: list[dict[str, str]] = []
    inbound_refs: dict[str, int] = {stem: 0 for stem in stems}

    link_pattern = re.compile(r"\[\[([^\[\]|]+)(?:\|[^\[\]]+)?\]\]")
    for md in md_files:
        text = md.read_text(encoding="utf-8")
        for match in link_pattern.findall(text):
            target = Path(match.strip()).stem
            if target not in stems:
                broken_links.append({"source": md.relative_to(WIKI_DIR).as_posix(), "target": match.strip()})
            elif target != md.stem:
                inbound_refs[target] += 1

    unindexed = [
        rel for rel in sorted(rel_paths)
        if rel not in ("index.md", "log.md") and rel not in index_text and Path(rel).stem not in index_text
    ]
    orphans = [
        stem for stem, count in sorted(inbound_refs.items())
        if stem not in ("index", "log") and count == 0
    ]

    return {
        "total_pages": len(md_files),
        "broken_links": broken_links,
        "unindexed_pages": unindexed,
        "orphan_pages": orphans,
        "healthy": len(broken_links) == 0 and len(unindexed) == 0,
    }


def run_and_ingest_baseline(
    run_id: Optional[str] = None,
    top_n: int = 40,
    years: int = 3,
    min_win_rate_pct: float = 50.0,
    cached_only: bool = False,
) -> tuple[Path, dict]:
    """Execute a real Taiwan universe screen across short/medium/long and save raw JSON."""
    if cached_only:
        import pandas as pd

        from quant_engine.data_sources import _CACHE_DIR
        cache_dir = _CACHE_DIR
        ohlcv_map = {}
        for p in sorted(cache_dir.glob(f"*_{years}y.parquet")):
            sym = p.stem.split("_")[0]
            df = pd.read_parquet(p)
            if not df.empty:
                ohlcv_map[sym] = df
        name_map = {sym: sym for sym in ohlcv_map}
    else:
        universe = fetch_liquid_tw_universe(top_n=top_n)
        name_map = {item["symbol"]: item.get("name", item["symbol"]) for item in universe}
        ohlcv_map = fetch_universe_histories(universe, years=years)
    screened = screen_high_winrate_stocks(
        ohlcv_map,
        name_map=name_map,
        min_win_rate_pct=min_win_rate_pct,
        min_trades=4,
    )
    # Trim full equity curve into compact stats + sample for raw archival
    raw_payload = {
        "run_id": run_id or f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
        "timestamp": datetime.now().isoformat(),
        "params": {"top_n": top_n, "years": years, "min_win_rate_pct": min_win_rate_pct},
        "scanned_count": screened["scanned_count"],
        "qualified_count": screened["qualified_count"],
        "best_overall_horizon": screened["best_overall_horizon"],
        "horizon_summary": screened["horizon_summary"],
        "portfolio_metrics": screened["portfolio_metrics"],
        "walkforward_metrics": screened["walkforward_metrics"],
        "top_qualified_stocks": screened["qualified_stocks"][:25],
    }
    raw_path = save_raw_run(raw_payload["run_id"], raw_payload)
    return raw_path, raw_payload


if __name__ == "__main__":
    import sys

    rid = sys.argv[1] if len(sys.argv) > 1 else "run_001_baseline"
    use_cached = "--cached" in sys.argv
    path, payload = run_and_ingest_baseline(run_id=rid, top_n=40, years=3, cached_only=use_cached)
    print(f"Saved raw run to {path}")
    print(json.dumps(payload["horizon_summary"], ensure_ascii=False, indent=2))
    print("Portfolio:", json.dumps(payload["portfolio_metrics"], ensure_ascii=False, indent=2))
    print("WalkForward OOS:", json.dumps(payload["walkforward_metrics"], ensure_ascii=False, indent=2))
