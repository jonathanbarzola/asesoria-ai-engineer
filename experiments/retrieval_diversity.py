"""Compare retrieval variants on fixed queries with an offline embedding cache.

Word-family hits are exploratory indicators, not labels for the advisor's scoring rubric.
All variants run against the same read-only index. SQLite FTS5 is used only in memory.
"""

import argparse
import hashlib
import json
import re
import sqlite3
import statistics
import time
import unicodedata
from contextlib import closing
from functools import partial
from pathlib import Path

import numpy as np

from asesoria.rag import Hit, LocalEmbedder, RagIndex

QUERIES = [
    # (label, query, filters, concept groups to look for in the excerpts)
    ("aapl-risks-es", "riesgos que menciona Apple en su último reporte anual",
     {"ticker": "AAPL", "latest": True},
     [["supply chain", "suppliers", "outsourcing partners", "component"], ["competition", "competitive", "competitors"],
      ["tariff", "trade", "geopolitical"]]),
    ("aapl-risks-en", "Apple risk factors", {"ticker": "AAPL", "latest": True},
     [["supply chain", "suppliers", "outsourcing partners", "component"], ["competition", "competitive", "competitors"],
      ["tariff", "trade", "geopolitical"]]),
    ("nvda-risks-en", "NVIDIA risk factors", {"ticker": "NVDA", "latest": True},
     [["supply", "suppliers", "manufacturing"], ["competition", "competitive", "competitors"],
      ["export", "trade", "geopolitical"]]),
    ("msft-risks-en", "Microsoft risk factors", {"ticker": "MSFT", "latest": True},
     [["competition", "competitive", "competitors"], ["cyber", "security"], ["regulat", "legal"]]),
    ("bnd-risks-en", "BND principal risks interest rate", {"ticker": "BND", "form": "497K"},
     [["interest rate"], ["credit"], ["income", "call", "prepayment"]]),
]
FACETS = (
    "operational and supply risks",
    "competitive and market risks",
    "legal, regulatory and international risks",
    "financial and macroeconomic risks",
)
COMPARISONS = (
    ("Microsoft Nvidia bond ETF fundamentals and principal risks", ["MSFT", "NVDA", "BND"]),
    ("Riesgos operativos y financieros de Apple y Microsoft", ["AAPL", "MSFT"]),
    ("Nvidia and bond ETF portfolio risks", ["NVDA", "BND"]),
    ("Apple Microsoft and Nvidia risk factors", ["AAPL", "MSFT", "NVDA"]),
)


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                   if unicodedata.category(c) != "Mn")


def mmr(hits, vectors, k: int, lam: float):
    """Maximal marginal relevance over candidate hits with unit vectors."""
    selected, remaining = [], list(range(len(hits)))
    while remaining and len(selected) < k:
        def score(i):
            redundancy = max((float(vectors[i] @ vectors[j]) for j in selected), default=0.0)
            return lam * hits[i].score - (1 - lam) * redundancy
        best = max(remaining, key=score)
        selected.append(best)
        remaining.remove(best)
    return [hits[i] for i in selected]


def coverage(hits, groups):
    text = _fold(" ".join(h.text for h in hits))
    return sum(any(re.search(rf"\b{re.escape(_fold(a))}", text) for a in g) for g in groups) / len(groups)


def _lexical_index(db):
    lexical = sqlite3.connect(":memory:")
    lexical.execute("CREATE VIRTUAL TABLE docs USING fts5(id UNINDEXED, source UNINDEXED, text)")
    lexical.executemany("INSERT INTO docs VALUES (?, ?, ?)", db.execute(
        "SELECT chunk_id, source_id, section || ' ' || text FROM chunks"
    ))
    return lexical


def _expected(db, ticker):
    form = "497K" if ticker == "BND" else "10-K"
    source, = db.execute("""
        SELECT source_id FROM sources WHERE ticker = ? AND form = ?
        ORDER BY report_date DESC LIMIT 1
    """, (ticker, form)).fetchone()
    return source


def _hybrid(db, lexical, pool, query, expected):
    # Fuse two independent candidate lists with reciprocal rank fusion.
    terms = " OR ".join(f'"{word}"' for word in re.findall(r"\w+", query))
    ranked = [row[0] for row in lexical.execute("""
        SELECT id FROM docs WHERE docs MATCH ? AND source = ? ORDER BY rank, id LIMIT 40
    """, (terms, expected))]
    scores = {}
    for ranking in (ranked, [hit.chunk_id for hit in pool]):
        for rank, cid in enumerate(ranking, 1):
            scores[cid] = scores.get(cid, 0.0) + 1 / (60 + rank)
    output = []
    for cid in sorted(scores, key=lambda cid: (-scores[cid], cid))[:4]:
        row = db.execute("""
            SELECT s.source_id, s.title, s.url, s.ticker, s.form, s.report_date,
                   c.chunk_id, c.section, c.text
            FROM chunks c JOIN sources s USING (source_id) WHERE c.chunk_id = ?
        """, (cid,)).fetchone()
        output.append(Hit(*row, scores[cid]))
    return output


def _run_variant(index, db, lexical, query, filters, expected, name):
    if name == "global4":
        return index.search(query, k=4)
    if name == "facets":
        hits = [hit for text in (query, *FACETS) for hit in index.search(text, k=4, **filters)]
        return list({hit.chunk_id: hit for hit in hits}.values())
    if name.startswith("top"):
        return index.search(query, k=int(name[3:]), **filters)
    pool = index.search(query, k=40, **filters)
    if name == "rrf4":
        return _hybrid(db, lexical, pool, query, expected)
    vectors = [np.frombuffer(db.execute(
        "SELECT vector FROM chunks WHERE chunk_id = ?", (hit.chunk_id,)
    ).fetchone()[0], dtype="<f4") for hit in pool]
    return mmr(pool, vectors, 4 if name == "mmr4" else 6, 0.7)


def _run_comparison(index, query, tickers, name):
    if name == "per_asset":
        return [hit for ticker in tickers for hit in index.search(
            query, ticker=ticker, latest=True, form="497K" if ticker == "BND" else "10-K", k=4
        )]
    return index.search(query, k=4 if name == "global4" else 4 * len(tickers))


def _measure(run, repeats):
    elapsed = []
    for _ in range(repeats):
        start = time.perf_counter()
        hits = run()
        elapsed.append(round((time.perf_counter() - start) * 1000, 3))
    return hits, {
        "durations_ms": elapsed, "median_ms": statistics.median(elapsed),
        "excerpt_chars": sum(min(1200, len(hit.text)) for hit in hits),
        "chunk_ids": [hit.chunk_id for hit in hits],
    }


def experiment(index, db, lexical, repeats):
    rows = []
    for label, query, filters, groups in QUERIES:
        expected = _expected(db, filters["ticker"])
        for name in ["global4", "top4", "top6", "top8", "top20", "mmr4", "mmr6", "rrf4", "facets"]:
            hits, summary = _measure(
                partial(_run_variant, index, db, lexical, query, filters, expected, name), repeats
            )
            eligible = [h for h in hits if h.source_id == expected]
            rows.append({
                "query": label, "variant": name, "expected_source": expected,
                "source_found": bool(eligible), "concept_coverage": coverage(eligible, groups),
                "distinct_sections": len({h.section for h in hits}),
                "searches": 5 if name == "facets" else 1, **summary,
            })
    comparisons = []
    for query, tickers in COMPARISONS:
        expected = {_expected(db, ticker) for ticker in tickers}
        for name in ["global4", "global_same_budget", "per_asset"]:
            hits, summary = _measure(
                partial(_run_comparison, index, query, tickers, name), repeats
            )
            sources = {h.source_id for h in hits}
            comparisons.append({
                "query": query, "variant": name, "expected_sources": sorted(expected),
                "matched_sources": sorted(expected & sources),
                "source_recall": len(expected & sources) / len(expected),
                "searches": len(tickers) if name == "per_asset" else 1, **summary,
            })
    return rows, comparisons


def aggregate(rows, metric):
    result = {}
    for name in dict.fromkeys(row["variant"] for row in rows):
        group = [row for row in rows if row["variant"] == name]
        times = [ms for row in group for ms in row["durations_ms"]]
        result[name] = {
            "queries": len(group), "measurements": len(times),
            f"mean_{metric}": round(statistics.mean(row[metric] for row in group), 4),
            "median_ms": round(statistics.median(times), 3),
            "mean_excerpt_chars": round(statistics.mean(row["excerpt_chars"] for row in group), 1),
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, default=Path("var/rag.sqlite3"))
    parser.add_argument("--output-dir", type=Path, default=Path("var/retrieval"))
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("repeats must be positive")
    with args.index.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    index = RagIndex(args.index, LocalEmbedder(local_files_only=True))
    index.search("warm up", k=1)
    with closing(sqlite3.connect(args.index.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        with closing(_lexical_index(db)) as lexical:
            rows, comparisons = experiment(index, db, lexical, args.repeats)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, results, metric in [
        ("diversity-experiment", rows, "concept_coverage"),
        ("decomposition-experiment", comparisons, "source_recall"),
    ]:
        summary = aggregate(results, metric)
        print(json.dumps(summary, indent=2))
        report = {
            "index_sha256": digest, "repeats": args.repeats, "llm_calls": 0,
            "provider_cost_usd": 0, "local_compute_cost_usd": None,
            "summary": summary, "rows": results,
        }
        (args.output_dir / f"{name}.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
