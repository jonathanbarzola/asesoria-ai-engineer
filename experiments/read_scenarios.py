"""Evaluate document and comparison turns through ASGI with real dependencies. Billable."""

import json
import os
import secrets
import time
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from asesoria.api import create_app
from asesoria.evaluation import load_cases


def main():
    token = secrets.token_urlsafe(32)
    os.environ.update(
        ASESORIA_API_TOKEN=token,
        ASESORIA_TRADE_ENABLED="false",
        ASESORIA_TELEMETRY_BACKEND="off",
    )
    if not all(os.environ.get(key) for key in ("ALPACA_API_KEY", "ALPACA_SECRET_KEY")):
        raise SystemExit("Read-only market credentials required.")
    headers = {"Authorization": f"Bearer {token}"}
    samples = []
    with TestClient(create_app()) as api:
        assert api.app.state.trading is None
        for case in load_cases(Path("data/evaluation.json")):
            if case.id not in {"apple-annual-risks", "moderate-opportunities"}:
                continue
            if samples:
                time.sleep(62)
            start = api.post(
                "/sessions",
                headers=headers,
                json={
                    "risk": case.risk,
                    "budget_usd": case.budget_usd,
                },
            )
            start.raise_for_status()
            t0 = time.perf_counter()
            response = api.post(
                f"/sessions/{start.json()['session_id']}/chat",
                headers=headers,
                json={"message": case.message},
            )
            elapsed = round(1000 * (time.perf_counter() - t0), 2)
            response.raise_for_status()
            turn = response.json()
            assert turn["proposal"] is None and token not in response.text
            events = []
            for event in turn["trace"]:
                item = {k: event[k] for k in ("tool", "duration_ms", "status")}
                item["symbol"] = event["arguments"].get("symbol", event["arguments"].get("ticker"))
                if item["tool"] == "market_data":
                    output = event["output"]
                    item.update(
                        as_of=output.get("quote", {}).get("timestamp"),
                        bars=output.get("daily", {}).get("bars"),
                        headlines_available=isinstance(output.get("headlines"), list),
                    )
                events.append(item)
            samples.append(
                {
                    "case": case.id,
                    "utc": datetime.now(UTC).isoformat(),
                    "asgi_ms": elapsed,
                    "http": response.status_code,
                    "tools": events,
                    "sources": [c["chunk_id"] for c in turn["citations"]],
                    "result": {k: v for k, v in turn["interaction"].items() if k != "id"},
                    "answer": turn["answer"],
                }
            )
    print(
        json.dumps(
            {"transport": "in-process ASGI", "trading": False, "samples": samples},
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
