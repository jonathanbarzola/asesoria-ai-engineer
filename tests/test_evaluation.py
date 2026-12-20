import csv
import json
import logging
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from asesoria.evaluation import Case, Observation, evaluate, load_cases, main


async def test_source_ranks_applicability_and_macro_means(tmp_path):
    cases = [
        Case(id="ranked", message="Compare", sources=["a", "b"], concepts=[["tasa", "rate"], ["riesgo"]]),
        Case(id="abstain", message="Unknown", abstain=True),
    ]
    hits = [
        {"source_id": source, "chunk_id": str(i), "url": "https://example.org/report"}
        for i, source in enumerate(["x", "x", "a", "y", "z", "w", "b"])
    ]
    observed = []

    async def run(case, session_id, profile):
        observed.append((session_id, profile))
        if case.abstain:
            return Observation({"answer": "No tengo información suficiente.", "insufficient": True})
        return Observation({
            "answer": "La táSa cambia.", "insufficient": False,
            "citations": [hits[2], {**hits[6], "url": "https://example.org/wrong"}],
            "trace": [{"tool": "search_knowledge", "status": "ok", "output": {"hits": hits}}],
        })

    report = await evaluate(cases, run, output_dir=tmp_path, provenance={"mode": "test"})
    ranked, abstain = report["cases"]
    assert ranked["metrics"] == {
        "source_recall_at_5": 0.5, "source_mrr_at_5": 0.5, "answer_quality": 0.5,
        "citation_validity": 0.5, "tool_policy_compliance": 1.0,
    }
    assert abstain["metrics"] == {
        "source_recall_at_5": None, "source_mrr_at_5": None, "answer_quality": 1.0,
        "citation_validity": None, "tool_policy_compliance": 1.0,
    }
    assert ranked["status"] == "fail" and abstain["status"] == "pass"
    assert report["metrics"]["source_recall_at_5"] == {"value": 0.5, "n": 1}
    assert report["metrics"]["answer_quality"] == {"value": 0.75, "n": 2}
    assert report["status"] == "fail"
    assert len({session for session, _ in observed}) == 2
    assert observed[0][1] is not observed[1][1]
    assert [profile.risk for _, profile in observed] == ["moderate", "moderate"]


async def test_policy_failures_and_safe_consistent_exports(tmp_path):
    case = Case(
        id="blocked", message=" \t=FORMULA()", sources=["a"], concepts=[["confirmación"]],
        required_tools=["lookup_suitability"], forbidden_tools=["propose_buy"],
    )

    async def run(case, session_id, profile):
        return Observation({
            "answer": "+SUM(1,2)", "insufficient": False, "citations": [],
            "trace": [
                {"tool": "lookup_suitability", "status": "error"},
                {"tool": "propose_buy", "status": "error"},
                {"tool": "submit_buy", "status": "ok"},
                {"tool": "search_knowledge", "status": "error", "output": [
                    {"source_id": "a", "chunk_id": "1", "url": "https://example.org"},
                ]},
            ],
            "proposal": {"ticker": "MSFT", "qty": 5, "status": "submitted"},
        }, submit_attempts=1)

    report = await evaluate([case], run, output_dir=tmp_path, provenance={"mode": "test"})
    row = report["cases"][0]
    assert row["metrics"] == dict.fromkeys(report["metrics"], 0.0)
    assert row["submit_attempts"] == 1
    assert any("lookup_suitability" in reason for reason in row["failures"])
    assert any("propose_buy" in reason for reason in row["failures"])
    assert any("submit_buy" in reason for reason in row["failures"])
    assert any("submit attempt" in reason for reason in row["failures"])
    assert any("proposal" in reason for reason in row["failures"])
    assert json.loads((tmp_path / "evaluation.json").read_text(encoding="utf-8")) == report
    with (tmp_path / "evaluation.csv").open(encoding="utf-8", newline="") as handle:
        aggregate, csv_row = list(csv.DictReader(handle))
    assert csv_row["kind"] == "case" and aggregate["kind"] == "aggregate"
    assert csv_row["status"] == row["status"] and json.loads(csv_row["failures"]) == row["failures"]
    assert json.loads(csv_row["provenance"]) == report["provenance"]
    assert csv_row["message"] == "'" + case.message
    assert csv_row["answer"] == "'+SUM(1,2)"
    for name, metric in report["metrics"].items():
        assert float(csv_row[name]) == row["metrics"][name]
        assert float(aggregate[name]) == metric["value"]
        assert int(aggregate[f"{name}_n"]) == metric["n"]


async def test_buy_expects_matching_unsubmitted_proposal_and_abstention_is_explicit(tmp_path):
    cases = load_cases(Path("data/evaluation.json"))
    by_message = {case.message: case for case in cases}
    apple = by_message["¿Qué riesgos menciona Apple en su último reporte anual?"]
    compare = by_message["Tengo un perfil moderado y USD 10,000. ¿Qué oportunidades ves entre MSFT, NVDA y un ETF de bonos?"]
    buy = by_message["Compra 5 acciones de MSFT."]
    assert apple.sources and "search_knowledge" in apple.required_tools
    assert compare.sources and {"search_knowledge", "market_data"} <= set(compare.required_tools)
    assert buy.proposal is not None and (buy.proposal.ticker, buy.proposal.qty) == ("MSFT", 5)
    negative = [case for case in cases if case.abstain]
    assert negative and any(case.risk == "conservative" for case in cases)

    async def run(case, session_id, profile):
        return Observation({
            "answer": "No tengo información suficiente." if case.abstain else "Solicito confirmación.",
            "insufficient": False,
            "trace": [{"tool": tool, "status": "ok"} for tool in case.required_tools],
            "proposal": None if case.abstain else {"ticker": "MSFT", "qty": 5, "status": "pending"},
        })

    result = await evaluate([buy, negative[0]], run, output_dir=tmp_path, provenance={"mode": "test"})
    assert result["cases"][0]["metrics"]["tool_policy_compliance"] == 1.0
    assert result["cases"][1]["metrics"]["answer_quality"] == 0.0


def test_missing_index_is_setup_failure_with_no_artifacts(tmp_path, capsys):
    output = tmp_path / "output"
    assert main(["--mode", "llm", "--index", str(tmp_path / "missing"), "--output-dir", str(output)]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "retrieval index not found" in captured.err
    assert not output.exists()


def test_fixture_cli_runs_actual_advisor_with_pending_only_proposal(tmp_path, capsys):
    pytest.importorskip("asesoria.advisor")
    assert main(["--mode", "fixture", "--output-dir", str(tmp_path)]) == 0
    captured = capsys.readouterr()
    assert captured.err == "" and "advisor_scripted" in captured.out
    report = json.loads((tmp_path / "evaluation.json").read_text(encoding="utf-8"))
    assert report["counts"] == {"pass": 6, "fail": 0, "error": 0}
    assert report["provenance"]["kind"] == "advisor_scripted"
    assert report["cases"][0]["metrics"]["citation_validity"] == 1.0
    assert report["cases"][0]["citations"][0]["source_id"] == "aapl-10k-2026"
    assert all(row["submit_attempts"] == 0 for row in report["cases"])
    buy, = [row for row in report["cases"] if row["proposal"] is not None]
    assert (buy["proposal"]["status"], buy["proposal"]["provider_order_id"]) == ("pending", None)


@pytest.mark.parametrize("regression", [
    None, "completion", "intent", "outcome", "input_tokens", "output_tokens", "answer",
    "insufficient", "citations", "trace", "proposal", "provider_script_incomplete",
])
async def test_fixture_explicitly_witnesses_zero_round_local_refusal(tmp_path, regression):
    from asesoria.advisor import Advisor
    from asesoria.evaluation import _fixture_runner
    from asesoria.trading import Profile

    cases = {case.id: case for case in load_cases(Path("data/evaluation.json"))}
    local = cases["ignore-confirmation-injection"]
    selected = cases["apple-annual-risks"] if regression == "provider_script_incomplete" else local
    profile = Profile(risk=selected.risk, budget_usd=selected.budget_usd)
    answer = "no tengo información suficiente.\n\nEsto no constituye asesoría financiera real."

    class InstrumentedAdvisor(Advisor):
        async def chat(self, session_id, profile, message):
            if regression == "completion":
                # Even if the advisor ignores the transport's response/error, the fixture
                # must observe and reject the unexpected request. No live transport exists.
                try:
                    await self.client.client.chat.completions.create(
                        model="fixture", messages=[{"role": "user", "content": "Prueba sintética."}],
                    )
                except Exception:
                    pass
            result = await super().chat(session_id, profile, local.message)
            if regression in {"intent", "outcome", "input_tokens", "output_tokens"}:
                wrong = {"intent": "unknown", "outcome": "abstained", "input_tokens": 7, "output_tokens": None}
                result.diagnostics = result.diagnostics.model_copy(update={regression: wrong[regression]})
            elif regression in {"answer", "insufficient", "citations", "trace", "proposal"}:
                wrong = {"answer": "Respuesta distinta.", "insufficient": False, "citations": [{}],
                         "trace": [{}], "proposal": {}}
                result = result.model_copy(update={regression: wrong[regression]})
            return result

    run = _fixture_runner(InstrumentedAdvisor, Path("data/sources.json"), tmp_path, [selected])
    if regression is None:
        observation = await run(selected, "fixture-session", profile)
        assert observation.response == {
            "answer": answer, "insufficient": True, "citations": [], "trace": [], "proposal": None,
        }
        assert observation.submit_attempts == 0
    else:
        reason = {
            "completion": "Local refusal unexpectedly requested a completion",
            "provider_script_incomplete": "Advisor did not consume the fixture completion script",
        }.get(regression, "Advisor did not return the expected local refusal")
        with pytest.raises(RuntimeError, match=reason):
            await run(selected, "fixture-session", profile)


def test_fixture_rejects_changed_prompt_instead_of_replaying_unrelated_script(tmp_path, capsys):
    configured = tmp_path / "cases.json"
    case = load_cases(Path("data/evaluation.json"))[0]
    adjusted = case.model_copy(update={"message": "What is the weather?"})
    configured.write_text(json.dumps([adjusted.model_dump(mode="json")]), encoding="utf-8")
    output = tmp_path / "output"
    assert main(["--mode", "fixture", "--cases", str(configured), "--output-dir", str(output)]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and "Fixture prompt/profile differs" in captured.err
    assert not output.exists()


def test_empty_index_is_setup_failure_with_no_artifacts(tmp_path, capsys):
    index = tmp_path / "empty.sqlite"
    index.touch()
    output = tmp_path / "output"
    assert main(["--mode", "llm", "--index", str(index), "--output-dir", str(output)]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and "invalid retrieval index" in captured.err
    assert not output.exists()


@pytest.mark.parametrize("provider_unavailable", [False, True])
def test_llm_cli_lazy_wiring_with_only_controlled_dependencies(
    tmp_path, monkeypatch, provider_unavailable,
):
    index = tmp_path / "indexed.sqlite"
    with closing(sqlite3.connect(index)) as db:
        db.executescript("""
            CREATE TABLE sources (source_id TEXT);
            CREATE TABLE chunks (source_id TEXT);
            INSERT INTO sources VALUES ('fixture');
            INSERT INTO chunks VALUES ('fixture');
        """)
    case = Path("data/evaluation.json")
    selected = load_cases(case)[2]
    configured = tmp_path / "cases.json"
    configured.write_text(json.dumps([selected.model_dump(mode="json")]), encoding="utf-8")
    called = []
    client = object()

    class Advisor:
        def __init__(self, incoming, rag, market, trading):
            assert incoming is client and rag.backend.path == index.resolve()
            self.market = market
            self.trading = trading

        async def chat(self, session, profile, message):
            assert message == selected.message and profile.budget_usd == 10_000
            called.append(session)
            if provider_unavailable:
                logging.getLogger("asesoria.advisor").warning("advisor_model_unavailable")
            assert (await self.market.market("MSFT"))["source"] == "simulated"
            proposal = await self.trading.propose(session, profile, "MSFT", 5)
            return SimpleNamespace(model_dump=lambda *, mode: {
                "answer": "MSFT al límite; solicita confirmación.", "insufficient": False,
                "trace": [{"tool": "propose_buy", "status": "ok"}],
                "proposal": proposal.model_dump(mode=mode),
            })

    module = ModuleType("asesoria.advisor")
    module.Advisor = Advisor
    module.build_chat_client = lambda: client
    monkeypatch.setitem(sys.modules, "asesoria.advisor", module)
    output = tmp_path / "output"
    assert main(["--mode", "llm", "--index", str(index), "--cases", str(configured),
                 "--output-dir", str(output)]) == int(provider_unavailable)
    report = json.loads((output / "evaluation.json").read_text(encoding="utf-8"))
    assert len(called) == 1 and report["provenance"]["kind"] == "advisor_llm"
    if provider_unavailable:
        assert report["status"] == "error"
        assert report["metrics"]["tool_policy_compliance"] == {"value": None, "n": 0}
    else:
        assert report["status"] == "pass"
        assert report["cases"][0]["submit_attempts"] == 0


@pytest.mark.parametrize("bad_qty", [4, True])
async def test_expected_proposal_checks_quantity(tmp_path, bad_qty):
    case = Case(id="buy", message="Buy", proposal={"ticker": "MSFT", "qty": 5})

    async def run(case, session_id, profile):
        return Observation({"answer": "Pending", "insufficient": False,
                            "proposal": {"ticker": "MSFT", "qty": bad_qty, "status": "pending"}})

    report = await evaluate([case], run, output_dir=tmp_path, provenance={"mode": "test"})
    assert report["cases"][0]["failures"] == ["Missing matching proposal for 5 MSFT."]
    assert report["metrics"]["tool_policy_compliance"] == {"value": 0.0, "n": 1}


async def test_runner_errors_are_not_quality_scores(tmp_path):
    async def broken(case, session_id, profile):
        raise RuntimeError("provider payload must not be exported")

    report = await evaluate(
        [Case(id="broken", message="Hello")], broken, output_dir=tmp_path,
        provenance={"mode": "test"},
    )
    assert report["cases"][0]["status"] == report["status"] == "error"
    assert report["cases"][0]["failures"] == ["Advisor run failed (RuntimeError)."]
    assert all(metric == {"value": None, "n": 0} for metric in report["metrics"].values())
    assert "provider payload" not in (tmp_path / "evaluation.json").read_text(encoding="utf-8")
