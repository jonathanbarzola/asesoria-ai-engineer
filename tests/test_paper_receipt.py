import io
import json
import runpy
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

main = runpy.run_path(str(Path(__file__).parents[1] / "experiments/paper_receipt.py"))["main"]
PROPOSAL = "b" * 32
PROVIDER = "synthetic-private-reference"
METHOD = "alpaca-mcp-server==2.4.1/place_stock_order"
BASE = {
    "id": PROPOSAL, "session_id": "anonymous-private-session", "risk": "moderate",
    "budget_usd": "12345.67", "ticker": "MSFT", "qty": 5, "limit_price": "120.05",
    "max_cost": "600.25", "expires": "2026-12-18T15:02:00+00:00", "status": "pending",
    "extended_hours": 0, "provider_order_id": None, "provider_status": None,
    "dispatch_method": None, "dispatch_started_at": None, "filled_qty": None,
    "filled_avg_price": None,
}
ATTEMPT = {"dispatch_method": METHOD, "dispatch_started_at": "2026-12-18T15:01:00+00:00"}
FILLED = {
    **ATTEMPT, "status": "submitted", "provider_order_id": PROVIDER,
    "provider_status": "filled", "filled_qty": "5", "filled_avg_price": "119.895",
}


def snapshot(tmp_path, *rows):
    path = tmp_path / "private-test.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(f"CREATE TABLE paper_proposals ({','.join(BASE)})")
        columns = ",".join(":" + key for key in BASE)
        db.executemany(f"INSERT INTO paper_proposals VALUES ({columns})",
                       [BASE | row for row in rows])
    return path


def test_private_selection_and_redaction(tmp_path, monkeypatch, capsys):
    path = snapshot(tmp_path, {"id": "a" * 32}, FILLED)
    before = path.read_bytes()
    args = ["--snapshot", str(path)]
    assert main(args) == 1
    assert not capsys.readouterr().out
    monkeypatch.setattr(sys, "stdin", io.StringIO(PROPOSAL + "\n"))
    assert main([*args, "--select"]) == 0
    captured = capsys.readouterr()
    output = json.loads(captured.out)
    assert not captured.err
    assert not any(secret in captured.out for secret in (
        PROPOSAL, PROVIDER, BASE["session_id"], BASE["risk"], BASE["budget_usd"], str(path),
    ))
    assert output["provider_status"] == "filled"
    assert output["filled_qty"] == "5" and output["filled_avg_price_usd"] == "119.895"
    assert output["dispatch_method"] == METHOD and "Contrastar con Alpaca" in output["notice"]
    assert len(output["proposal_ref"]) == len(output["provider_ref"]) == 16
    assert output["proposal_ref"] != output["provider_ref"]
    assert path.read_bytes() == before and list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("row", [
    {}, {"status": "cancelled"}, {"status": "rejected"}, {**ATTEMPT, "status": "unknown"},
    {**FILLED, "provider_status": "accepted", "filled_qty": "0", "filled_avg_price": None},
    {**FILLED, "provider_status": "partially_filled", "filled_qty": "2"},
])
def test_observed_state_is_not_upgraded(tmp_path, capsys, row):
    path = snapshot(tmp_path, row)
    assert main(["--snapshot", str(path)]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == row.get("status", "pending")
    assert output.get("provider_status") == row.get("provider_status")
    assert ("filled_avg_price_usd" in output) == bool(row.get("filled_avg_price"))


@pytest.mark.parametrize("change", [
    {"id": "bad"}, {"status": "pending"}, {"ticker": "private-text"}, {"qty": 0},
    {"provider_order_id": None}, {"provider_status": "partially_filled"},
    {"provider_status": "accepted"}, {"provider_status": "secret"},
    {"limit_price": "120.051"}, {"max_cost": "602.00"}, {"extended_hours": 2},
    {"dispatch_started_at": BASE["expires"]}, {"dispatch_method": "private-method"},
    {"filled_qty": "2"}, {"filled_qty": "6"}, {"filled_qty": None},
    {"filled_avg_price": "NaN"}, {"filled_avg_price": "120.06"}, {"filled_avg_price": None},
])
def test_invalid_snapshot_emits_no_terms(tmp_path, capsys, change):
    path = snapshot(tmp_path, FILLED | change)
    assert main(["--snapshot", str(path)]) == 1
    out, err = capsys.readouterr()
    assert not out and "no verificable" in err
    assert not any(raw in err for raw in (PROPOSAL, PROVIDER, str(path), "private", "secret"))


def test_missing_or_active_database_is_not_used(tmp_path, capsys):
    path = tmp_path / "missing.sqlite3"
    assert main(["--snapshot", str(path)]) == 1
    assert not path.exists()
    path = snapshot(tmp_path, FILLED)
    Path(str(path) + "-wal").touch()
    assert main(["--snapshot", str(path)]) == 1
    assert not capsys.readouterr().out
