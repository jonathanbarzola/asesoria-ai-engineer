"""Azure Storage Tables adapter for the privacy-minimized pilot metrics."""

import re
from contextlib import AsyncExitStack
from dataclasses import asdict
from uuid import UUID

from azure.core.exceptions import ResourceNotFoundError
from azure.data.tables import UpdateMode
from azure.data.tables.aio import TableClient
from azure.identity.aio import ManagedIdentityCredential

from .settings import TelemetrySettings
from .telemetry import TurnMetrics, Vote

STORAGE_SCOPE = "https://storage.azure.com/.default"


class AzureTableTelemetry:
    def __init__(self, table: TableClient, credential: ManagedIdentityCredential | None = None):
        self.table = table
        self.credential = credential

    async def warm(self) -> None:
        """Cache the storage token: a cold managed-identity token can outlast the metrics deadline."""
        if self.credential is not None:
            await self.credential.get_token(STORAGE_SCOPE)

    async def record(self, partition: str, turn: TurnMetrics) -> None:
        fields = asdict(turn)
        del fields["id"]
        await self.table.create_entity({
            "PartitionKey": partition,
            "RowKey": turn.id,
            **{key: value for key, value in fields.items() if value is not None},
        })

    async def vote(self, partition: str, turn_id: str, vote: Vote) -> bool:
        try:
            await self.table.update_entity(
                {"PartitionKey": partition, "RowKey": turn_id, "vote": vote},
                mode=UpdateMode.MERGE,
            )
        except ResourceNotFoundError:
            return False
        return True


def build_azure_telemetry(settings: TelemetrySettings, resources: AsyncExitStack) -> AzureTableTelemetry:
    account, table = settings.azure_account, settings.azure_table
    if not re.fullmatch(r"[a-z0-9]{3,24}", account):
        raise ValueError("Invalid Azure storage account name.")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{2,62}", table):
        raise ValueError("Invalid Azure table name.")
    client_id = str(UUID(settings.azure_client_id))
    credential = ManagedIdentityCredential(client_id=client_id)
    resources.push_async_callback(credential.close)
    client = TableClient(
        endpoint=f"https://{account}.table.core.windows.net",
        table_name=table, credential=credential, retry_total=0,
        connection_timeout=0.6, read_timeout=0.7,
    )
    resources.push_async_callback(client.close)
    return AzureTableTelemetry(client, credential)
