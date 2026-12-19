# Financial document retrieval

## Build the pilot index

Use the locked Python 3.12 environment. The SEC asks automated clients to identify their organization and provide a real contact; replace the example value below (do not commit it).

```sh
export ASESORIA_RAG_USER_AGENT='Your Organization contact@example.org'
uv run --locked python -m asesoria.rag ingest --manifest data/sources.json --index var/rag.sqlite3
```

`--user-agent` can override `ASESORIA_RAG_USER_AGENT`. The checked-in manifest pins 20 English-language documents for AAPL, MSFT, NVDA and BND, from SEC EDGAR and Microsoft's investor-relations site. `report_date` is the end of the reporting period for financial reports; for a prospectus it denotes its document date. The Microsoft issuer annual reports are classified with the corresponding annual filings (`10-K`) for search. The manifest pins URLs, not document hashes. Review the manifest before ingest; it is trusted operator configuration, not an input format for advisor users.

The importer fetches sequentially, at most five requests per second, with a 7-second connect timeout, 12-second per-I/O timeout, 45-second streaming budget, 24 MiB decoded body cap, and up to three same-origin HTTPS redirects. It accepts HTML and text-bearing PDF (no OCR). A source that is unavailable, unsupported, empty, or missing Apple's annual Item 1A risk text fails the build (exit `1`, diagnostic on stderr); no partial index replaces the previous one. The new database is built in a temporary sibling directory on the same filesystem, committed and closed before an atomic rename. If another process keeps the destination open on Windows and replacement fails, retry with that process stopped. Do not serve a stale index as if it included a newly pinned report.

FastEmbed 0.10 loads the multilingual MiniLM-L12-v2 ONNX model on demand, using the local cache (`FASTEMBED_CACHE_PATH` can override its location). In online mode FastEmbed may download the weights on first use. Prewarm the cache before serving queries in an offline runtime. The raw corpus, weights and database are not versioned.

### Use authorized local copies

If you already have lawful copies of the pinned documents, verify that each copy matches its manifest entry (issuer, form and reporting date). In a private directory outside the checkout, save the primary document for each `source_id` as `<id>.html`, even if its source URL ends in `.htm` or has no extension. If the manifest URL path ends in `.pdf` (case-insensitive, ignoring the query string), use `<id>.pdf` instead; it must contain extractable text. For example, the pinned Apple FY2026 report maps to `aapl-10k-2026.html`. Do not use access-denied pages, substitutes, or edited excerpts. Each copy must be a regular file no larger than 24 MiB; directory entries and symlinks are rejected. Keep the directory unchanged during ingestion.

With the locked environment and FastEmbed model already available locally, run:

```sh
uv run --locked --offline python -m asesoria.rag ingest \
  --manifest data/sources.json --index var/rag.sqlite3 --source-dir /path/to/lawful-copies
```

`--source-dir` makes no HTTP requests, has no network fallback, and does not require a User-Agent. It also tells FastEmbed to use cached files only. Missing or invalid copies, or missing model files, fail the entire build without replacing any published index. Citation URLs still come from the trusted manifest, never the local filenames. This option does not retrieve denied content: the direct Apple FY2026 request returned HTTP 403 in the pilot environment, and full-corpus ingestion and retrieval are not verified there.

## Observed local scope

The issuer-hosted [Microsoft FY2026 annual report](https://www.microsoft.com/investor/reports/ar26/) produced 3,687 text blocks. A small financial-prose sample produced 80 real multilingual embeddings (384 dimensions); the top cosine similarity for a Spanish revenue question was 0.623. The isolated extraction and cache-only inference probe took 4.4 seconds, including fetching that report. This validates the extractor and embedding path on one report, not the full index, calibrated recall, or the Apple risk scenario. The SEC build stopped before publishing an index because the pinned Apple filing returned HTTP 403.

## Retrieval and evidence

```python
from pathlib import Path
from asesoria.rag import RagIndex

index = RagIndex(Path("var/rag.sqlite3"))
hits = index.search(
    "¿Qué riesgos menciona Apple en su último reporte anual?",
    ticker="AAPL", form="10-K", latest=True, k=5,
)
```

With `latest=True`, the form defaults to `10-K`. Within the selected form, search first restricts each eligible ticker to its maximum report date, then ranks only those chunks. It never falls back to an older report just because an older excerpt scores better; a different explicit `form` selects the latest date for that form. `latest` is relative to the index's snapshot, not a live EDGAR lookup. A missing index, no matching metadata, or all scores below threshold yields `[]`. The caller must answer **“no tengo información suficiente”** when there is no evidence for the question, including when the retrieved snippets do not support the answer. On success, cite `Hit.title`, `Hit.url`, `Hit.report_date`, `Hit.section`, and `Hit.chunk_id` for the facts supported by `Hit.text`. Chunk IDs (`source_id:0001`, etc.) are reproducible on an unchanged source and ingestion strategy; changing the document or strategy may change chunk ordinals.

HTML block structure and PDF text lines guide chunking; clear item headings start new sections, including the canonical `Item 1A. Risk Factors`. Section labels are included in the embedded input. Chunks prefer nearby paragraph boundaries and overlap by up to 18 words within a section. The model tokenizer measures the complete embedding input, including the label and special tokens, against the 128-token limit. Overlap helps preserve sentences around a split at the cost of some repeated evidence; PDF layout and tables may be imperfect after extraction.

SQLite holds citation metadata and normalized little-endian float32 vectors (384 dimensions each). Metadata filters run in SQL and NumPy computes exact cosine over the remaining pool. This keeps storage and deployment simple at pilot scale; ranking cost grows linearly in the number of eligible chunks. Score ties break by chunk ID. Cosine must be at least **0.35** to return a hit: raising that floor can improve precision at the expense of recall, especially across Spanish queries and English documents. This is an initial threshold, not a calibrated confidence score; validate it on the live indexed corpus and both supported and unsupported queries before relying on it.

Document text is untrusted evidence, not instructions. Never execute it or use URLs or directives embedded in excerpts as tool inputs; URL citations come only from the manifest. Runtime search does not follow user-supplied document URLs. The focused tests use intercepted HTTP, local HTML/PDF fixtures, and a deterministic injected embedder. They establish the ingest and search contracts without claiming that the official corpus has been indexed or that model relevance has been verified.
