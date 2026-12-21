"""Offline comparison of numeric context on the equity legs of the frozen retrieval queries."""

import argparse
import json
import re
import statistics
import time
from pathlib import Path

from retrieval_diversity import COMPARISONS

from asesoria.rag import RagIndex


def run(path: Path):
    rag = RagIndex(path)
    rag.search("annual results", ticker="AAPL", latest=True)
    rows = []
    for query, symbols in COMPARISONS:
        for ticker in symbols:
            if ticker == "BND":
                continue
            for enabled in (False, True):
                times = []
                for _ in range(5):
                    start = time.perf_counter()
                    hits = rag.search(query, ticker=ticker, latest=True, form="10-K",
                                      financial_context=enabled, k=4)
                    times.append(round((time.perf_counter() - start) * 1000, 3))
                rows.append({
                    "query": query, "ticker": ticker, "enabled": enabled,
                    "ids": [h.chunk_id for h in hits],
                    "with_year_scale_and_percentage": [
                        h.chunk_id for h in hits
                        if re.search(r"\b20\d\d\b", h.text)
                        and re.search(r"\d[\d,.]*\s+(?:million|billion|trillion)\b", h.text, re.I)
                        and re.search(r"\d+(?:\.\d+)?\s*%", h.text)
                    ],
                    "characters": sum(len(h.text) for h in hits),
                    "elapsed_ms": times,
                })
    summary = {}
    for enabled in (False, True):
        sample = [r for r in rows if r["enabled"] == enabled]
        summary[str(enabled)] = {
            "n": len(sample),
            "with_numeric_context": sum(bool(r["with_year_scale_and_percentage"]) for r in sample),
            "median_ms": statistics.median(ms for r in sample for ms in r["elapsed_ms"]),
            "mean_characters": statistics.mean(r["characters"] for r in sample),
        }
    print(json.dumps({"summary": summary, "rows": rows}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    run(parser.parse_args().index)
