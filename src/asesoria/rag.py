"""Build and search a local index of public financial evidence."""

import argparse
import io
import json
import os
import re
import sqlite3
import stat
import sys
import time
from collections.abc import Iterable, Iterator, Sequence
from contextlib import ExitStack, closing
from dataclasses import astuple, dataclass
from datetime import date
from functools import cached_property
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Protocol

import httpx
import numpy as np
from bs4 import BeautifulSoup, NavigableString, Tag
from numpy.typing import NDArray

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DIMENSIONS = 384
MAX_TOKENS = 128
SIMILARITY_THRESHOLD = 0.35
MAX_BYTES = 24 * 1024 * 1024
RISK_SECTION = "Item 1A. Risk Factors"
RISK_FACETS = (
    "operational and supply risks",
    "competitive and market risks",
    "legal, regulatory and international risks",
    "financial and macroeconomic risks",
)
_TICKER_OPTIONAL_FORMS = ("ANNUAL-REPORT", "GUIDE", "MATERIAL-EVENT", "PROSPECTUS")
_RESULTS_QUERY = "fiscal year results revenue operating income increased net sales billion"


def _financial_context(text: str) -> bool:
    """Prefer narrative disclosures with a period and an explicit scale over bare table cells."""
    return bool(
        re.search(r"\b20\d\d\b", text)
        and re.search(r"\b(?:revenues?|net sales|operating income|net income|cash flows?|gross profit)\b"
                      r"[^.!?]{0,64}\$\s*\d[\d,.]*\s*(?:million|billion|trillion)\b", text, re.I)
    )


@dataclass(frozen=True)
class Source:
    source_id: str
    title: str
    url: str
    ticker: str | None
    form: str
    report_date: str


@dataclass(frozen=True)
class Hit(Source):
    chunk_id: str
    section: str
    text: str
    score: float


class Embedder(Protocol):
    def token_count(self, text: str) -> int: ...

    def embed(self, texts: Sequence[str]) -> Iterable[NDArray[np.float32]]: ...


class LocalEmbedder:
    def __init__(self, *, local_files_only: bool = False):
        from fastembed import TextEmbedding
        from tokenizers import Tokenizer

        self.model = TextEmbedding(model_name=MODEL, local_files_only=local_files_only)
        # FastEmbed 0.10's ONNX tokenizer truncates before reporting lengths.
        tokenizer = self.model.model.tokenizer
        tokenizer.enable_truncation(max_length=MAX_TOKENS)
        self.counter = Tokenizer.from_str(tokenizer.to_str())
        self.counter.no_truncation()
        self.counter.no_padding()

    def token_count(self, text: str) -> int:
        return len(self.counter.encode(text).ids)

    def embed(self, texts: Sequence[str]) -> Iterable[NDArray[np.float32]]:
        return self.model.embed(texts, batch_size=32)


def _sources(path: Path) -> list[Source]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not 1 <= len(raw) <= 50:
        raise ValueError("manifest must contain 1 to 50 sources")
    ids, urls, sources = set(), set(), []
    for position, entry in enumerate(raw, 1):
        if (not isinstance(entry, dict) or set(entry) != Source.__dataclass_fields__.keys()
                or any(not isinstance(value, str) or not value or value != value.strip()
                       or not value.isprintable() for key, value in entry.items()
                       if not (key == "ticker" and value is None
                               and entry["form"] in _TICKER_OPTIONAL_FORMS))):
            raise ValueError(f"manifest row {position}: invalid source fields")
        source = Source(**entry)
        try:
            if date.fromisoformat(source.report_date).isoformat() != source.report_date:
                raise ValueError
        except ValueError:
            raise ValueError(f"{source.source_id}: invalid report_date") from None
        url = httpx.URL(source.url)
        if (url.scheme != "https" or not url.host or url.userinfo or url.fragment
                or url.port is not None or len(source.url) > 2048):
            raise ValueError(f"{source.source_id}: expected a public HTTPS URL")
        if (not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", source.source_id)
                or (source.ticker is not None
                    and not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", source.ticker))
                or not re.fullmatch(r"[A-Z0-9][A-Z0-9/-]{0,15}", source.form)
                or len(source.title) > 240):
            raise ValueError(f"{source.source_id}: invalid citation metadata")
        if source.source_id in ids or url in urls:
            raise ValueError(f"{source.source_id}: duplicate source ID or URL")
        ids.add(source.source_id)
        urls.add(url)
        sources.append(source)
    return sources


class _Fetcher:
    def __init__(self, client: httpx.Client):
        self.client = client
        self.next_request = 0.0

    def get(self, url: str) -> tuple[str, bytes]:
        target = origin = httpx.URL(url)
        deadline = time.monotonic() + 45
        for _ in range(4):
            time.sleep(max(0, self.next_request - time.monotonic()))
            self.next_request = time.monotonic() + 0.2
            with self.client.stream("GET", target) as response:
                if time.monotonic() > deadline:
                    raise ValueError("download exceeded 45-second budget")
                if response.is_redirect and response.next_request is not None:
                    target = response.next_request.url
                    if (target.scheme != "https" or target.host != origin.host
                            or target.userinfo or target.port != origin.port):
                        raise ValueError("refused cross-origin or non-HTTPS redirect")
                    continue
                if response.status_code != 200:
                    raise ValueError(f"HTTP {response.status_code}")
                kind = response.headers.get("content-type", "").split(";", 1)[0].lower()
                if kind not in {"text/html", "application/xhtml+xml", "application/pdf"}:
                    raise ValueError(f"unsupported content type: {kind or '(missing)'}")
                body = bytearray()
                for block in response.iter_bytes():
                    if time.monotonic() > deadline:
                        raise ValueError("download exceeded 45-second budget")
                    if len(body) + len(block) > MAX_BYTES:
                        raise ValueError("download exceeds 24 MiB")
                    body.extend(block)
                return kind, bytes(body)
        raise ValueError("too many redirects")


def _local_document(source_dir: Path, source: Source, index_path: Path) -> tuple[str, bytes]:
    is_pdf = httpx.URL(source.url).path.lower().endswith(".pdf")
    filename = f"{source.source_id}.pdf" if is_pdf else f"{source.source_id}.html"
    path = source_dir / filename
    if path == index_path:
        raise ValueError(f"index cannot replace a local source file: {filename}")
    try:
        before = path.lstat()
    except FileNotFoundError:
        raise ValueError(f"missing local source file: {filename}") from None
    if not stat.S_ISREG(before.st_mode) or path.resolve().parent != source_dir:
        raise ValueError(f"expected a regular local source file: {filename}")
    if before.st_size > MAX_BYTES:
        raise ValueError(f"local source exceeds 24 MiB: {filename}")

    def open_source(name: str, flags: int) -> int:
        return os.open(name, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))

    with open(path, "rb", opener=open_source) as file:
        opened = os.fstat(file.fileno())
        if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(before, opened):
            raise ValueError(f"local source changed during open: {filename}")
        body = file.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError(f"local source exceeds 24 MiB: {filename}")
    return ("application/pdf" if is_pdf else "text/html"), body


_BLOCKS = frozenset("article div h1 h2 h3 h4 h5 h6 li p section td th ul ol tr".split())
_ITEM = re.compile(r"^item\s*(\d{1,2}[a-z]?)(?!\w)\s*[.:–—-]?\s*(.*)$", re.I)
_RISK_HEADING = re.compile(r"^risk\s*factors\b\s*[.:–—-]?\s*", re.I)


def _html_blocks(body: bytes) -> Iterator[str]:
    soup = BeautifulSoup(body, "lxml")
    for tag in soup.select("head, script, style, nav, footer, noscript, svg, [hidden], ix\\:hidden"):
        tag.extract()
    parts: list[str] = []

    def flush() -> Iterator[str]:
        text = " ".join("".join(parts).split())
        parts.clear()
        if text:
            yield text

    def visit(tag: Tag) -> Iterator[str]:
        for child in tag.children:
            if isinstance(child, Tag):
                block = child.name in _BLOCKS
                if block or child.name == "br":
                    yield from flush()
                if child.name != "a" or not str(child.get("href", "")).startswith("#"):
                    yield from visit(child)
                if block:
                    yield from flush()
            elif type(child) is NavigableString:
                parts.append(str(child))

    yield from visit(soup.body or soup)
    yield from flush()


def _blocks(kind: str, body: bytes) -> Iterator[str]:
    if kind == "application/pdf":
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError

        try:
            for page in PdfReader(io.BytesIO(body)).pages:
                yield from (line.strip() for line in (page.extract_text() or "").splitlines()
                            if line.strip())
        except PyPdfError as exc:
            raise ValueError("cannot read PDF text") from exc
    else:
        yield from _html_blocks(body)


def _sections(blocks: Iterable[str]) -> Iterator[tuple[str, list[str]]]:
    section, paragraphs = "Document", []
    for block in blocks:
        match = _ITEM.fullmatch(block)
        if match and (len(block) < 130 or match[1].upper() == "1A" and _RISK_HEADING.match(match[2])):
            if paragraphs:
                yield section, paragraphs
            number, tail = match[1].upper(), match[2]
            section, paragraphs = f"Item {number}.", []
            if number == "1A":
                section = RISK_SECTION
                tail = _RISK_HEADING.sub("", tail, count=1)
                if tail:
                    paragraphs.append(tail)
            elif tail:
                section += f" {tail}"
        elif _RISK_HEADING.fullmatch(block):
            if section != RISK_SECTION:
                if paragraphs:
                    yield section, paragraphs
                section, paragraphs = "Risk Factors", []
        else:
            paragraphs.append(block)
    if paragraphs:
        yield section, paragraphs


def _chunks(paragraphs: list[str], section: str, embedder: Embedder) -> Iterator[str]:
    words, boundaries = [], set()
    for paragraph in paragraphs:
        # Break rare URL-like strings so a chunk can always make progress.
        words.extend(piece for word in paragraph.split()
                     for piece in (word[i:i + 40] for i in range(0, len(word), 40)))
        boundaries.add(len(words))
    start = 0
    while start < len(words):
        low, high = start + 1, min(start + MAX_TOKENS, len(words))
        end = start
        while low <= high:
            middle = (low + high) // 2
            candidate = " ".join(words[start:middle])
            if embedder.token_count(f"{section}\n{candidate}") <= MAX_TOKENS:
                end, low = middle, middle + 1
            else:
                high = middle - 1
        if end == start:
            raise ValueError("cannot fit a word and its heading in the embedding budget")
        if end < len(words):
            # Prefer a nearby paragraph boundary; otherwise use the token-budgeted split.
            end = next((i for i in range(end, max(start, end - 12), -1) if i in boundaries), end)
        yield " ".join(words[start:end])
        if end == len(words):
            break
        start = end - min(18, (end - start) // 4)


def _vector(values: NDArray[np.float32]) -> NDArray[np.float32]:
    values = np.asarray(values, dtype=np.float64)
    if values.shape != (DIMENSIONS,) or not np.isfinite(values).all():
        raise ValueError(f"expected a finite {DIMENSIONS}-dimensional embedding")
    norm = np.linalg.norm(values)
    if not np.isfinite(norm) or norm <= 0:
        raise ValueError("invalid embedding norm")
    return np.asarray(values / norm, dtype="<f4")


_SCHEMA = """
CREATE TABLE sources (
    source_id TEXT PRIMARY KEY, title TEXT NOT NULL, url TEXT UNIQUE NOT NULL,
    ticker TEXT, form TEXT NOT NULL, report_date TEXT NOT NULL
);
CREATE INDEX report_filters ON sources(ticker, form, report_date);
CREATE TABLE chunks (
    chunk_id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(source_id),
    section TEXT NOT NULL CHECK(length(section) BETWEEN 1 AND 160),
    text TEXT NOT NULL CHECK(length(text) > 0),
    vector BLOB NOT NULL CHECK(length(vector) = 1536)
);
CREATE INDEX by_source ON chunks(source_id);
"""


def _ingest(manifest: Path, index: Path, user_agent: str, *,
            source_dir: Path | None = None) -> tuple[int, int]:
    if source_dir is None:
        if not user_agent.strip() or not user_agent.isascii() or not user_agent.isprintable():
            raise ValueError("User-Agent must be nonempty printable ASCII")
    else:
        source_dir = source_dir.resolve()
        if not source_dir.is_dir():
            raise ValueError("--source-dir must be an existing directory")
    index_path = index.resolve()
    if manifest.resolve() == index_path:
        raise ValueError("manifest and index must be different paths")
    sources = _sources(manifest)
    index.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with TemporaryDirectory(prefix=".rag-build-", dir=index.parent) as directory:
        staging = Path(directory) / "index.sqlite3"
        with ExitStack() as stack:
            db = stack.enter_context(closing(sqlite3.connect(staging)))
            if source_dir is None:
                client = stack.enter_context(httpx.Client(
                    headers={"User-Agent": user_agent, "Accept-Encoding": "identity"},
                    timeout=httpx.Timeout(12, connect=7), follow_redirects=False,
                ))
                fetcher = _Fetcher(client)
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript(_SCHEMA)
            embedder = None
            for source in sources:
                try:
                    if source_dir is None:
                        kind, body = fetcher.get(source.url)
                        if embedder is None:
                            embedder = LocalEmbedder()
                    else:
                        kind, body = _local_document(source_dir, source, index_path)
                        if embedder is None:
                            embedder = LocalEmbedder(local_files_only=True)
                    chunks = []
                    for heading, paragraphs in _sections(_blocks(kind, body)):
                        section = heading[:100].strip()
                        chunks.extend((section, text) for text in _chunks(paragraphs, section, embedder))
                    if not chunks:
                        raise ValueError("no extractable text")
                    if source.ticker == "AAPL" and source.form == "10-K" and not any(
                        section == RISK_SECTION for section, _ in chunks
                    ):
                        raise ValueError("missing Item 1A risk text in Apple annual report")
                    db.execute("INSERT INTO sources VALUES (?, ?, ?, ?, ?, ?)", astuple(source))
                    vectors = embedder.embed([f"{section}\n{text}" for section, text in chunks])
                    db.executemany("INSERT INTO chunks VALUES (?, ?, ?, ?, ?)", (
                        (f"{source.source_id}:{i:04}", source.source_id, section, text,
                         _vector(vector).tobytes())
                        for i, ((section, text), vector) in enumerate(zip(chunks, vectors, strict=True), 1)
                    ))
                    count += len(chunks)
                except Exception as exc:
                    # Fail closed on parser, network, model and SQLite failures for any source.
                    raise ValueError(f"{source.source_id}: {exc}") from exc
            db.commit()
        staging.replace(index)
    return len(sources), count


class RagIndex:
    def __init__(self, path: Path, embedder: Embedder | None = None):
        self.path = path.resolve()
        self._injected_embedder = embedder
        self._lock = Lock()

    @cached_property
    def _embedder(self) -> Embedder:
        return self._injected_embedder if self._injected_embedder is not None else LocalEmbedder()

    def search(self, query: str, *, ticker: str | None = None, form: str | None = None,
               latest: bool = False, k: int = 5, survey: bool = False,
               financial_context: bool = False) -> list[Hit]:
        query = query.strip()
        if not query or k <= 0 or not self.path.is_file():
            return []
        filters, params = [], []
        for column, value in (("ticker", ticker), ("form", form or ("10-K" if latest else None))):
            if value is not None:
                filters.append(f"s.{column} = ?")
                params.append(value.strip().upper())
        if latest:
            filters.append("""s.report_date = (
                SELECT MAX(report_date) FROM sources WHERE ticker = s.ticker AND form = s.form
            )""")
        where = " WHERE " + " AND ".join(filters) if filters else ""
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute("""
                SELECT s.source_id, s.title, s.url, s.ticker, s.form, s.report_date,
                       c.chunk_id, c.section, c.text, c.vector
                FROM chunks AS c JOIN sources AS s USING (source_id)
            """ + where, params).fetchall()
        if not rows:
            return []
        with self._lock:
            # FastEmbed would silently discard the end of a long query. Reject it so
            # the model can retry with shorter keywords instead of citing partial input.
            if self._embedder.token_count(query) > MAX_TOKENS:
                raise ValueError("search query exceeds embedding token limit")
            include_results = financial_context and not survey and ticker and latest and form == "10-K"
            queries = [query, *RISK_FACETS] if survey else [query]
            if include_results:
                queries.append(_RESULTS_QUERY)
            vectors = list(self._embedder.embed(queries))
        matrix = np.stack([np.frombuffer(row[-1], dtype="<f4") for row in rows])
        selected = {}
        by_id = {row[6]: i for i, row in enumerate(rows)} if survey else {}
        primary = {}
        for turn, vector in enumerate(vectors):
            scores = np.clip(matrix @ _vector(vector), -1, 1)
            ranked = sorted(
                np.flatnonzero(scores >= SIMILARITY_THRESHOLD),
                key=lambda i: (-scores[i], rows[i][6]),
            )
            if not ranked and not selected:
                return []  # Generic facets must not rescue an unrelated primary query.
            if include_results and turn == 1:
                # Preserve at least half of the original ranking and always keep its first hit.
                primary = selected
                selected = dict(list(primary.items())[:(k + 1) // 2])
                ranked = [i for i in ranked if _financial_context(rows[i][8])]
            for i in ranked[:2 if survey else k]:
                row = rows[i]
                # A mid-sentence split can omit the subject. Keep its preceding paragraph
                # under its own citation, only within this section and above the same floor.
                if survey and row[8][:1].islower():
                    source, _, seq = row[6].rpartition(":")
                    prev = by_id.get(f"{source}:{int(seq) - 1:04d}")
                    if (prev is not None and rows[prev][0] == row[0] and rows[prev][7] == row[7]
                            and scores[prev] >= SIMILARITY_THRESHOLD):
                        selected.setdefault(prev, Hit(*rows[prev][:-1], float(scores[prev])))
                selected.setdefault(i, Hit(*row[:-1], float(scores[i])))
        return list((selected | primary).values())[:k]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser("ingest", help="Atomically build an index from a trusted manifest")
    ingest.add_argument("--manifest", type=Path, required=True, help="Pinned JSON sources")
    ingest.add_argument("--index", type=Path, required=True, help="Destination SQLite index")
    ingest.add_argument("--source-dir", type=Path, metavar="PATH",
                        help="Offline source copies named <id>.html or <id>.pdf; requires cached model")
    ingest.add_argument("--user-agent", default=os.environ.get("ASESORIA_RAG_USER_AGENT", ""),
                        help="Online mode only: identifying name and contact "
                             "(or set ASESORIA_RAG_USER_AGENT)")
    args = parser.parse_args(argv)
    try:
        if args.source_dir is None and not args.user_agent:
            raise ValueError("set --user-agent or ASESORIA_RAG_USER_AGENT with your name and contact")
        sources, chunks = _ingest(args.manifest, args.index, args.user_agent,
                                  source_dir=args.source_dir)
    except (OSError, ValueError, sqlite3.Error, httpx.InvalidURL) as exc:
        print(f"Ingest failed: {exc}", file=sys.stderr)
        return 1
    print(f"Indexed {sources} sources into {chunks} chunks.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
