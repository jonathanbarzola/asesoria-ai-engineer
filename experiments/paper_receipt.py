"""Resume una copia SQLite privada, consistente y sin actividad. No consulta Alpaca."""

import argparse
import getpass
import hashlib
import json
import re
import sqlite3
import sys
import warnings
from contextlib import closing
from pathlib import Path
from typing import get_args

from asesoria.trading import (
    CENT,
    MAX_ORDER,
    MAX_QTY,
    PROPOSAL_TTL,
    UNIVERSE,
    Status,
    aware_timestamp,
    bounded_decimal,
    broker_reference,
)

METHOD = "alpaca-mcp-server==2.4.1/place_stock_order"
NOTICE = "Registro local. Por sí solo no acredita origen, envío ni ejecución. Contrastar con Alpaca Paper."


def _reference(kind: str, identifier: str) -> str:
    return hashlib.sha256(f"{kind}:{identifier}".encode()).hexdigest()[:16]


def _decimal(raw):
    if not isinstance(raw, str) or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,12})?", raw):
        raise ValueError
    return bounded_decimal(raw)


def _provider(row, qty, limit):
    identifier, status = broker_reference({
        "id": row["provider_order_id"], "status": row["provider_status"],
    })
    if row["status"] != ("rejected" if status == "rejected" else "submitted"):
        raise ValueError
    filled = _decimal(row["filled_qty"])
    if filled > qty or (status == "filled") != (filled == qty):
        raise ValueError
    if status == "partially_filled" and not 0 < filled < qty:
        raise ValueError
    result = {
        "provider_ref": _reference("provider", identifier), "provider_status": status,
        "filled_qty": format(filled, "f"),
    }
    if filled:
        price = _decimal(row["filled_avg_price"])
        if status in {"accepted", "pending_new", "new", "rejected"} or not 0 < price <= limit:
            raise ValueError
        result["filled_avg_price_usd"] = format(price, "f")
    elif row["filled_avg_price"] is not None:
        raise ValueError
    return result


def receipt(snapshot: Path, proposal_id: str | None = None) -> dict:
    """Read only a standalone offline copy. Do not pass an active database."""
    if snapshot.drive.startswith("\\\\") or not snapshot.is_file() or snapshot.is_symlink():
        raise ValueError
    if any(Path(str(snapshot) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError
    uri = snapshot.resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("""
            SELECT id, ticker, qty, limit_price, max_cost, expires, status, extended_hours,
                   dispatch_method, dispatch_started_at, provider_order_id, provider_status,
                   filled_qty, filled_avg_price
            FROM paper_proposals WHERE ? IS NULL OR id = ? LIMIT 2
        """, (proposal_id, proposal_id)).fetchall()
    if len(rows) != 1 or not re.fullmatch("[0-9a-f]{32}", rows[0]["id"]):
        raise ValueError
    row = rows[0]
    qty, status, hours = row["qty"], row["status"], row["extended_hours"]
    limit, cost = _decimal(row["limit_price"]), _decimal(row["max_cost"])
    expires = aware_timestamp(row["expires"])
    if (
        status not in get_args(Status) or row["ticker"] not in UNIVERSE
        or type(qty) is not int or not 1 <= qty <= MAX_QTY
        or type(hours) is not int or hours not in (0, 1)
        or limit < CENT or limit != limit.quantize(CENT) or cost != limit * qty or cost > MAX_ORDER
    ):
        raise ValueError
    result = {
        "notice": NOTICE, "proposal_ref": _reference("proposal", row["id"]),
        "ticker": row["ticker"], "qty": qty, "limit_usd": f"{limit:.2f}",
        "max_cost_usd": f"{cost:.2f}", "extended_hours": bool(hours),
        "proposal_expires_utc": expires.isoformat(), "status": status,
    }
    if row["dispatch_started_at"] is not None:
        started = aware_timestamp(row["dispatch_started_at"])
        if (
            row["dispatch_method"] != METHOD or not expires - PROPOSAL_TTL <= started < expires
            or status not in {"submitting", "unknown", "submitted", "rejected"}
        ):
            raise ValueError
        result.update(dispatch_method=METHOD, dispatch_started_utc=started.isoformat())
    elif row["dispatch_method"] is not None or status in {"unknown", "submitted"}:
        raise ValueError
    if any(row[key] is not None for key in (
        "provider_order_id", "provider_status", "filled_qty", "filled_avg_price",
    )):
        if "dispatch_method" not in result:
            raise ValueError
        result.update(_provider(row, qty, limit))
    elif status == "submitted" or status == "rejected" and "dispatch_method" in result:
        raise ValueError
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--snapshot", type=Path, required=True, help="Copia SQLite fuera de uso")
    parser.add_argument("--select", action="store_true", help="Leer ID de propuesta en privado")
    args, extra = parser.parse_known_args(argv)
    try:
        if extra:
            raise ValueError
        proposal_id = None
        if args.select:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                proposal_id = (getpass.getpass("ID de propuesta: ") if sys.stdin.isatty()
                               else sys.stdin.readline(34).rstrip("\r\n"))
            if not re.fullmatch("[0-9a-f]{32}", proposal_id):
                raise ValueError
        data = receipt(args.snapshot, proposal_id)
    except (ValueError, TypeError, OSError, sqlite3.Error, EOFError, ArithmeticError,
            getpass.GetPassWarning):
        print("Copia o propuesta no verificable. Si hay varias propuestas, use --select.",
              file=sys.stderr)
        return 1
    print(json.dumps(data, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
