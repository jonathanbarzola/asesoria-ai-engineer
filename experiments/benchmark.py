"""Time the existing CLI runner. Only --mode llm invokes a provider (and may incur cost)."""

import argparse
import asyncio
import hashlib
import json
import statistics
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from asesoria import evaluation as ev
from asesoria.advisor import Advisor, build_chat_client
from asesoria.rag import RagIndex


def summary(rows):
    by_case = {}
    for case_id in dict.fromkeys(row["case_id"] for row in rows):
        group = [row for row in rows if row["case_id"] == case_id]
        times = [r["elapsed_ms"] for r in group]
        by_case[case_id] = {
            "n": len(group),
            "mean_ms": round(statistics.mean(times), 2),
            "p50_ms": round(statistics.median(times), 2),
            "p95_ms": round(statistics.quantiles(times, n=100, method="inclusive")[94], 2)
            if len(times) >= 20
            else None,
            "errors": sum(row["status"] == "error" for row in group),
            "passes": sum(row["status"] == "pass" for row in group),
        }
    return by_case


async def benchmark(args):
    cases = ev.load_cases(args.cases)
    provider = args.mode == "llm"
    if provider:
        ev._require_index(args.index)
    args.out.mkdir(parents=True, exist_ok=False)
    index = RagIndex(args.index) if provider else None
    client = build_chat_client() if provider else None
    rows = []
    provenance = {
        "mode": args.mode,
        "market": "controlled fixture",
        "broker": "non-submitting",
        "cases_sha256": hashlib.sha256(args.cases.read_bytes()).hexdigest(),
        "cases_lf_sha256": hashlib.sha256(
            args.cases.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest(),
        "retrieval": hashlib.sha256(args.index.read_bytes()).hexdigest() if provider else "fixture",
        "model": client.model if provider else "scripted",
        "gap_seconds": args.gap,
    }

    class ObservedAdvisor(Advisor):
        async def chat(self, *params, **kwargs):
            reply = await super().chat(*params, **kwargs)
            diag = reply.diagnostics
            rows[-1].update(
                outcome=diag.outcome,
                input_tokens=diag.input_tokens,
                output_tokens=diag.output_tokens,
                llm_calls=getattr(diag, "llm_calls", None) if provider else 0,
                tools=[
                    dict(name=t.tool, status=t.status, ms=getattr(t, "duration_ms", None))
                    for t in reply.trace
                ],
            )
            return reply

    try:
        with TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            fixture = (
                None
                if provider
                else ev._fixture_runner(
                    ObservedAdvisor,
                    Path("data/sources.json"),
                    scratch,
                    cases,
                )
            )

            async def timed(case):
                if rows and args.gap:
                    await asyncio.sleep(args.gap)
                row = {"case_id": case.id, "run": len(rows) // len(cases) + 1}
                rows.append(row)
                session = uuid4().hex
                profile = ev.Profile(risk=case.risk, budget_usd=case.budget_usd)
                start = perf_counter()
                try:
                    if fixture:
                        return await fixture(case, session, profile)
                    return await ev._observe_advisor(
                        ObservedAdvisor,
                        client,
                        index,
                        scratch,
                        session,
                        profile,
                        case.message,
                    )
                finally:
                    row["elapsed_ms"] = round((perf_counter() - start) * 1000, 2)
                    print(case.id, row["elapsed_ms"], row.get("outcome"), flush=True)

            for number in range(1, args.runs + 1):
                observations = {}
                for case in cases:
                    try:
                        observations[case.id] = await timed(case)
                    except Exception as exc:
                        observations[case.id] = exc

                async def replay(case, session, profile, results=observations):
                    observed = results[case.id]
                    if isinstance(observed, Exception):
                        raise observed
                    return observed

                report = await ev.evaluate(
                    cases,
                    replay,
                    output_dir=args.out / f"run-{number}",
                    provenance=provenance,
                )
                for row, case in zip(rows[-len(cases) :], report["cases"], strict=True):
                    row["status"] = case["status"]
                output = {"provenance": provenance, "summary": summary(rows), "samples": rows}
                (args.out / "timings.json").write_text(
                    json.dumps(output, indent=2) + "\n",
                    encoding="utf-8",
                )
                print(report["counts"], flush=True)
                if report["counts"]["error"]:
                    return 1
    finally:
        if client:
            await client.client.close()
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--mode", choices=["fixture", "llm"], default="fixture")
    parser.add_argument("--index", type=Path, default=Path("var/rag.sqlite3"))
    parser.add_argument("--cases", type=Path, default=Path("data/evaluation.json"))
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--gap", type=int, default=0)
    args = parser.parse_args()
    if not 0 <= args.gap <= 65 or args.runs < 1:
        parser.error("Use a gap of 0–65 seconds and at least one run.")
    raise SystemExit(asyncio.run(benchmark(args)))
