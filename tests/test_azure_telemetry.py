import json
from contextlib import AsyncExitStack
from pathlib import Path

import pytest
from azure.core.exceptions import ResourceNotFoundError

from asesoria.settings import TelemetrySettings
from asesoria.telemetry import TurnMetrics

TABLE = "AsesoriaInteractions"
CLIENT_ID = "fecaeed2-b039-45a5-8351-12491d058805"


def settings(account="asesoriametrics"):
    return TelemetrySettings(
        ASESORIA_TELEMETRY_BACKEND="azure_table", ASESORIA_TELEMETRY_AZURE_ACCOUNT=account,
        ASESORIA_TELEMETRY_AZURE_TABLE=TABLE, ASESORIA_TELEMETRY_AZURE_CLIENT_ID=CLIENT_ID,
    )


async def test_table_adapter_uses_identity_scoped_origin_and_merges_votes(monkeypatch):
    from asesoria import azure_telemetry as azure

    evidence = []

    class Identity:
        def __init__(self, *, client_id):
            evidence.append(("identity", client_id))

        async def close(self):
            evidence.append("close identity")

    class Client:
        def __init__(self, *, endpoint, table_name, credential, retry_total, **kwargs):
            assert isinstance(credential, Identity)
            evidence.append(("client", endpoint, table_name, retry_total))
            self.entities = {}

        async def create_entity(self, entity):
            self.entities[entity["PartitionKey"], entity["RowKey"]] = entity
            evidence.append(entity.copy())

        async def update_entity(self, entity, *, mode):
            assert mode.value == "merge" and set(entity) == {"PartitionKey", "RowKey", "vote"}
            key = entity["PartitionKey"], entity["RowKey"]
            if key not in self.entities:
                raise ResourceNotFoundError("Missing in fixture")
            self.entities[key].update(entity)
            evidence.append(self.entities[key].copy())

        async def close(self):
            evidence.append("close client")

    monkeypatch.setattr(azure, "TableClient", Client)
    monkeypatch.setattr(azure, "ManagedIdentityCredential", Identity)
    async with AsyncExitStack() as resources:
        sink = azure.build_azure_telemetry(settings(), resources)
        turn = TurnMetrics("turn", "2026-12-20T00:00:00+00:00", "research", "answered",
                           None, 13, 25, 2, 0, 1)
        await sink.record("partition", turn)
        assert not await sink.vote("another", "turn", "up")
        assert await sink.vote("partition", "turn", "up")
        assert await sink.vote("partition", "turn", "down")
    assert evidence[:3] == [
        ("identity", CLIENT_ID), ("client", "https://asesoriametrics.table.core.windows.net", TABLE, 0),
        {"PartitionKey": "partition", "RowKey": "turn", "timestamp_utc": turn.timestamp_utc,
         "intent": "research", "outcome": "answered", "output_tokens": 13, "latency_ms": 25,
         "tool_calls": 2, "tool_errors": 0, "citation_count": 1},
    ]
    assert [item["vote"] for item in evidence[3:5]] == ["up", "down"]
    assert evidence[5:] == ["close client", "close identity"]


async def test_warmup_requests_the_storage_token_from_the_table_identity(monkeypatch):
    from asesoria import azure_telemetry as azure

    scopes = []

    class Identity:
        def __init__(self, *, client_id):
            assert client_id == CLIENT_ID

        async def get_token(self, *requested):
            scopes.append(requested)

        async def close(self):
            pass

    class Client:
        def __init__(self, *, credential, **kwargs):
            assert isinstance(credential, Identity)

        async def close(self):
            pass

    monkeypatch.setattr(azure, "TableClient", Client)
    monkeypatch.setattr(azure, "ManagedIdentityCredential", Identity)
    async with AsyncExitStack() as resources:
        await azure.build_azure_telemetry(settings(), resources).warm()
    assert scopes == [("https://storage.azure.com/.default",)]


async def test_real_async_table_client_constructs_and_closes_without_a_network_call():
    from asesoria.azure_telemetry import build_azure_telemetry

    async with AsyncExitStack() as resources:
        store = build_azure_telemetry(settings(), resources)
        assert store.table.table_name == TABLE
        assert store.table.account_name == "asesoriametrics"


@pytest.mark.parametrize("account", ["", "unapproved.example", "a/b", "UPPER"])
async def test_account_is_a_storage_name_not_an_endpoint(account):
    from asesoria.azure_telemetry import build_azure_telemetry

    async with AsyncExitStack() as resources:
        with pytest.raises(ValueError, match="storage account"):
            build_azure_telemetry(settings(account), resources)


def test_arm_has_table_bound_identity_and_private_disabled_trading_defaults():
    root = Path(__file__).resolve().parents[1] / "deploy"
    table = json.loads((root / "telemetry.json").read_text(encoding="utf-8"))
    storage, entity, role = table["resources"]
    assert storage["sku"]["name"] == "Standard_LRS" and storage["kind"] == "StorageV2"
    assert storage["properties"] == {
        "supportsHttpsTrafficOnly": True, "minimumTlsVersion": "TLS1_2",
        "allowBlobPublicAccess": False, "allowSharedKeyAccess": False,
    }
    assert entity["type"] == "Microsoft.Storage/storageAccounts/tableServices/tables"
    assert "/tableServices/default/tables/" in role["scope"]
    assert "0a9a7e1f-b9d0-4cc4-a60d-0319b160aaa3" in role["properties"]["roleDefinitionId"]
    assert role["properties"]["principalId"] == "[parameters('identityPrincipalId')]"
    app = json.loads((root / "containerapp.json").read_text(encoding="utf-8"))
    properties = app["resources"][0]["properties"]
    assert not properties["configuration"]["ingress"]["external"]
    assert properties["template"]["scale"] == {"minReplicas": 0, "maxReplicas": 1}
    env = {row["name"]: row.get("value") for row in properties["template"]["containers"][0]["env"]}
    assert env["ASESORIA_TRADE_ENABLED"] == "false"
    assert "'off'" in env["ASESORIA_TELEMETRY_BACKEND"]
    assert env["ASESORIA_TELEMETRY_AZURE_CLIENT_ID"] == "[parameters('identityClientId')]"
