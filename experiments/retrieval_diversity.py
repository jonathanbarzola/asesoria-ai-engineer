"""Offline retrieval experiment: does diversity (MMR) or a larger k improve coverage?

Runs against a built index with no LLM. It measures, for fixed queries, how many labelled
concept groups appear in the retrieved excerpts, how many distinct sections are covered and
search latency. Concept labels come from data/evaluation.json, not from the advisor.
"""

import argparse
import json
import re
import statistics
import time
import unicodedata
from pathlib import Path

from asesoria.rag import RagIndex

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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--index", type=Path, default=Path("var/rag.sqlite3"))
    parser.add_argument("--output", type=Path, default=Path("evidence/retrieval/diversity-experiment.json"))
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    rag = RagIndex(args.index)
    rag.search("warm up", k=1)
    rows = []
    for label, query, filters, groups in QUERIES:
        timings = []
        for _ in range(args.repeats):
            start = time.perf_counter()
            pool = rag.search(query, k=40, **filters)
            timings.append(time.perf_counter() - start)
        (qv,) = rag._embedder.embed([query])
        vectors = list(rag._embedder.embed([h.text for h in pool]))
        import numpy as np
        vectors = [v / np.linalg.norm(v) for v in vectors]
        variants = {
            "top4 (baseline)": pool[:4],
            "top6": pool[:6],
            "top8": pool[:8],
            "mmr4 lambda=0.7": mmr(pool, vectors, 4, 0.7),
            "mmr6 lambda=0.7": mmr(pool, vectors, 6, 0.7),
            "mmr6 lambda=0.5": mmr(pool, vectors, 6, 0.5),
            # The shipped implementation: MMR over the stored index vectors.
            "shipped rag.search(k=6, diversity=0.7)": rag.search(query, k=6, diversity=0.7, **filters),
        }
        for name, hits in variants.items():
            rows.append({
                "query": label, "variant": name, "k": len(hits),
                "concept_coverage": round(coverage(hits, groups), 3),
                "distinct_sections": len({h.section for h in hits}),
                "excerpt_chars": sum(min(len(h.text), 1200) for h in hits),
                "chunk_ids": [h.chunk_id for h in hits],
            })
        rows.append({"query": label, "variant": "search_latency_s_k40",
                     "median": round(statistics.median(timings), 4), "n": len(timings)})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"index": str(args.index), "rows": rows}, indent=1, ensure_ascii=False) + "\n",
                           encoding="utf-8")
    for r in rows:
        if "concept_coverage" in r:
            print(f"{r['query']:15} {r['variant']:16} cov={r['concept_coverage']:.2f} sections={r['distinct_sections']} chars={r['excerpt_chars']}")
        else:
            print(f"{r['query']:15} latency median {r['median']}s (n={r['n']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
