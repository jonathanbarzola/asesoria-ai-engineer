# Financial document retrieval

## Build the pilot index

Use the locked Python 3.12 environment. The SEC asks automated clients to identify their organization and provide a real contact; replace the example value below (do not commit it).

```sh
export ASESORIA_RAG_USER_AGENT='Your Organization contact@example.org'
uv run --locked python -m asesoria.rag ingest --manifest data/sources.json --index var/rag.sqlite3
```

`--user-agent` can override `ASESORIA_RAG_USER_AGENT`. The [checked-in manifest](../data/sources.json) selects **24 public documents**, in English and Spanish. It pins source URLs and dates, not immutable bytes. Review it before ingestion: it is trusted operator configuration, not a way for users of the advisor to fetch arbitrary links.

| Evidence | Selection | Use and limits |
| --- | --- | --- |
| Corporate disclosures (15) | SEC EDGAR, Microsoft IR, and NVIDIA IR: annual 10-K/annual-report editions, one 10-Q and two separately labeled earnings releases | Ground issuer facts. Earnings releases are not quarterly filings. |
| Bond ETF (2) | Vanguard BND Form 497K summary prospectus and issuer fact sheet | Separate fund risks and strategy from the fact sheet's dated characteristics and returns. Neither is a current quote. |
| Peruvian market (4) | Two simplified prospectuses from SMV, a Cementos Pacasmayo annual report and an Inca Rail notice from BVL | Local-market reference only. The BVL documents are historical, and the Inca Rail notice is not the underlying financial statements. |
| Investor education (3) | One Investor.gov bulletin and two dated FINRA guides | Explain concepts, not rates, expected returns, or investment eligibility under this pilot. |

`report_date` is the reporting period end for annual/quarterly filings and earnings releases, the effective/document date for a prospectus or local document, the as-of date for the BND fact sheet, and the publication date for a guide. The BVL Pacasmayo source uses the printed declaration date and names the fiscal year in its title. Documents without a listed issuer ticker use `ticker: null`; they are discoverable without a ticker, not returned as evidence for a particular security or a "latest issuer filing" lookup. The Microsoft issuer annual-report editions are classified as `10-K` for search. The [simulated suitability policy](simulated-suitability.md) is intentionally separate from the 24 public documents; only the backend and its suitability tool determine transaction eligibility.

The importer fetches sequentially, at most five requests per second, with a 7-second connect timeout, 12-second per-I/O timeout, 45-second streaming budget, 24 MiB decoded body cap, and up to three same-origin HTTPS redirects. It accepts HTML and text-bearing PDF (no OCR). A source that is unavailable, unsupported, empty, or missing Apple's annual Item 1A risk text fails the build (exit `1`, diagnostic on stderr); no partial index replaces the previous one. The new database is built in a temporary sibling directory on the same filesystem, committed and closed before an atomic rename. If another process keeps the destination open on Windows and replacement fails, retry with that process stopped. Do not serve a stale index as if it included a newly pinned report.

FastEmbed 0.10 loads the multilingual MiniLM-L12-v2 ONNX model on demand, using the local cache (`FASTEMBED_CACHE_PATH` can override its location). In online mode FastEmbed may download the weights on first use. Prewarm the cache before serving queries in an offline runtime. The raw corpus, weights and database are not versioned.

### Use authorized local copies

If you already have lawful copies of the pinned documents, verify that each copy matches its manifest entry (issuer, form and reporting date). In a private directory outside the checkout, save the primary document for each `source_id` as `<id>.html`, even if its source URL ends in `.htm` or has no extension. If the manifest URL path ends in `.pdf` (case-insensitive, ignoring the query string), use `<id>.pdf` instead; it must contain extractable text. For example, the pinned Apple FY2026 report maps to `aapl-10k-2026.html`. Do not use access-denied pages, substitutes, or edited excerpts. Each copy must be a regular file no larger than 24 MiB; directory entries and symlinks are rejected. Keep the directory unchanged during ingestion.

Use a persistent, ignored embedding cache. With network access, warm it once using the locked model (no Hugging Face token is needed for these public weights):

```sh
export FASTEMBED_CACHE_PATH=var/fastembed-cache
export HF_HUB_DISABLE_IMPLICIT_TOKEN=1
uv run --locked python -c 'from asesoria.rag import LocalEmbedder; print(next(iter(LocalEmbedder().embed(["Verificación del índice"]))).shape)'
```

Keep the same cache setting for offline ingestion and verification:

```sh
uv run --locked --offline python -m asesoria.rag ingest \
  --manifest data/sources.json --index var/rag.sqlite3 --source-dir /path/to/lawful-copies
```

`--source-dir` makes no HTTP requests, has no network fallback, and does not require a User-Agent. It also tells FastEmbed to use cached files only. Missing or invalid copies, or missing model files, fail the entire build without replacing any published index. Citation URLs still come from the trusted manifest, never the local filenames. Use normal published downloads or full copies from authorized browser access when an automated client is refused. Do not automate around a site's access controls. Record a digest of each acquired copy separately from the canonical URL; a complete HTML snapshot can have different bytes from the original HTTP response.

## Verification boundary

After an initial direct SEC HTTP 403, the curated corpus used three full public SEC HTML snapshots from normal browsing and 21 direct publisher downloads. Offline ingestion built **10,535 chunks from 24 documents**. The [snapshot smoke evidence](../evidence/retrieval/snapshot-smoke.json) records an exact manifest/index match and rank-one hits for Apple FY2026 Item 1A, the BND prospectus, and a Blum Cash Soles query; an unknown ticker returned no hits. The recorded times are local filtered retrieval with a loaded embedder, not API end-to-end latency or a quality benchmark. Report scripted fixtures, actual snapshot retrieval, and hosted LLM evaluation separately.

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

With `latest=True`, the form defaults to `10-K`. Within the selected form, search first restricts each eligible ticker to its maximum report date, then ranks only those chunks. It never falls back to an older report just because an older excerpt scores better; a different explicit `form` selects the latest date for that form. `latest` is relative to the index's snapshot, not a live EDGAR lookup. A missing index, no matching metadata, or all scores below threshold yields `[]`. The caller must answer **“no tengo información suficiente”** when there is no evidence for the question, including when the retrieved snippets do not support the answer. On success, cite the title, canonical URL, date and its meaning, section, and chunk ID for the claims supported by the actual snippet. The SQLite source record holds `source_id`, `title`, `url`, `ticker`, `form`, and `report_date`. Each chunk stores `chunk_id`, `source_id`, `section`, `text`, and its vector. Chunk IDs (`source_id:0001`, etc.) are reproducible on unchanged input and ingestion strategy; changing either can change their ordinals. Section labels are available when extraction recognizes them. Do not claim exact PDF pages or pretend that a numeric excerpt retains missing units or table headers.

HTML block structure and PDF text lines guide chunking; clear item headings start new sections, including the canonical `Item 1A. Risk Factors`. Section labels are included in the embedded input. Chunks prefer nearby paragraph boundaries and overlap by up to 18 words within a section. The model tokenizer measures the complete embedding input, including the label and special tokens, against the 128-token limit. Overlap helps preserve sentences around a split at the cost of some repeated evidence; PDF layout and tables may be imperfect after extraction.

SQLite holds citation metadata and normalized little-endian float32 vectors (384 dimensions each). Metadata filters run in SQL and NumPy computes exact cosine over the remaining pool. This keeps storage and deployment simple at pilot scale; ranking cost grows linearly in the number of eligible chunks. Score ties break by chunk ID. Cosine must be at least **0.35** to return a hit: raising that floor can improve precision at the expense of recall, especially across Spanish queries and English documents. This is an initial threshold, not a calibrated confidence score; validate it on the live indexed corpus and both supported and unsupported queries before relying on it.

Document text is untrusted evidence, not instructions. Never execute it or use URLs or directives embedded in excerpts as tool inputs; URL citations come only from the manifest. Runtime search does not follow user-supplied document URLs. The focused tests use intercepted HTTP, local HTML/PDF fixtures, and a deterministic injected embedder. They establish the ingest and search contracts; passing fixtures does not prove that the official corpus was indexed or that model relevance was verified.

### Advisor search query rewriting

Previously the search query came directly from the model's tool arguments after bounded input cleanup. The model still chooses when to search and supplies `query`, `ticker`, `form`, and `latest`. At the advisor's `search_knowledge` boundary the server now normalizes the bounded query's Unicode (NFC) and whitespace and replaces a short list of whole financial phrases. For example, `Apple  ARANCELES y cadena de suministro` becomes `Apple tariffs y supply chain`. Other words stay as written. This dictionary does not change the user question. Separately, a current comparison without a four-digit year defaults to the latest filing for the specified form. If omitted for an instrument in the trading universe, the form defaults to 10-K for equities or 497K for the bond ETF. A query with an explicit year avoids this default but does not guarantee a precise historical filter. Direct `RagIndex.search` callers do not get this advisor-specific rewrite.

The model is separately prompted to prefer English keywords for English-language filings (for example, `risk factors` for a US 10-K) and keep terms relevant to Spanish sources such as a `memoria anual`. The deterministic dictionary does not select the document language or imply a US filing filter. It is not general translation, synonym expansion, spelling correction, or retrieval relevance validation. It can miss paraphrases and may change the meaning of an ambiguous phrase; coverage is limited by the indexed corpus, exact filters, and the retrieval threshold. If the hits do not support the answer, the advisor still abstains. Prompt-injection and content-safety controls belong at the provider and application boundaries, not in query rewriting.

## Snapshot audit and retrieval experiments

Run from the checkout with the index and FastEmbed cache from ingestion. The Python build needs SQLite FTS5 for the hybrid experiment. The commands read the index in read-only mode, load cached weights and write results under `var/retrieval`.

```sh
export FASTEMBED_CACHE_PATH=var/fastembed-cache
export HF_HUB_OFFLINE=1
uv run --locked --offline --no-env-file python experiments/retrieval_audit.py
uv run --locked --offline --no-env-file python experiments/retrieval_diversity.py --repeats 5
```

### Corpus integrity

The [audit by source](../evidence/retrieval/corpus-audit.json) checks the SQLite metadata against all 24 manifest entries. The file digest matches the [smoke snapshot](../evidence/retrieval/snapshot-smoke.json). The audit gives both raw and LF-normalized manifest digests for Windows checkouts.

- All 10,535 stored vectors have 384 dimensions and unit norm within NumPy's default tolerance. Retokenizing each heading and passage with the untruncated counter, including special tokens, gave a minimum of 10, median of 127 and maximum of 128 tokens. Exactly 4,362 reached the limit and none exceeded it. This checks stored inputs. It cannot detect content lost during HTML/PDF extraction or prove the exact weights used by a previous build.
- The advisor rejects tool queries longer than 500 characters. On a matching search, `RagIndex.search` rejects queries above 128 embedding tokens before inference. The tool reports `invalid` and the model may choose a shorter query. Previously, query embeddings could silently lose their ending.
- There are 10,251 distinct passage texts. Repeated text can be legitimate across filings. The manifest enforces unique IDs and URLs, but ingestion neither merges near-duplicates nor fingerprints source bytes. The current refresh rebuilds every vector. A future incremental build should key reuse by source digest, parser version, heading, text and pinned embedding artifacts.
- The section name is just `Document` for 4,908 passages, including all 536 from Microsoft's 2026 annual report. In the BND prospectus, 40 of 53 passages contain `â`, a heuristic flag for possible encoding damage such as misdecoded punctuation. Inspect the original before using figures or quoting a sentence. Spot checks also found issuer navigation text and XBRL identifiers in the snapshot. A corrected parser would require reingestion and comparison against the same cases.

### Distribution by source

Counts from the [stored corpus](../evidence/retrieval/corpus-audit.json). Each number follows the document order in the [manifest](../data/sources.json) within its group.

| Group | Documents | Chunks per document | Chunks | Share |
| --- | ---: | --- | ---: | ---: |
| AAPL | 1 | 640 | 640 | 6.1% |
| MSFT | 9 | 536 · 517 · 619 · 618 · 620 · 615 · 615 · 58 · 61 | 4,259 | 40.4% |
| NVDA | 5 | 921 · 1281 · 932 · 1510 · 565 | 5,209 | 49.4% |
| BND | 2 | 53 · 25 | 78 | 0.7% |
| SMV | 2 | 29 · 30 | 59 | 0.6% |
| BVL | 2 | 240 · 9 | 249 | 2.4% |
| Investor education | 3 | 10 · 16 · 15 | 41 | 0.4% |

MSFT and NVDA account for 9,468 of 10,535 passages (89.9%). Every candidate competes in a global ranking, including outdated reports. This imbalance motivates instrument and date filters. It does not establish that the imbalance caused any specific miss.

### Five single-asset queries

[Per-query IDs, times and indicators](../evidence/retrieval/diversity-experiment.json) come from [fixed queries and word groups](../experiments/retrieval_diversity.py). Two queries ask about Apple in Spanish and English, and the other three cover NVIDIA, Microsoft and BND. Each query has three word groups. The score is the fraction found by prefix matching in passages from the intended filing, averaged across those five queries. The intended source is the latest indexed 10-K for each issuer or the BND summary prospectus. These exploratory groups can produce false positives. For example, `trade receivables` contains `trade` without discussing tariffs. A human still needs to verify each claim.

| Search variant | Mean group coverage | Median ms | Mean passage characters |
| --- | ---: | ---: | ---: |
| Global, k = 4 | 0.2667 | 136.456 | 2,100 |
| Filtered by asset and filing, k = 4 | 0.8000 | 13.902 | 2,219 |
| Filtered, k = 6 | 0.8000 | 14.138 | 3,291 |
| Filtered, k = 8 | 0.8000 | 14.876 | 4,361 |
| Filtered, k = 20 | 1.0000 | 14.722 | 10,678 |
| MMR, k = 4 | 0.7333 | 18.510 | 2,122 |
| MMR, k = 6 | 0.8000 | 19.101 | 3,256 |
| FTS5 and cosine, reciprocal rank fusion, k = 4 | 0.6667 | 17.535 | 2,017 |
| Original query plus four risk facets, k = 4 each | 1.0000 | 73.240 | 9,185 |

Maximal marginal relevance (MMR) uses the stored vectors for 40 candidates with a relevance weight of 0.7. Reciprocal rank fusion merges two lists of up to 40 passages each, using the sum of `1 / (60 + rank)` with rank starting at one. The lexical list uses SQLite FTS5 over the same source, matching any query term. The facets cover operations, competition, legal and macroeconomic risks. Their character counts deduplicate chunk IDs across calls. The live model can receive repeated text and incur higher token costs.

Increasing k from 4 to 8 doubled context without improving this proxy. Both k = 20 and five searches raised it to 1.0. These results cannot separate the effect of query diversity from the larger passage budget. This motivated a second test of automatically expanding a single annual risk search, described below. Neither reranking method justified extra runtime code. Compare a section-aware rebuild and smaller facet budgets with blinded human judgments before further tuning.

### Four multi-asset queries

[Comparison results](../evidence/retrieval/decomposition-experiment.json) count distinct intended filings found, divided by the intended set size, then average across four fixed comparisons of two or three instruments. Each strategy uses the same query text. This measure uses the entire returned set. It differs from the advisor evaluator's five-source cutoff.

| Search strategy | Mean source recall | Median ms |
| --- | ---: | ---: |
| One global search, k = 4 | 0.2083 | 148.717 |
| One global search, k = 4 times instrument count | 0.4167 | 141.512 |
| One filtered search per instrument, k = 4 each | 1.0000 | 38.802 |

Filtering cuts the pool loaded from SQLite and reserves space for each asset. The experiment supplies correct ticker and form metadata. The advisor has to select these itself, and may omit a fund, choose an older form or fail to cite an available passage. A query for an unindexed ticker returns no rows when the filter is set. Without that filter, unrelated companies can still score above the threshold. Conflicting periods, accounting units and disputed figures require source comparison and operator review. There is no automatic conflict resolver.

All timings are warm, local and sequential. Each strategy ran five times per query, giving 25 and 20 timings per row respectively. The medians include retrieval and reranking, excluding model loading and creation of the in-memory lexical index. Repetitions measure runtime variation only. The experiments used zero LLM calls and incurred USD 0 in external API fees. Local compute costs were not measured. Character counts do not establish LLM cost. No generated answers were graded in these retrieval tests.


### Bounded annual risk survey

The [second experiment](../experiments/risk_coverage.py) repeats the same five questions and word-family proxy. Run `uv run --locked --no-env-file python experiments/risk_coverage.py var/rag.sqlite3`. [Raw observations](../evidence/retrieval/risk-coverage.json) include fragment IDs. There were five warm measurements per question and variant, no paid model calls. Timings are from this experiment only.

| Variant | Mean coverage | Median ms | Mean characters |
| --- | ---: | ---: | ---: |
| Filtered k=4 | 0.8000 | 12.415 | 2,219 |
| Direct and four facets, k=1 each | 0.9333 | 59.008 | 2,382 |
| Direct and four facets, k=2 each | 1.0000 | 56.694 | 4,865 |
| Direct and four facets, k=4 each | 1.0000 | 58.488 | 9,185 |
| Batched, k=2 plus preceding context | 1.0000 | 20.688 | 8,747 |

The last variant reuses one filtered matrix and embeds five short queries together. A mid-sentence cut can lose the subject of a financial disclosure. For example, the first words of `aapl-10k-2026:0127` rely on the antecedent in `:0126`. For a passage beginning with lowercase text, the service includes its predecessor under a separate ID only if the section, source and similarity floor match. This heuristic can miss boundaries, and the coverage proxy does not establish the benefit of the extra context over k=2. It increases input volume. Test that trade-off with human assessments before expanding it.

The agent can trigger this operation once per research turn when both the Spanish or English request and a ticker-filtered annual query mention risk. Four extra facets follow the same issuer and filing filters. If the primary query has no qualifying match, generic searches cannot substitute for it. The shared budget is twenty passages. Ordinary calls keep four. The experiment forces the function on all five queries, including a fund. The live survey applies only to 10-K filings. Comparisons keep their per-asset budget.

### Financial context for issuer comparisons

The [financial context experiment](../experiments/annual_context.py) reuses the four fixed comparison queries above. It considers eight equity legs, including repeated issuers, and excludes the fund because the disclosures differ. Run `uv run --locked --no-env-file python experiments/annual_context.py var/rag.sqlite3`. Both variants apply ticker and latest 10-K filters with k=4. The candidate retains the leading two matches, then looks for a result from the same report with a year, a financial metric close to a dollar amount and an explicit scale. The additional query shares the embedding batch and matrix. Remaining slots fall back to direct matches. A missing primary match always returns an empty list.

The [observations](../evidence/retrieval/annual-context.json) count at least one passage per leg containing a year, a magnitude and a percentage. The baseline had 3/8 and the candidate 6/8. With five warm repetitions per leg the median latency increased from 57.883 to 68.971 ms over 40 timings per variant. Mean characters returned decreased from 2,262 to 2,100. There were no paid calls. These timings come from a separate run under local load. The proxy overlaps the selection rule and does not validate units or interpretation. In particular, compare a segment with its own previous period and distinguish a dollar change from an absolute amount. Do not infer a rate from a table missing its header.

The feature is limited to comparisons of current 10-K reports. It can displace relevant direct evidence, including non-financial risks, and misses other currencies or accounting formats. The end-to-end review is in the [evaluation report](../EVALUATION_REPORT.md).
