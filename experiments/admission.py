"""Measure local admission boundaries with an intentionally stalled ASGI test double."""

import asyncio
import json
from collections import Counter

import httpx

from asesoria.advisor import ChatResult
from asesoria.api import MAX_IN_FLIGHT, MAX_SESSIONS, create_app


class WaitingAdvisor:
    def __init__(self):
        self.release = asyncio.Event()
        self.started = 0

    @staticmethod
    def redact(text):
        return text

    async def chat(self, *args, **kwargs):
        self.started += 1
        await self.release.wait()
        return ChatResult(
            answer="Prueba de admisión.",
            insufficient=False,
            citations=[],
            proposal=None,
            trace=[],
        )


async def probe(attempted):
    backend = WaitingAdvisor()
    app = create_app(api_token="local-only", advisor=backend)
    opened, chats = Counter(), Counter()
    # Each attempted user opens a distinct session. Hold admitted chats until the
    # entire burst is accounted for so the result does not depend on a sleep duration.
    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="https://fixture.invalid",
        headers={"Authorization": "Bearer local-only"},
    ) as client:
        ids = []
        for _ in range(attempted):
            reply = await client.post("/sessions", json={"risk": "moderate", "budget_usd": "10000"})
            opened[reply.status_code] += 1
            if reply.status_code == 201:
                ids.append(reply.json()["session_id"])

        async def request(session_id):
            result = await client.post(f"/sessions/{session_id}/chat", json={"message": "Hola"})
            chats[result.status_code] += 1

        async with asyncio.timeout(20), asyncio.TaskGroup() as group:
            for session_id in ids:
                group.create_task(request(session_id))
            while backend.started + chats.total() < len(ids):
                await asyncio.sleep(0)
            backend.release.set()
    assert opened[201] == min(attempted, MAX_SESSIONS)
    assert chats[200] == min(len(ids), MAX_IN_FLIGHT)
    assert opened[503] + chats[503] + chats[200] == attempted
    return {"users_attempted": attempted, "session_http": dict(opened), "chat_http": dict(chats)}


async def main():
    print(json.dumps({
        "method": "single-process ASGI, sequential sessions, one blocked chat burst, synthetic advisor",
        "provider_calls": 0,
        "samples": [await probe(n) for n in (10, 100, 1000)],
    }, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
