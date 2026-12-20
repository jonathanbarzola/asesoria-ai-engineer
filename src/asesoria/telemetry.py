"""Persist allowlisted turn metrics, never chat messages, citations or broker payloads."""

import asyncio
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal, Protocol

Vote = Literal["up", "down"]


@dataclass(frozen=True, slots=True)
class TurnMetrics:
    id: str
    timestamp_utc: str
    intent: str
    outcome: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int
    tool_calls: int
    tool_errors: int
    citation_count: int


class MetricsStore(Protocol):
    async def record(self, partition: str, turn: TurnMetrics) -> None: ...

    async def vote(self, partition: str, turn_id: str, vote: Vote) -> bool: ...


class SQLiteTelemetry:
    def __init__(self, path: Path):
        self.path = path

    def _record(self, partition: str, turn: TurnMetrics) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=0.25)) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS interactions (
                    partition_key TEXT NOT NULL,
                    turn_id TEXT NOT NULL,
                    metrics TEXT NOT NULL,
                    vote TEXT CHECK (vote IN ('up', 'down')),
                    PRIMARY KEY (partition_key, turn_id)
                )
                """)
            connection.execute(
                "INSERT INTO interactions(partition_key, turn_id, metrics) VALUES (?, ?, ?)",
                (partition, turn.id, json.dumps(asdict(turn), allow_nan=False)),
            )

    def _vote(self, partition: str, turn_id: str, vote: Vote) -> bool:
        # Feedback never initializes the store, even if the file disappears before opening it.
        try:
            connection = sqlite3.connect(self.path.absolute().as_uri() + "?mode=rw", uri=True, timeout=0.25)
        except sqlite3.OperationalError:
            try:
                self.path.stat()
            except FileNotFoundError:
                return False
            raise
        with closing(connection), connection:
            # Resolve the table as the UPDATE does: tables and views, ASCII case-insensitive.
            if connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view')"
                " AND name = 'interactions' COLLATE NOCASE"
            ).fetchone() is None:
                return False
            return connection.execute(
                "UPDATE interactions SET vote = ? WHERE partition_key = ? AND turn_id = ?",
                (vote, partition, turn_id),
            ).rowcount == 1

    async def record(self, partition: str, turn: TurnMetrics) -> None:
        await asyncio.to_thread(self._record, partition, turn)

    async def vote(self, partition: str, turn_id: str, vote: Vote) -> bool:
        return await asyncio.to_thread(self._vote, partition, turn_id, vote)
