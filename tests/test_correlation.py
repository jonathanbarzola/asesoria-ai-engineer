import logging

import pytest
from fastapi.testclient import TestClient
from test_advisor import PROFILE, Rag, Script, call, final
from test_api import AUTH, create_app, session

from asesoria.advisor import Advisor, interaction_id
from asesoria.evaluation import _observe_advisor


def test_events_join_only_their_own_interaction_and_omit_financial_values(caplog):
    script = Script(
        [call("calculate", operation="multiply", a="1999", b="3")],
        final("Sin datos.", insufficient=True),
        [call("lookup_suitability", symbol="MSFT")],
        final("Sin datos.", insufficient=True),
    )
    sdk = script.sdk()
    app = create_app(
        api_token="test-api-token",
        advisor=Advisor(
            script.client(sdk),
            Rag(),
            None,
            None,
        ),
    )
    with TestClient(app) as client, caplog.at_level(logging.INFO, logger="asesoria.advisor"):
        ids = []
        for message in ("¿Cuánto son 3 acciones de 1999?", "¿Es idóneo comprar MSFT?"):
            result = client.post(
                f"/sessions/{session(client)}/chat",
                headers=AUTH,
                json={"message": message},
            ).json()
            ids.append(result["interaction"]["id"])
            assert result["trace"][0]["duration_ms"] >= 0
        assert ids[0] != ids[1]
        events = [r.tool_event for r in caplog.records if hasattr(r, "tool_event")]
        assert [event["interaction_id"] for event in events] == ids
        payload = [(event["arguments"], event["output"]) for event in events]
        assert not any(
            value in str(payload) for value in ("1999", "5997", "3500.00", "test-api-token")
        )
        assert interaction_id.get() is None


async def test_outer_timeout_does_not_earn_abstention_credit(monkeypatch, tmp_path):
    async def timeout(*args, **kwargs):
        raise TimeoutError

    monkeypatch.setattr("asesoria.advisor.Agent.run", timeout)
    script = Script()
    async with script.sdk() as sdk:
        with pytest.raises(RuntimeError, match="model unavailable"):
            await _observe_advisor(
                Advisor,
                script.client(sdk),
                Rag(),
                tmp_path,
                "test",
                PROFILE,
                "¿Cuál es el presupuesto privado de Microsoft?",
            )
