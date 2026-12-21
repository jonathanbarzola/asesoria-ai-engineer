import asyncio
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from asesoria.advisor import ChatDiagnostics, ChatResult, ToolTrace
from asesoria.api import MAX_BODY, create_app

AUTH = {"Authorization": "Bearer test-experience-only"}
PROFILE = {"risk": "moderate", "budget_usd": "10000"}


class AdvisorFixture:
    @staticmethod
    def redact(text):
        return text

    async def chat(self, session_id, profile, message, *, history):
        return ChatResult(
            answer="A documented reply, not shared with the store.", insufficient=False, citations=[],
            proposal=None, trace=[ToolTrace(tool="search_knowledge", arguments={"query": message},
                                            status="ok", output={})],
            diagnostics=ChatDiagnostics(intent="research", outcome="answered",
                                        input_tokens=32, output_tokens=None),
        )


class MemorySink:
    def __init__(self):
        self.turns = {}
        self.votes = {}
        self.down = False

    async def record(self, partition, turn):
        if self.down:
            raise OSError("sensitive backend message must not enter logs")
        self.turns[partition, turn.id] = turn

    async def vote(self, partition, turn_id, vote):
        key = partition, turn_id
        if self.down:
            raise OSError("sensitive backend message must not enter logs")
        if key not in self.turns:
            return False
        self.votes[key] = vote
        return True


def start(client):
    result = client.post("/sessions", json=PROFILE, headers=AUTH)
    assert result.status_code == 201
    return f"/sessions/{result.json()['session_id']}"


def test_only_the_shell_is_public_and_has_inert_content():
    with TestClient(create_app(api_token="test-experience-only")) as client:
        result = client.get("/")
        assert result.status_code == 200 and "Hola, soy AsesorIA." in result.text
        assert "test-experience-only" not in result.text and 'src="/assets/chat.js"' in result.text
        for directive in ("default-src 'none'", "connect-src 'self'", "frame-ancestors 'none'",
                          "form-action 'none'"):
            assert directive in result.headers["content-security-policy"]
        for path, media_type in (("/assets/chat.css", "text/css"),
                                 ("/assets/chat.js", "text/javascript")):
            asset = client.get(path)
            assert asset.status_code == 200 and asset.headers["content-type"].startswith(media_type)
            assert asset.headers["x-content-type-options"] == "nosniff"
        assert client.get("/assets/other").status_code == 401
        assert client.post("/sessions", json=PROFILE).status_code == 401
        assert client.post("/", json={}).status_code == 401


def test_only_the_owning_turn_can_be_rated_and_metadata_contains_no_text():
    sink = MemorySink()
    with TestClient(create_app(api_token="test-experience-only", advisor=AdvisorFixture(),
                              telemetry=sink)) as client:
        owner, other = start(client), start(client)
        message = "A research question that must not be stored as telemetry."
        result = client.post(owner + "/chat", json={"message": message}, headers=AUTH)
        assert result.status_code == 200
        view = result.json()["interaction"]
        assert view == {"id": view["id"], "intent": "research", "outcome": "answered",
                        "input_tokens": 32, "output_tokens": None, "latency_ms": view["latency_ms"],
                        "tool_calls": 1, "feedback_enabled": True}
        assert view["latency_ms"] >= 0
        (key, stored), = sink.turns.items()
        assert stored.id == view["id"] and stored.citation_count == 0 and stored.tool_errors == 0
        assert message not in repr(stored) and result.json()["answer"] not in repr(stored)
        assert stored.timestamp_utc.endswith("+00:00") and key[0] != owner.rsplit("/", 1)[-1]
        stem = f"/interactions/{view['id']}/feedback"
        assert client.put(owner + stem, json={"vote": "up"}).status_code == 401
        impossible = client.put(other + stem, json={"vote": "up"}, headers=AUTH)
        assert (impossible.status_code, impossible.json()) == (404, {"detail": "Interacción no encontrada."})
        invalid = client.put(owner + stem, json={"vote": "up", "text": message}, headers=AUTH)
        assert (invalid.status_code, invalid.json()) == (422, {"detail": "Solicitud inválida."})
        large = client.put(owner + stem, content=b"a" * (MAX_BODY + 1), headers=AUTH)
        assert (large.status_code, large.json()) == (413, {"detail": "Solicitud demasiado grande."})
        assert sink.votes == {} and len(sink.turns) == 1
        for vote in ("up", "up", "down"):
            result = client.put(owner + stem, json={"vote": vote}, headers=AUTH)
            assert (result.status_code, result.json()) == (200, {"vote": vote})
        assert sink.votes == {key: "down"} and len(sink.turns) == 1


def test_storage_outage_neither_changes_answer_nor_fake_acknowledges_feedback(caplog):
    sink = MemorySink()
    sink.down = True
    with TestClient(create_app(api_token="test-experience-only", advisor=AdvisorFixture(),
                              telemetry=sink)) as client:
        owner = start(client)
        result = client.post(owner + "/chat", json={"message": "Research"}, headers=AUTH)
        assert result.status_code == 200 and result.json()["insufficient"] is False
        view = result.json()["interaction"]
        assert view["feedback_enabled"] is False
        feedback = client.put(f"{owner}/interactions/{view['id']}/feedback", json={"vote": "up"}, headers=AUTH)
        assert (feedback.status_code, feedback.json()) == (503, {"detail": "No se pudo guardar el voto."})
        assert sink.turns == {} and sink.votes == {}
        assert "sensitive backend message" not in caplog.text and "test-experience-only" not in caplog.text


class ColdCredentialSink(MemorySink):
    """A store whose first credential acquisition outlasts the metrics deadline."""

    def __init__(self, warm_delay=1.0):
        super().__init__()
        self.warm_delay, self.token = warm_delay, None

    async def warm(self):
        await asyncio.sleep(self.warm_delay)
        self.token = "cached"

    async def record(self, partition, turn):
        if self.token is None:
            await self.warm()
        await super().record(partition, turn)


def test_cold_metrics_credential_is_acquired_before_the_first_turn():
    sink = ColdCredentialSink()
    with TestClient(create_app(api_token="test-experience-only", advisor=AdvisorFixture(),
                              telemetry=sink)) as client:
        owner = start(client)
        result = client.post(owner + "/chat", json={"message": "Research"}, headers=AUTH)
    assert result.status_code == 200 and result.json()["interaction"]["feedback_enabled"] is True
    assert len(sink.turns) == 1


def test_stuck_or_failing_metrics_warmup_blocks_neither_startup_nor_chat(monkeypatch, caplog):
    import asesoria.api

    class BrokenSink(MemorySink):
        async def warm(self):
            raise OSError("sensitive identity endpoint detail")

    monkeypatch.setattr(asesoria.api, "TELEMETRY_WARMUP_TIMEOUT", 0.05)
    for sink in (ColdCredentialSink(warm_delay=0.3), BrokenSink()):
        with TestClient(create_app(api_token="test-experience-only", advisor=AdvisorFixture(),
                                  telemetry=sink)) as client:
            owner = start(client)
            result = client.post(owner + "/chat", json={"message": "Research"}, headers=AUTH)
        assert result.status_code == 200 and result.json()["insufficient"] is False
        assert result.json()["interaction"]["feedback_enabled"] is True
    assert "sensitive identity endpoint detail" not in caplog.text
    assert "interaction_metrics_warmup_unavailable" in caplog.text


def test_missing_feedback_does_not_initialize_sqlite(tmp_path):
    from asesoria.telemetry import SQLiteTelemetry

    path = tmp_path / "subdirectory" / "metrics.sqlite3"
    with TestClient(create_app(api_token="test-experience-only", telemetry=SQLiteTelemetry(path))) as client:
        owner = start(client)
        response = client.put(f"{owner}/interactions/{uuid4()}/feedback", json={"vote": "down"}, headers=AUTH)
    assert (response.status_code, response.json()) == (404, {"detail": "Interacción no encontrada."})
    assert not path.parent.exists()


@pytest.mark.parametrize("setup", [("VACUUM",), ("CREATE TABLE other (value TEXT)", "INSERT INTO other VALUES ('keep')")])
def test_feedback_against_existing_sqlite_without_interactions_returns_not_found(tmp_path, setup):
    import sqlite3
    from contextlib import closing

    from asesoria.telemetry import SQLiteTelemetry

    path = tmp_path / "metrics.sqlite3"
    with closing(sqlite3.connect(path)) as connection, connection:
        for statement in setup:
            connection.execute(statement)
    before = path.read_bytes()

    with TestClient(create_app(api_token="test-experience-only", telemetry=SQLiteTelemetry(path))) as client:
        owner = start(client)
        response = client.put(f"{owner}/interactions/{uuid4()}/feedback", json={"vote": "down"}, headers=AUTH)

    assert path.read_bytes() == before
    assert set(tmp_path.iterdir()) == {path}
    assert (response.status_code, response.json()) == (404, {"detail": "Interacción no encontrada."})


def test_feedback_reaches_a_compatible_table_whatever_its_name_case(tmp_path):
    import sqlite3
    from contextlib import closing

    from asesoria.telemetry import SQLiteTelemetry

    path = tmp_path / "metrics.sqlite3"
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("""
            CREATE TABLE Interactions (
                partition_key TEXT NOT NULL, turn_id TEXT NOT NULL, metrics TEXT NOT NULL,
                vote TEXT CHECK (vote IN ('up', 'down')), PRIMARY KEY (partition_key, turn_id)
            )
            """)
    with TestClient(create_app(api_token="test-experience-only", advisor=AdvisorFixture(),
                              telemetry=SQLiteTelemetry(path))) as client:
        owner = start(client)
        turn = client.post(owner + "/chat", json={"message": "Research"}, headers=AUTH).json()["interaction"]
        assert turn["feedback_enabled"] is True
        for vote in ("up", "down"):
            result = client.put(f"{owner}/interactions/{turn['id']}/feedback", json={"vote": vote}, headers=AUTH)
            assert (result.status_code, result.json()) == (200, {"vote": vote})


@pytest.mark.parametrize("setup", ["view", "corrupt"])
def test_unusable_sqlite_feedback_is_unavailable_without_writes(tmp_path, setup):
    import sqlite3
    from contextlib import closing

    from asesoria.telemetry import SQLiteTelemetry

    path = tmp_path / "metrics.sqlite3"
    if setup == "corrupt":
        path.write_bytes(b"not a database" * 100)
    else:
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("CREATE TABLE real_t (partition_key TEXT, turn_id TEXT, metrics TEXT, vote TEXT)")
            connection.execute("CREATE VIEW interactions AS SELECT * FROM real_t")
    before = path.read_bytes()

    with TestClient(create_app(api_token="test-experience-only", telemetry=SQLiteTelemetry(path))) as client:
        owner = start(client)
        response = client.put(f"{owner}/interactions/{uuid4()}/feedback", json={"vote": "up"}, headers=AUTH)

    assert (response.status_code, response.json()) == (503, {"detail": "No se pudo guardar el voto."})
    assert path.read_bytes() == before
    assert set(tmp_path.iterdir()) == {path}


async def test_sqlite_feedback_is_durable_and_partition_bound(tmp_path):
    from asesoria.telemetry import SQLiteTelemetry, TurnMetrics

    path = tmp_path / "metrics.sqlite3"
    turn = TurnMetrics(id="turn", timestamp_utc="2026-12-20T00:00:00+00:00", intent="research",
                       outcome="answered", input_tokens=None, output_tokens=9, latency_ms=40,
                       tool_calls=1, tool_errors=0, citation_count=1)
    await SQLiteTelemetry(path).record("partition", turn)
    reopened = SQLiteTelemetry(path)
    assert not await reopened.vote("another", turn.id, "up")
    assert await reopened.vote("partition", turn.id, "up")
    assert await SQLiteTelemetry(path).vote("partition", turn.id, "down")
