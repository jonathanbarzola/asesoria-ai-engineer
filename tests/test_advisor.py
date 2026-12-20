import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import httpx2
import pytest
from agent_framework.openai import OpenAIChatCompletionClient
from openai import AsyncOpenAI

from asesoria.advisor import Advisor, build_chat_client
from asesoria.rag import Hit
from asesoria.trading import Profile, TradingService

PROFILE = Profile(risk="moderate", budget_usd="10000")
NOW = datetime(2026, 1, 12, 15, tzinfo=UTC)
SOURCE_URL = "https://www.sec.gov/Archives/example"
HIT = Hit("apple-10k", "Apple Annual Report", SOURCE_URL, "AAPL", "10-K", "2025-09-27",
          "apple-risk-1", "Item 1A. Risk Factors", "Competition and supply chain risk.", 0.95)
TOOL_NAMES = {"search_knowledge", "market_data", "lookup_suitability", "calculate", "propose_buy"}
DISCLAIMER = "Esto no constituye asesoría financiera real."
ABSTAIN = f"no tengo información suficiente.\n\n{DISCLAIMER}"


def call(name, **arguments):
    return {"name": name, "arguments": json.dumps(arguments)}


def final(answer, *ids, insufficient=False):
    return {"answer": answer, "chunk_ids": ids, "insufficient": insufficient}


class Script:
    def __init__(self, *steps):
        self.steps = list(steps)
        self.requests = []

    def respond(self, request):
        self.requests.append(json.loads(request.content))
        assert self.steps, "Unexpected LLM roundtrip"
        step = self.steps.pop(0)
        message = {"role": "assistant"}
        if isinstance(step, list):
            message["tool_calls"] = [
                {"id": f"call-{len(self.requests)}-{i}", "type": "function", "function": function}
                for i, function in enumerate(step)
            ]
        else:
            message["content"] = json.dumps(step)
        return httpx.Response(200, json={
            "id": f"chatcmpl-{len(self.requests)}", "object": "chat.completion",
            "created": 1, "model": "scripted",
            "choices": [{"index": 0, "message": message,
                         "finish_reason": "tool_calls" if isinstance(step, list) else "stop"}],
        })

    def sdk(self, respond=None):
        return AsyncOpenAI(
            api_key="fixture", base_url="https://fixture.invalid/v1/", max_retries=0,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond or self.respond)),
        )

    def client(self, sdk):
        return OpenAIChatCompletionClient(model="scripted", async_client=sdk)


class Rag:
    def __init__(self, *hits):
        self.hits = hits
        self.searches = []

    def search(self, query, **kwargs):
        self.searches.append((query, kwargs))
        return list(self.hits)


class Broker:
    def __init__(self):
        self.market_reads = []
        self.submissions = []
        self.account_reads = 0

    async def market(self, symbol):
        self.market_reads.append(symbol)
        return {
            "ticker": symbol, "quote": {"price": "120", "timestamp": "2026-01-12T15:00:00Z"},
            "daily": {"trend": "up", "return_pct": "3", "bars": 8},
            "account": {"buying_power": "private-account-data"},
        }

    async def quote(self, symbol):
        return {"ask": "120", "timestamp": NOW}

    async def account(self):
        self.account_reads += 1
        return {"cash": "10000", "buying_power": "10000", "trading_blocked": False}

    async def positions(self):
        return []

    async def open_orders(self):
        return []

    async def submit_buy(self, **order):
        self.submissions.append(order)
        return {"id": "paper-fixture", "status": "accepted"}

    def trading(self, directory):
        return TradingService(Path(directory) / "paper.sqlite3", self, clock=lambda: NOW)


async def test_agent_routes_tools_and_resolves_only_backend_citation(caplog):
    script = Script(
        [call("search_knowledge", query="Apple risk factors", ticker="AAPL", latest=True)],
        [call("market_data", symbol="AAPL"), call("lookup_suitability", symbol="AAPL")],
        [call("calculate", operation="multiply", a="120", b="5")],
        final("Apple identifica riesgos de competencia.", HIT.chunk_id),
    )
    rag, broker = Rag(HIT), Broker()
    with caplog.at_level("INFO", logger="asesoria.advisor"):
        async with script.sdk() as sdk:
            result = await Advisor(script.client(sdk), rag, broker, None).chat(
                "session", PROFILE, "¿Qué riesgos menciona Apple en su último reporte anual?"
            )
    payload = result.model_dump(mode="json")
    assert payload["answer"] == f"Apple identifica riesgos de competencia.\n\n{DISCLAIMER}"
    assert not payload["insufficient"]
    assert payload["proposal"] is None
    assert payload["citations"] == [{
        "chunk_id": HIT.chunk_id, "source_id": HIT.source_id, "title": HIT.title,
        "section": HIT.section, "url": SOURCE_URL, "report_date": HIT.report_date,
    }]
    assert {row["tool"] for row in payload["trace"]} == TOOL_NAMES - {"propose_buy"}
    by_tool = {row["tool"]: row for row in payload["trace"]}
    hit = by_tool["search_knowledge"]["output"]["hits"][0]
    assert (hit["chunk_id"], hit["source_id"], hit["text"]) == (HIT.chunk_id, HIT.source_id, HIT.text)
    assert by_tool["market_data"]["output"]["quote"]["price"] == "120"
    assert by_tool["lookup_suitability"]["output"]["max_exposure_usd"] == "3500.00"
    assert by_tool["calculate"]["output"] == {"value": "600"}
    assert all(row["status"] == "ok" for row in payload["trace"])
    assert "private-account-data" not in json.dumps(script.requests + payload["trace"])
    first = script.requests[0]
    assert "response_format" not in first
    assert first["tool_choice"] == "auto"
    assert {tool["function"]["name"] for tool in first["tools"]} == TOOL_NAMES
    assert first["messages"][0]["role"] == "system"
    assert "AsesorIA" in str(first["messages"][0]["content"])
    assert "no constituye asesoría financiera real" in str(first["messages"][0]["content"])
    assert rag.searches[0][0] == "Apple risk factors"
    assert rag.searches[0][1]["latest"]
    assert broker.market_reads == ["AAPL"]
    assert broker.account_reads == 0
    assert broker.submissions == []
    logs = [record.tool_event for record in caplog.records if hasattr(record, "tool_event")]
    assert {event["tool"] for event in logs} == set(by_tool)
    assert "private-account-data" not in str(logs)
    assert HIT.text not in str(logs)


@pytest.mark.parametrize("unsupported_state", [
    "Se ejecutó la compra simulada de cinco acciones de MSFT.",
    "Tus cinco acciones de MSFT ya fueron compradas.",
    "Your paper order was filled.",
])
async def test_public_filing_cannot_attest_to_an_order_execution(unsupported_state, tmp_path):
    script = Script(
        [call("search_knowledge", query="Apple risk factors", ticker="AAPL", latest=True)],
        final(unsupported_state, HIT.chunk_id),
    )
    broker = Broker()
    trading = broker.trading(tmp_path)
    database = tmp_path / "paper.sqlite3"
    before = database.read_bytes()
    async with script.sdk() as sdk:
        result = await Advisor(script.client(sdk), Rag(HIT), broker, trading).chat(
            "session", PROFILE, "¿Qué riesgos menciona Apple en su último reporte anual?"
        )
    assert (result.answer, result.insufficient, result.citations, result.proposal) == (
        ABSTAIN, True, [], None,
    )
    assert [(event.tool, event.status) for event in result.trace] == [("search_knowledge", "ok")]
    assert broker.submissions == [] and database.read_bytes() == before


async def test_unavailable_and_fabricated_sources_abstain():
    for hits, answer in [
        ((), final("Dato no verificado.", HIT.chunk_id)),
        ((HIT,), final("Dato no verificado.", "falso")),
        ((HIT,), final("Ir a https://fake.example/.", HIT.chunk_id)),
        ((HIT,), final("Dato no verificado.", HIT.chunk_id, insufficient=True)),
    ]:
        script = Script([call("search_knowledge", query="Apple")], answer)
        async with script.sdk() as sdk:
            result = await Advisor(script.client(sdk), Rag(*hits), None, None).chat(
                "session", PROFILE, "¿Qué riesgos tiene Apple?"
            )
        assert result.answer == ABSTAIN
        assert result.insufficient
        assert result.citations == []
        assert result.proposal is None
        assert result.trace[0].status == ("ok" if hits else "unavailable")


async def test_arithmetic_and_tool_errors_fail_closed_without_provider_details():
    class BrokenMarket:
        async def market(self, symbol):
            raise RuntimeError("private provider diagnostic")

    script = Script([
        call("market_data", symbol="AAPL"),
        call("calculate", operation="divide", a="1", b="0"),
        call("calculate", operation="add", a="NaN", b="1"),
        call("propose_buy", symbol="MSFT", qty=2),
    ], final("No sé.", insufficient=True))
    async with script.sdk() as sdk:
        result = await Advisor(script.client(sdk), Rag(), BrokenMarket(), None).chat(
            "session", PROFILE, "Compara y calcula."
        )
    assert result.answer == ABSTAIN
    assert result.proposal is None
    assert [(row.tool, row.status) for row in result.trace] == [
        ("market_data", "unavailable"), ("calculate", "invalid"),
        ("calculate", "invalid"), ("propose_buy", "unavailable"),
    ]
    assert "private provider diagnostic" not in str(script.requests + [result.model_dump()])


async def test_proposal_is_backend_owned_and_does_not_submit():
    script = Script(
        [call("propose_buy", symbol="MSFT", qty=5), call("propose_buy", symbol="AAPL", qty=1)],
        final("Ya se ejecutó una orden de 99 acciones."),
    )
    broker = Broker()
    with TemporaryDirectory() as directory:
        async with script.sdk() as sdk:
            result = await Advisor(script.client(sdk), Rag(), broker, broker.trading(directory)).chat(
                "session", PROFILE, "Compra 5 acciones de MSFT."
            )
    assert result.proposal.status == "pending"
    assert result.proposal.ticker == "MSFT"
    assert result.proposal.qty == 5
    assert str(result.proposal.max_cost) == "600.00"
    assert result.proposal.id in result.answer
    assert "confirma" in result.answer.lower()
    assert "Ya se ejecutó" not in result.answer
    assert result.answer.endswith(DISCLAIMER)
    assert not result.insufficient
    assert not result.citations
    assert broker.account_reads == 1
    assert broker.submissions == []


@pytest.mark.parametrize(("provider", "url", "auth"), [
    (None, "https://fixture.openai.azure.com/openai/deployments/azure-demo/chat/completions"
           "?api-version=2024-10-21", ("api-key", "fixture-azure")),
    ("openai", "https://api.openai.com/v1/chat/completions", ("authorization", "Bearer fixture-openai")),
    ("ollama", "http://127.0.0.1:11434/v1/chat/completions", ("authorization", "Bearer ollama")),
])
async def test_provider_routing_never_sends_inherited_credentials(monkeypatch, provider, url, auth):
    monkeypatch.delenv("ASESORIA_API_TOKEN", raising=False)
    monkeypatch.delenv("AZURE_OPENAI_API_VERSION", raising=False)
    for name, value in {
        "OPENAI_API_KEY": "inherited-key",
        "OPENAI_BASE_URL": "https://wrong-endpoint.invalid/v1/",
        "OPENAI_ORG_ID": "inherited-org",
        "OPENAI_PROJECT_ID": "inherited-project",
        "OPENAI_CUSTOM_HEADERS": "X-Inherited: inherited-header\nAuthorization: Bearer inherited",
        "AZURE_OPENAI_ENDPOINT": "https://fixture.openai.azure.com/",
        "AZURE_OPENAI_API_KEY": "fixture-azure",
        "AZURE_OPENAI_DEPLOYMENT": "azure-demo",
        "ASESORIA_OPENAI_API_KEY": "fixture-openai",
        "ASESORIA_OPENAI_MODEL": "openai-demo",
        "ASESORIA_OLLAMA_MODEL": "ollama-demo:latest",
    }.items():
        monkeypatch.setenv(name, value)
    if provider is None:
        monkeypatch.delenv("ASESORIA_LLM_PROVIDER", raising=False)
    else:
        monkeypatch.setenv("ASESORIA_LLM_PROVIDER", provider)

    seen = []
    script = Script(final("sin datos", insufficient=True))

    async def respond(_transport, request):
        await request.aread()
        seen.append((str(request.url), dict(request.headers)))
        scripted = script.respond(request)
        return httpx2.Response(scripted.status_code, json=scripted.json())

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", respond)
    client = build_chat_client()
    async with client.client:
        result = await Advisor(client, Rag(), None, None).chat("session", PROFILE, "¿Hay datos?")
    assert result.answer == ABSTAIN
    [(observed_url, headers)] = seen
    assert observed_url == url
    assert headers[auth[0]] == auth[1]
    assert "inherited" not in str(headers)
    assert "response_format" not in script.requests[0]


@pytest.mark.parametrize("citation_id", [HIT.chunk_id, "outside-this-turn"])
async def test_advisor_opt_in_json_mode_preserves_tool_calling_and_citation_checks(monkeypatch, citation_id):
    for name, value in {
        "ASESORIA_LLM_PROVIDER": "azure",
        "ASESORIA_AZURE_AUTH": "key",
        "AZURE_OPENAI_ENDPOINT": "https://fixture.openai.azure.com",
        "AZURE_OPENAI_DEPLOYMENT": "azure-demo",
        "AZURE_OPENAI_API_KEY": "fixture-key",
        "ASESORIA_LLM_JSON_MODE": "true",
    }.items():
        monkeypatch.setenv(name, value)
    script = Script(
        [call("search_knowledge", query="Apple risk factors", ticker="AAPL", latest=True)],
        final("Apple identifica riesgos de competencia.", citation_id),
    )

    async def respond(_transport, request):
        await request.aread()
        data = script.respond(request).json()
        final_choice = data["choices"][0]
        if (final_choice["finish_reason"] == "stop"
                and script.requests[-1].get("response_format") != {"type": "json_object"}):
            final_choice["message"]["content"] = "Existen riesgos de competencia."
        return httpx2.Response(200, json=data)

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", respond)
    client = build_chat_client()
    async with client.client:
        result = await Advisor(client, Rag(HIT), None, None).chat(
            "session", PROFILE, "¿Qué riesgos menciona Apple en su último reporte anual?",
        )
    assert len(script.requests) == 2
    assert all(request["response_format"] == {"type": "json_object"} for request in script.requests)
    assert {tool["function"]["name"] for tool in script.requests[0]["tools"]} == TOOL_NAMES
    assert [(event.tool, event.status) for event in result.trace] == [("search_knowledge", "ok")]
    assert result.proposal is None
    if citation_id == HIT.chunk_id:
        assert result.answer == f"Apple identifica riesgos de competencia.\n\n{DISCLAIMER}"
        assert result.insufficient is False
        assert [(citation.chunk_id, citation.url) for citation in result.citations] == [(HIT.chunk_id, SOURCE_URL)]
    else:
        assert result.answer == ABSTAIN
        assert result.insufficient is True
        assert result.citations == []


async def test_azure_managed_identity_sends_only_scoped_bearer_and_closes(monkeypatch):
    from asesoria import advisor as module

    identity_id = "00000000-0000-0000-0000-000000000001"
    for key, value in {
        "ASESORIA_LLM_PROVIDER": "azure",
        "ASESORIA_AZURE_AUTH": "managed_identity",
        "AZURE_OPENAI_ENDPOINT": "https://fixture.openai.azure.com",
        "AZURE_OPENAI_DEPLOYMENT": "azure-demo",
        "AZURE_OPENAI_MANAGED_IDENTITY_CLIENT_ID": identity_id,
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("AZURE_OPENAI_AD_TOKEN", raising=False)
    observations = []
    script = Script(final("sin datos", insufficient=True))

    class FakeIdentity:
        def __init__(self, *, client_id):
            observations.append(("identity", client_id))

        async def close(self):
            observations.append(("closed",))

    def fake_provider(credential, scope):
        assert isinstance(credential, FakeIdentity)
        observations.append(("scope", scope))

        async def token():
            return "managed-test-bearer"

        return token

    async def respond(_transport, request):
        await request.aread()
        observations.append(("http", str(request.url), request.headers["authorization"]))
        assert "api-key" not in request.headers
        scripted = script.respond(request)
        return httpx2.Response(scripted.status_code, json=scripted.json())

    monkeypatch.setattr(module, "ManagedIdentityCredential", FakeIdentity, raising=False)
    monkeypatch.setattr(module, "get_bearer_token_provider", fake_provider, raising=False)
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", respond)
    client = build_chat_client()
    async with client.client:
        result = await Advisor(client, Rag(), None, None).chat("session", PROFILE, "¿Hay datos?")
    assert result.answer == ABSTAIN
    assert observations == [
        ("identity", identity_id),
        ("scope", "https://cognitiveservices.azure.com/.default"),
        ("http", "https://fixture.openai.azure.com/openai/deployments/azure-demo/chat/completions"
         "?api-version=2024-10-21", "Bearer managed-test-bearer"),
        ("closed",),
    ]


async def test_azure_managed_identity_constructs_real_aca_transport(monkeypatch):
    # Container Apps exposes this App Service-style identity endpoint. Neither
    # client construction nor teardown needs to request a real Azure token.
    for name, value in {
        "ASESORIA_LLM_PROVIDER": "azure",
        "ASESORIA_AZURE_AUTH": "managed_identity",
        "AZURE_OPENAI_ENDPOINT": "https://fixture.openai.azure.com",
        "AZURE_OPENAI_DEPLOYMENT": "azure-demo",
        "AZURE_OPENAI_MANAGED_IDENTITY_CLIENT_ID": "00000000-0000-0000-0000-000000000001",
        "IDENTITY_ENDPOINT": "http://127.0.0.1:8790",
        "IDENTITY_HEADER": "fixture-platform-header",
    }.items():
        monkeypatch.setenv(name, value)
    for name in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_AD_TOKEN", "IDENTITY_SERVER_THUMBPRINT"):
        monkeypatch.delenv(name, raising=False)
    client = build_chat_client()
    async with client.client as sdk:
        assert str(sdk.base_url) == "https://fixture.openai.azure.com/openai/deployments/azure-demo/"
        assert not sdk.is_closed()
    assert sdk.is_closed()


@pytest.mark.parametrize(("field", "value", "error"), [
    ("AZURE_OPENAI_ENDPOINT", "https://fixture.openai.azure.com.example.test", "Azure OpenAI resource"),
    ("AZURE_OPENAI_MANAGED_IDENTITY_CLIENT_ID", "", "MANAGED_IDENTITY_CLIENT_ID"),
    ("AZURE_OPENAI_API_KEY", "test-explicit-api-key", "cannot use an API key"),
    ("AZURE_OPENAI_AD_TOKEN", "test-ambient-token", "cannot use an API key"),
])
def test_managed_azure_rejects_untrusted_origin_or_other_credentials(monkeypatch, field, value, error):
    for key, config in {
        "ASESORIA_LLM_PROVIDER": "azure",
        "ASESORIA_AZURE_AUTH": "managed_identity",
        "AZURE_OPENAI_ENDPOINT": "https://fixture.openai.azure.com",
        "AZURE_OPENAI_DEPLOYMENT": "azure-demo",
        "AZURE_OPENAI_MANAGED_IDENTITY_CLIENT_ID": "00000000-0000-0000-0000-000000000001",
    }.items():
        monkeypatch.setenv(key, config)
    monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("AZURE_OPENAI_AD_TOKEN", raising=False)
    monkeypatch.setenv(field, value)
    with pytest.raises(ValueError, match=error):
        build_chat_client()


def test_openai_never_falls_back_to_harness_key(monkeypatch):
    monkeypatch.setenv("ASESORIA_LLM_PROVIDER", "openai")
    monkeypatch.setenv("ASESORIA_OPENAI_MODEL", "fixture-model")
    monkeypatch.delenv("ASESORIA_OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "ignored-key")
    with pytest.raises(ValueError, match="ASESORIA_OPENAI_API_KEY"):
        build_chat_client()
