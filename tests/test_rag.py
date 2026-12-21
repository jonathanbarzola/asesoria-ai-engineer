import json
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import numpy as np
import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from asesoria import rag
from asesoria.rag import RagIndex


class FakeEmbedder:
    def token_count(self, text):
        return len(text.split()) + 2

    def embed(self, texts):
        for text in texts:
            assert self.token_count(text) <= 128
            vector = np.zeros(384, dtype=np.float32)
            normalized = text.lower()
            if "new suppliers" in normalized or "riesgos" in normalized:
                vector[0] = 1
                if "new suppliers" in normalized:
                    vector[1] = 0.5
            elif "old suppliers" in normalized or "quarterly suppliers" in normalized:
                vector[0] = 1
            elif "liquidity" in normalized:
                vector[2] = 1
            else:
                vector[3] = 1
            yield vector


def source(source_id, ticker, form, report_date):
    return {
        "source_id": source_id,
        "title": source_id,
        "url": f"https://reports.example/{source_id}",
        "ticker": ticker,
        "form": form,
        "report_date": report_date,
    }


@pytest.fixture
def corpus(monkeypatch):
    rows = [
        source("aapl-new", "AAPL", "10-K", "2026-09-26"),
        source("aapl-old", "AAPL", "10-K", "2025-09-27"),
        source("aapl-quarterly", "AAPL", "10-Q", "2027-01-02"),
        source("bnd-fund", "BND", "497", "2026-04-28"),
    ]
    bodies = {
        "/aapl-new": """<nav><a href='#risk'>Item 1A. Risk Factors</a></nav>
            <div id='risk'><span>Item 1A.</span> <b>Risk Factors</b></div>
            <p>New suppliers face constraints that may interrupt production.</p>
            <div>Item 1B. Unresolved Staff Comments</div><p>None.</p>""",
        "/aapl-old": "<h2>Item 1A. Risk Factors</h2><p>Old suppliers risk delays.</p>",
        "/aapl-quarterly": "<h2>Item 1A. Risk Factors</h2><p>Quarterly suppliers risk cost.</p>",
        "/bnd-fund": "<h2>Principal Risks</h2><p>Bond liquidity may decline.</p>",
    }
    requests = []

    def respond(request):
        requests.append((request.url.path, request.headers["User-Agent"]))
        if request.url.path not in bodies:
            return httpx.Response(404)
        return httpx.Response(200, text=bodies[request.url.path], headers={"Content-Type": "text/html"})

    make_client = httpx.Client
    monkeypatch.setattr(rag.httpx, "Client", lambda **kw: make_client(
        transport=httpx.MockTransport(respond), **kw
    ))
    monkeypatch.setattr(rag, "LocalEmbedder", FakeEmbedder)
    with TemporaryDirectory(prefix="asesoria-rag-test-") as directory:
        path = Path(directory)
        manifest, index = path / "sources.json", path / "rag.sqlite3"
        manifest.write_text(json.dumps(rows), encoding="utf-8")
        args = ["ingest", "--manifest", str(manifest), "--index", str(index),
                "--user-agent", "AsesorIA tests test@example.org"]
        yield rows, bodies, requests, manifest, index, args


def test_ingest_search_cite_latest_annual_and_abstain(corpus, capsys):
    rows, _, requests, _, index, args = corpus
    assert rag.main(args) == 0
    assert capsys.readouterr() == ("Indexed 4 sources into 5 chunks.\n", "")
    assert requests == [(f"/{row['source_id']}", "AsesorIA tests test@example.org") for row in rows]

    reader = RagIndex(index, embedder=FakeEmbedder())  # Reopen from disk without fetching.
    question = "¿Qué riesgos menciona Apple en su último reporte anual?"
    assert reader.search(question, ticker="aapl", latest=True, k=1)
    hits = reader.search(question, ticker="AAPL", form="10-k", latest=True)
    assert len(hits) == 1
    hit = hits[0]
    assert hit.source_id == hit.title == "aapl-new"
    assert hit.chunk_id == "aapl-new:0001"
    assert hit.url == rows[0]["url"]
    assert (hit.ticker, hit.form, hit.report_date) == ("AAPL", "10-K", "2026-09-26")
    assert hit.section == "Item 1A. Risk Factors"
    assert hit.text == "New suppliers face constraints that may interrupt production."
    assert hit.score == pytest.approx(1 / np.sqrt(1.25))
    assert reader.search(question, ticker="AAPL", form="10-K", k=1)[0].source_id == "aapl-old"
    assert reader.search(question, ticker="AAPL", form="10-Q")[0].source_id == "aapl-quarterly"
    assert reader.search("liquidity", ticker="BND")[0].source_id == "bnd-fund"
    assert reader.search("liquidity", ticker="AAPL", latest=True) == []
    assert reader.search(question, ticker="UNKNOWN", latest=True) == []
    assert len(requests) == 4
    assert rag.main(args) == 0
    assert capsys.readouterr() == ("Indexed 4 sources into 5 chunks.\n", "")
    assert reader.search(question, ticker="AAPL", latest=True) == hits


@pytest.mark.parametrize(("text", "matches"), [
    ("Revenue for fiscal year 2026 was $3.4 billion, up 8%.", True),
    ("In 2024 operating income increased $6 million.", True),
    ("2026 operating income $ 120 $ 117.", False),
    ("2025 revenue declined. We paid $12 million.", False),
    ("Our revenue was $3.4 billion.", False),
])
def test_narrative_financial_disclosure_filter(text, matches):
    assert rag._financial_context(text) is matches


def test_financial_anchors_never_replace_the_first_hit_or_rescue_a_miss(corpus):
    _, bodies, _, _, index, args = corpus
    bodies["/aapl-new"] += "<h2>Operating results</h2><p>2025 net sales grew $1 billion.</p>"
    assert rag.main(args) == 0
    reader = RagIndex(index, FakeEmbedder())
    opts = dict(ticker="AAPL", form="10-K", latest=True, k=4)
    direct = reader.search("riesgos", **opts)
    enhanced = reader.search("riesgos", financial_context=True, **opts)
    kept = min(2, len(direct))
    assert kept and enhanced[:kept] == direct[:kept]
    assert len(enhanced) <= 4 and any("$1 billion" in hit.text for hit in enhanced)
    assert all(h.source_id == "aapl-new" for h in enhanced)
    assert not reader.search("liquidity", financial_context=True, **opts)


def test_risk_survey_keeps_filters_and_requires_primary_match(corpus):
    _, _, _, _, index, args = corpus
    assert rag.main(args) == 0
    reader = RagIndex(index, embedder=FakeEmbedder())
    hits = reader.search("riesgos", ticker="AAPL", latest=True, k=20, survey=True)
    assert [h.chunk_id for h in hits] == ["aapl-new:0001", "aapl-new:0002"]
    assert reader.search("liquidity", ticker="AAPL", latest=True, k=20, survey=True) == []
    assert len(reader.search("riesgos", ticker="AAPL", latest=True, k=1, survey=True)) == 1


def test_context_document_without_a_ticker_remains_searchable_and_citable(corpus, capsys):
    rows, bodies, _, manifest, index, args = corpus
    guide = source("risk-guide", None, "GUIDE", "2024-10-09")
    rows.append(guide)
    bodies["/risk-guide"] = "<p>Liquidity and concentration affect risk tolerance.</p>"
    manifest.write_text(json.dumps(rows), encoding="utf-8")

    assert rag.main(args) == 0
    assert capsys.readouterr() == ("Indexed 5 sources into 6 chunks.\n", "")
    reader = RagIndex(index)
    (hit,) = reader.search("liquidity", form="GUIDE")
    assert (hit.source_id, hit.ticker, hit.form, hit.report_date, hit.url) == (
        "risk-guide", None, "GUIDE", "2024-10-09", guide["url"],
    )
    assert reader.search("liquidity", ticker="BND", form="GUIDE") == []
    assert reader.search("liquidity", form="GUIDE", latest=True) == []
    assert reader.search("riesgos", ticker="AAPL", latest=True)[0].source_id == "aapl-new"


def test_query_embedding_budget_includes_special_tokens(corpus):
    _, _, _, _, index, args = corpus
    assert rag.main(args) == 0
    reader = RagIndex(index, embedder=FakeEmbedder())
    assert reader.search("riesgos " * 126, ticker="AAPL")
    with pytest.raises(ValueError, match="embedding token limit"):
        reader.search("riesgos " * 127, ticker="AAPL")


def test_filing_without_an_issuer_ticker_still_fails_without_replacing_index(corpus, capsys):
    rows, _, requests, manifest, index, args = corpus
    assert rag.main(args) == 0
    assert capsys.readouterr() == ("Indexed 4 sources into 5 chunks.\n", "")
    prior = RagIndex(index).search("riesgos", ticker="AAPL", latest=True)
    rows[0]["ticker"] = None
    manifest.write_text(json.dumps(rows), encoding="utf-8")

    assert rag.main(args) == 1
    assert capsys.readouterr() == ("", "Ingest failed: manifest row 1: invalid source fields\n")
    assert len(requests) == 4
    assert RagIndex(index).search("riesgos", ticker="AAPL", latest=True) == prior


def test_failed_ingest_preserves_published_index(corpus, capsys):
    rows, bodies, requests, manifest, index, args = corpus
    assert rag.main(args) == 0
    assert capsys.readouterr() == ("Indexed 4 sources into 5 chunks.\n", "")
    prior = RagIndex(index).search("riesgos", ticker="AAPL", latest=True)
    assert prior
    rows[0]["report_date"] = "2026-02-30"
    manifest.write_text(json.dumps(rows), encoding="utf-8")
    assert rag.main(args) == 1
    assert capsys.readouterr() == ("", "Ingest failed: aapl-new: invalid report_date\n")
    assert len(requests) == 4
    assert RagIndex(index).search("riesgos", ticker="AAPL", latest=True) == prior
    rows[0]["report_date"] = "2026-09-26"
    manifest.write_text(json.dumps(rows), encoding="utf-8")
    bodies["/aapl-new"] = "<h2>Item 1A. Risk Factors</h2><p>Changed new suppliers.</p>"
    del bodies["/bnd-fund"]
    assert rag.main(args) == 1
    assert capsys.readouterr() == ("", "Ingest failed: bnd-fund: HTTP 404\n")
    assert len(requests) == 8
    assert RagIndex(index).search("riesgos", ticker="AAPL", latest=True) == prior
    bodies["/aapl-new"] = "<html><p>Investor relations landing page.</p></html>"
    assert rag.main(args) == 1
    assert capsys.readouterr() == (
        "", "Ingest failed: aapl-new: missing Item 1A risk text in Apple annual report\n"
    )
    assert len(requests) == 9
    assert RagIndex(index).search("riesgos", ticker="AAPL", latest=True) == prior
    assert sorted(path.name for path in index.parent.iterdir()) == ["rag.sqlite3", "sources.json"]


def test_online_ingest_still_requires_user_agent(corpus, capsys, monkeypatch):
    _, _, requests, _, index, args = corpus
    monkeypatch.delenv("ASESORIA_RAG_USER_AGENT", raising=False)
    assert rag.main(args[:-2]) == 1
    assert capsys.readouterr() == (
        "", "Ingest failed: set --user-agent or ASESORIA_RAG_USER_AGENT with your name and contact\n"
    )
    assert requests == []
    assert not index.exists()


def test_local_embedder_passes_cache_only_to_fastembed(monkeypatch):
    import fastembed

    def missing_model(*, model_name, local_files_only):
        assert model_name == rag.MODEL
        assert local_files_only is True
        raise ValueError("model not cached")

    monkeypatch.setattr(fastembed, "TextEmbedding", missing_model)
    with pytest.raises(ValueError, match="^model not cached$"):
        rag.LocalEmbedder(local_files_only=True)


def _local_args(args, source_dir, monkeypatch):
    monkeypatch.delenv("ASESORIA_RAG_USER_AGENT", raising=False)

    def no_http(*args, **kwargs):
        pytest.fail("local intake constructed an HTTP client")

    def cached_embedder(*, local_files_only):
        assert local_files_only is True
        return FakeEmbedder()

    monkeypatch.setattr(rag.httpx, "Client", no_http)
    monkeypatch.setattr(rag, "LocalEmbedder", cached_embedder)
    return [*args[:-2], "--source-dir", str(source_dir)]


def _write_pdf(path):
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({
            NameObject("/F1"): DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }),
        }),
    })
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 10 Tf 10 50 Td (Bond liquidity may decline.) Tj ET")
    page[NameObject("/Contents")] = stream
    writer.write(path)


def test_source_dir_uses_local_html_and_pdf_and_preserves_citations(corpus, capsys, monkeypatch):
    rows, bodies, requests, manifest, index, args = corpus
    source_dir = manifest.parent / "lawful-copies"
    source_dir.mkdir()
    rows[-1]["url"] = "https://reports.example/original.pdf?version=2026"
    manifest.write_text(json.dumps(rows), encoding="utf-8")
    for row in rows[:-1]:
        source_id = row["source_id"]
        (source_dir / f"{source_id}.html").write_text(bodies[f"/{source_id}"], encoding="utf-8")
    _write_pdf(source_dir / "bnd-fund.pdf")

    assert rag.main(_local_args(args, source_dir, monkeypatch)) == 0
    assert capsys.readouterr() == ("Indexed 4 sources into 5 chunks.\n", "")
    reader = RagIndex(index, embedder=FakeEmbedder())
    question = "¿Qué riesgos menciona Apple en su último reporte anual?"
    hits = reader.search(question, ticker="AAPL", latest=True)
    assert [(hit.chunk_id, hit.title, hit.url, hit.ticker, hit.form, hit.report_date, hit.section)
            for hit in hits] == [(
        "aapl-new:0001", rows[0]["title"], rows[0]["url"], "AAPL", "10-K", "2026-09-26",
        "Item 1A. Risk Factors",
    )]
    assert reader.search(question, ticker="AAPL", form="10-K", k=1)[0].source_id == "aapl-old"
    bond = reader.search("liquidity", ticker="BND")[0]
    assert (bond.url, bond.text) == (rows[-1]["url"], "Bond liquidity may decline.")
    assert reader.search("liquidity", ticker="AAPL", latest=True) == []
    assert requests == []


@pytest.mark.parametrize(("invalid_input", "error"), [
    ("missing", "missing local source file: bnd-fund.html"),
    ("directory", "expected a regular local source file: bnd-fund.html"),
    ("oversize", "local source exceeds 24 MiB: bnd-fund.html"),
])
def test_invalid_source_dir_input_leaves_published_index(
    corpus, capsys, monkeypatch, invalid_input, error,
):
    rows, bodies, requests, manifest, index, args = corpus
    assert rag.main(args) == 0
    assert capsys.readouterr() == ("Indexed 4 sources into 5 chunks.\n", "")
    prior = index.read_bytes()
    reader = RagIndex(index, embedder=FakeEmbedder())
    prior_hits = reader.search("riesgos", ticker="AAPL", latest=True)
    assert prior_hits
    source_dir = manifest.parent / "lawful-copies"
    source_dir.mkdir()
    bodies["/aapl-new"] = "<h2>Item 1A. Risk Factors</h2><p>Changed new suppliers.</p>"
    for row in rows[:-1]:
        source_id = row["source_id"]
        (source_dir / f"{source_id}.html").write_text(bodies[f"/{source_id}"], encoding="utf-8")
    bad_file = source_dir / "bnd-fund.html"
    if invalid_input == "directory":
        bad_file.mkdir()
    elif invalid_input == "oversize":
        with bad_file.open("wb") as file:
            file.truncate(24 * 1024 * 1024 + 1)

    assert rag.main(_local_args(args, source_dir, monkeypatch)) == 1
    assert capsys.readouterr() == ("", f"Ingest failed: bnd-fund: {error}\n")
    assert len(requests) == 4  # Only the original online build made requests.
    assert index.read_bytes() == prior
    assert reader.search("riesgos", ticker="AAPL", latest=True) == prior_hits
    assert sorted(path.name for path in index.parent.iterdir()) == [
        "lawful-copies", "rag.sqlite3", "sources.json",
    ]


def test_chunk_overlap_and_section_boundary(corpus, capsys):
    _, bodies, _, _, index, args = corpus
    words = [f"word{i}" for i in range(185)]
    bodies["/aapl-new"] = (
        "<h2>Item 1A.</h2><h3>Risk Factors</h3><p>New suppliers "
        + " ".join(words)
        + ".</p><h2>Item 1B.</h2><p>None.</p>"
    )
    assert rag.main(args) == 0
    assert capsys.readouterr() == ("Indexed 4 sources into 6 chunks.\n", "")
    hits = RagIndex(index).search("unknown", ticker="AAPL", latest=True, k=5)
    # The deterministic fake ranks text without the first chunk's leading words here.
    second = next(hit for hit in hits if hit.chunk_id == "aapl-new:0002")
    assert second.section == "Item 1A. Risk Factors"
    first = RagIndex(index).search("riesgos", ticker="AAPL", latest=True)[0]
    assert first.chunk_id == "aapl-new:0001"
    overlap = set(first.text.split()) & set(second.text.split())
    assert len(overlap) >= 10
    assert second.text.endswith("word184.")
    assert "None." not in second.text


def test_pinned_manifest_for_pilot():
    rows = json.loads((Path(__file__).resolve().parents[1] / "data/sources.json").read_text(
        encoding="utf-8"
    ))
    assert 20 <= len(rows) <= 50
    assert len({row["source_id"] for row in rows}) == len(rows)
    assert len({row["url"] for row in rows}) == len(rows)
    assert {row["ticker"] for row in rows} >= {"AAPL", "MSFT", "NVDA", "BND"}
    assert {row["url"] for row in rows} >= {
        "https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/aapl-20260926.htm",
        "https://www.microsoft.com/investor/reports/ar26/",
        "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm",
        "https://www.sec.gov/Archives/edgar/data/794105/000079410526000124/f44834d1.htm",
    }
