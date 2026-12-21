"""Measure a smaller annual risk survey with the original five frozen retrieval questions."""

import argparse
import hashlib
import json
from functools import partial
from pathlib import Path

from retrieval_diversity import FACETS, QUERIES, _measure, aggregate, coverage

from asesoria.rag import LocalEmbedder, RagIndex


def measure(index, query, filters, k):
    if k == "section":
        return index.search(query, k=20, survey=True, **filters)
    terms = (query, *FACETS) if k else (query,)
    unique = {}
    for term in terms:
        for hit in index.search(term, k=k or 4, **filters):
            unique.setdefault(hit.chunk_id, hit)
    return list(unique.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    args = parser.parse_args()
    index = RagIndex(args.index, LocalEmbedder(local_files_only=True))
    index.search("warm up", k=1)
    rows = []
    for label, query, filters, groups in QUERIES:
        for k in (0, 1, 2, 4, "section"):
            hits, metrics = _measure(partial(measure, index, query, filters, k), 5)
            rows.append(
                {
                    "query": label,
                    "variant": "survey" if k == "section" else f"facets{k}" if k else "single4",
                    "concept_coverage": coverage(hits, groups),
                    **metrics,
                }
            )
    print(
        json.dumps(
            {
                "summary": aggregate(rows, "concept_coverage"),
                "rows": rows,
                "index_sha256": hashlib.sha256(args.index.read_bytes()).hexdigest(),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
