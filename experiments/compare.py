"""Compare reports on identical case IDs and LF-normalized input, preserving original scores."""

import argparse
import csv
import json
from pathlib import Path

from asesoria.evaluation import METRICS


def compare(paths, out):
    rows = []
    statuses = {}
    sources = {}
    fingerprint = ids = None
    for path in paths:
        report = json.loads(path.read_bytes())
        provenance = report["provenance"]
        label = path.parent.relative_to(out).as_posix()
        digest = provenance.get("cases_lf_sha256", provenance["cases_sha256"])
        case_ids = [case["case_id"] for case in report["cases"]]
        if not case_ids or len(set(case_ids)) != len(case_ids) or label in sources:
            raise ValueError("Missing or duplicate cases or report")
        if fingerprint and (fingerprint != digest or ids != case_ids):
            raise ValueError("Different evaluation sets. Do not combine.")
        fingerprint, ids = digest, case_ids
        sources[label] = provenance
        for result in report["cases"]:
            statuses.setdefault(result["case_id"], {})[label] = result["status"]
        rows.append(
            {
                "report": label,
                **report["counts"],
                **{
                    f"{name}_{field}": report["metrics"][name][field]
                    for name in METRICS
                    for field in ["value", "n"]
                },
            }
        )
    (out / "comparison.json").write_text(
        json.dumps({"runs": rows, "cases": statuses, "sources": sources}, indent=2) + "\n",
        encoding="utf-8",
    )
    for file, records in [
        ("comparison.csv", rows),
        ("case_status.csv", [{"case_id": key, **value} for key, value in statuses.items()]),
    ]:
        with (out / file).open("w", encoding="utf-8", newline="") as target:
            writer = csv.DictWriter(target, fieldnames=list(records[0]))
            writer.writeheader()
            for record in records:
                writer.writerow({k: safe(v) for k, v in record.items()})


def safe(value):
    return (
        "'" + value
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@"))
        else value
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    root = args.directory
    inputs = [root / "historical/evaluation.json"]
    for folder in ("before", "after", "optimized", "final", "financial"):
        reports = sorted((root / folder).glob("run-*/evaluation.json"))
        if not reports:
            parser.error(f"Missing reports in {folder}")
        inputs.extend(reports)
    compare(inputs, root)
