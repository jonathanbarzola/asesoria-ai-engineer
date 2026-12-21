"""Inspect an existing SQLite snapshot and cached tokenizer without fetching source files."""

import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import numpy as np

from asesoria.rag import DIMENSIONS, MAX_TOKENS, MODEL, LocalEmbedder


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def audit(index: Path, manifest: Path) -> dict:
    embedder = LocalEmbedder(local_files_only=True)
    expected = json.loads(manifest.read_text(encoding="utf-8"))
    with closing(sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        sources = [dict(row) for row in db.execute("SELECT * FROM sources ORDER BY source_id")]
        if sources != sorted(expected, key=lambda row: row["source_id"]):
            raise ValueError("Snapshot source metadata differs from the supplied manifest")
        per_source = [dict(row) for row in db.execute("""
            SELECT source_id, count(*) AS chunks, count(DISTINCT section) AS sections,
                   sum(section = 'Document') AS generic_section_chunks,
                   sum(instr(text, 'â') > 0) AS possible_encoding_artifacts
            FROM chunks GROUP BY source_id ORDER BY source_id
        """)]
        distinct_texts, = db.execute("SELECT count(DISTINCT text) FROM chunks").fetchone()
        lengths = []
        invalid_vectors = 0
        for heading, text, blob in db.execute("SELECT section, text, vector FROM chunks"):
            lengths.append(embedder.token_count(f"{heading}\n{text}"))
            vector = np.frombuffer(blob, dtype="<f4")
            if vector.size != DIMENSIONS or not np.isclose(np.linalg.norm(vector), 1):
                invalid_vectors += 1

    return {
        "index_sha256": sha256(index), "manifest_sha256": sha256(manifest),
        "manifest_lf_sha256": hashlib.sha256(
            manifest.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest(),
        "manifest_matches": True, "sources": len(sources), "chunks": len(lengths),
        "distinct_texts": distinct_texts,
        "generic_section_chunks": sum(row["generic_section_chunks"] for row in per_source),
        "embedding_model_configured": MODEL, "dimensions": DIMENSIONS,
        "invalid_vectors": invalid_vectors, "token_budget": MAX_TOKENS,
        "tokens_including_heading_and_special_tokens": {
            "min": min(lengths), "median": float(np.median(lengths)), "max": max(lengths),
            "at_budget": lengths.count(MAX_TOKENS),
            "over_budget": sum(length > MAX_TOKENS for length in lengths),
        },
        "per_source": per_source,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, default=Path("var/rag.sqlite3"))
    parser.add_argument("--manifest", type=Path, default=Path("data/sources.json"))
    parser.add_argument("--output", type=Path, default=Path("var/retrieval/corpus-audit.json"))
    options = parser.parse_args()
    report = audit(options.index, options.manifest)
    options.output.parent.mkdir(parents=True, exist_ok=True)
    options.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "per_source"}, indent=2))
