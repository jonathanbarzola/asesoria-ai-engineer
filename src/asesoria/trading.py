"""Local policy, durable order proposals, and the human-confirmation boundary."""

import asyncio
import re
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from decimal import ROUND_CEILING, ROUND_DOWN, Decimal, InvalidOperation
from enum import StrEnum
from pathlib import Path
from typing import Literal, Protocol
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

UNIVERSE = frozenset({"AAPL", "MSFT", "NVDA", "BND"})
CENT = Decimal("0.01")
MAX_ORDER = Decimal("5000.00")
MAX_QTY = 1000
OPEN_ORDERS_LIMIT = 50
MAX_VALUE = Decimal("1000000000000")
QUOTE_AGE = timedelta(minutes=2)
PROPOSAL_TTL = timedelta(minutes=2)
BROKER_TIMEOUT = 12
PROVIDER_STATUSES = frozenset({
    "accepted", "accepted_for_bidding", "pending_new", "new", "partially_filled", "filled",
    "done_for_day", "canceled", "expired", "replaced", "pending_cancel", "pending_replace",
    "stopped", "rejected", "suspended", "calculated",
})


class TradingError(Exception):
    """A domain error with a safe public message."""


class OrderDenied(TradingError):
    pass


class OrderNotFound(TradingError):
    pass


class BrokerUnavailable(TradingError):
    pass


class Risk(StrEnum):
    CONSERVATIVE = "conservative"
    MODERATE = "moderate"
    AGGRESSIVE = "aggressive"


class Profile(BaseModel):
    model_config = ConfigDict(frozen=True)

    risk: Risk
    budget_usd: Decimal = Field(gt=0, le=MAX_VALUE, allow_inf_nan=False, decimal_places=2)


Status = Literal[
    "pending", "submitting", "submitted", "rejected", "cancelled", "expired", "unknown"
]


class Proposal(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    ticker: str
    qty: int
    limit: Decimal
    max_cost: Decimal
    expires: datetime
    status: Status
    extended_hours: bool = False
    provider_order_id: str | None = None
    provider_status: str | None = None
    filled_qty: str | None = None
    filled_avg_price: str | None = None
    dispatch_method: str | None = None
    dispatch_started_at: datetime | None = None


class PaperBroker(Protocol):
    async def quote(self, symbol: str) -> dict: ...
    async def account(self) -> dict: ...
    async def positions(self) -> list[dict]: ...
    async def open_orders(self) -> list[dict]: ...
    async def submit_buy(
        self, *, symbol: str, qty: int, limit_price: Decimal, client_order_id: str
    ) -> dict: ...
    async def order_status(self, client_order_id: str) -> dict: ...


def normalize_symbol(symbol: str) -> str:
    return symbol.strip().upper() if isinstance(symbol, str) and len(symbol) <= 16 else ""


def suitability(profile: Profile, symbol: str) -> dict:
    """Illustrative policy for this demo, not investment advice or a portfolio recommendation."""
    ticker = normalize_symbol(symbol)
    eligible = ticker in UNIVERSE and (ticker == "BND" or profile.risk != Risk.CONSERVATIVE)
    fraction = Decimal("0")
    if eligible:
        fraction = Decimal("1") if ticker == "BND" else (
            Decimal("0.35") if profile.risk == Risk.MODERATE else Decimal("0.60")
        )
    ceiling = (profile.budget_usd * fraction).quantize(CENT, rounding=ROUND_DOWN)
    return {"ticker": ticker, "eligible": eligible, "max_exposure_usd": str(ceiling)}


def bounded_decimal(value: object) -> Decimal:
    """Accept broker decimal fields without allowing non-finite or pathological numbers."""
    if not isinstance(value, (Decimal, float, int, str)) or isinstance(value, bool):
        raise ValueError
    raw = str(value)
    if len(raw) > 48:
        raise ValueError
    try:
        number = Decimal(raw)
    except InvalidOperation:
        raise ValueError from None
    if not number.is_finite() or number.copy_abs() > MAX_VALUE or number.as_tuple().exponent < -12:
        raise ValueError
    return number


def aware_timestamp(value: object) -> datetime:
    if isinstance(value, str) and len(value) <= 40:
        value = datetime.fromisoformat(value)
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError
    return value.astimezone(UTC)


def broker_reference(response: dict) -> tuple[str, str]:
    order_id, status = response["id"], response["status"]
    if not isinstance(order_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", order_id):
        raise ValueError
    if not isinstance(status, str) or status not in PROVIDER_STATUSES:
        raise ValueError
    return order_id, status


def verified_fill(
    data: dict, *, client_order_id: str, ticker: str, qty: int, limit: Decimal, extended_hours: bool,
) -> tuple[str, str | None]:
    """Require the broker's full order to match the approved DAY limit buy."""
    _, status = broker_reference(data)
    if (
        data["client_order_id"] != client_order_id or data["symbol"] != ticker
        or data["side"] != "buy" or data["type"] != "limit" or data["time_in_force"] != "day"
        or data["extended_hours"] is not extended_hours
        or bounded_decimal(data["qty"]) != qty or bounded_decimal(data["limit_price"]) != limit
    ):
        raise ValueError
    filled = bounded_decimal(data["filled_qty"])
    price = data["filled_avg_price"]
    if not 0 <= filled <= qty or (status == "filled") != (filled == qty):
        raise ValueError
    if status == "partially_filled" and not 0 < filled < qty:
        raise ValueError
    if filled == 0:
        if price is not None:
            raise ValueError
        return "0", None
    if status in {"rejected", "accepted", "pending_new", "new"}:
        raise ValueError
    price = bounded_decimal(price)
    if not 0 < price <= limit:
        raise ValueError
    return str(filled), str(price)


def _now() -> datetime:
    return datetime.now(UTC)


class TradingService:
    """Use one persistent database per dedicated paper account, shared by all app workers."""

    def __init__(self, path: Path, broker: PaperBroker, *, clock: Callable[[], datetime] = _now):
        self._path, self._broker, self._clock = path, broker, clock
        with self._transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS paper_proposals (
                id TEXT PRIMARY KEY, session_id TEXT NOT NULL, ticker TEXT NOT NULL,
                qty INTEGER NOT NULL, limit_price TEXT NOT NULL, max_cost TEXT NOT NULL,
                expires TEXT NOT NULL, status TEXT NOT NULL,
                provider_order_id TEXT, provider_status TEXT
            )""")
            columns = {row[1] for row in db.execute("PRAGMA table_info(paper_proposals)")}
            for column, kind in (
                ("filled_qty", "TEXT"), ("filled_avg_price", "TEXT"),
                ("extended_hours", "INTEGER NOT NULL DEFAULT 0"),
                ("risk", "TEXT"), ("budget_usd", "TEXT"),
                ("dispatch_method", "TEXT"), ("dispatch_started_at", "TEXT"),
            ):
                if column not in columns:  # additive migration for databases from earlier versions
                    db.execute(f"ALTER TABLE paper_proposals ADD COLUMN {column} {kind}")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_unresolved_paper_submit
                ON paper_proposals ((1)) WHERE status IN ('submitting', 'unknown')""")

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        try:
            with closing(sqlite3.connect(self._path, timeout=1)) as db, db:
                db.row_factory = sqlite3.Row
                db.execute("BEGIN IMMEDIATE")
                yield db
        except sqlite3.Error:
            raise TradingError("Paper order storage is unavailable.") from None

    @staticmethod
    def _session(session_id: str) -> None:
        if not isinstance(session_id, str) or not 1 <= len(session_id) <= 128 or not all(
            c.isascii() and c.isprintable() and not c.isspace() for c in session_id
        ):
            raise OrderDenied("Session identifier is invalid.")

    @staticmethod
    def _cap(profile: Profile, ticker: str) -> Decimal:
        if ticker not in UNIVERSE:
            raise OrderDenied("Ticker is outside the demo universe.")
        assessment = suitability(profile, ticker)
        if not assessment["eligible"]:
            raise OrderDenied("Ticker is not eligible for this profile.")
        return Decimal(assessment["max_exposure_usd"])

    async def _verify(
        self, profile: Profile, ticker: str, qty: int, *, approved_limit: Decimal | None = None
    ) -> Decimal:
        cap = self._cap(profile, ticker)
        try:
            async with asyncio.timeout(BROKER_TIMEOUT):
                account = await self._broker.account()
                positions = await self._broker.positions()
                orders = await self._broker.open_orders()
                quote = await self._broker.quote(ticker)
        except Exception:
            raise BrokerUnavailable("Paper broker evidence is unavailable.") from None

        try:
            ask = bounded_decimal(quote["ask"])
            age = self._clock() - aware_timestamp(quote["timestamp"])
            if ask <= 0 or not -timedelta(seconds=5) <= age <= QUOTE_AGE:
                raise ValueError
        except (KeyError, ValueError, TypeError, OverflowError):
            raise OrderDenied("A fresh ask is unavailable.") from None
        if approved_limit is not None and ask > approved_limit:
            raise OrderDenied("Current ask exceeds the approved limit.")
        limit = approved_limit if approved_limit is not None else ask.quantize(CENT, ROUND_CEILING)
        cost = limit * qty
        if cost > MAX_ORDER:
            raise OrderDenied("This purchase exceeds the USD 5,000 order limit.")

        try:
            if account["trading_blocked"] is not False:
                raise OrderDenied("Paper account is not available for trading.")
            cash = bounded_decimal(account["cash"])
            buying_power = bounded_decimal(account["buying_power"])
        except (KeyError, ValueError, TypeError):
            raise OrderDenied("Paper account balances could not be verified.") from None

        try:
            if not isinstance(positions, list) or len(positions) > 500:
                raise ValueError
            exposure = Decimal(0)
            for position in positions:
                if not isinstance(position["symbol"], str) or not position["symbol"]:
                    raise ValueError
                if position["symbol"] == ticker:
                    exposure += abs(bounded_decimal(position["market_value"]))
        except (KeyError, ValueError, TypeError):
            raise OrderDenied("Position exposure could not be verified.") from None

        try:
            if not isinstance(orders, list) or len(orders) >= OPEN_ORDERS_LIMIT:
                raise ValueError
            reserved = Decimal(0)
            for order in orders:
                if order["side"] == "sell":
                    continue
                if order["side"] != "buy" or not isinstance(order["symbol"], str) or not order["symbol"]:
                    raise ValueError
                price = bounded_decimal(order["limit_price"])
                quantity = bounded_decimal(order["qty"])
                if price <= 0 or quantity <= 0:
                    raise ValueError
                value = price * quantity
                reserved += value
                if order["symbol"] == ticker:
                    exposure += value
        except (KeyError, ValueError, TypeError):
            raise OrderDenied("Open buy exposure could not be verified.") from None

        if cost + exposure > cap:
            raise OrderDenied("This purchase exceeds the profile's symbol exposure limit.")
        if cost > min(cash - reserved, buying_power):
            raise OrderDenied("Insufficient unreserved cash or buying power.")
        return limit

    async def propose(self, session_id: str, profile: Profile, symbol: str, qty: int) -> Proposal:
        self._session(session_id)
        if type(qty) is not int or not 1 <= qty <= MAX_QTY:
            raise OrderDenied("Quantity must be a whole number from 1 to 1000.")
        ticker = normalize_symbol(symbol)
        limit = await self._verify(profile, ticker, qty)
        proposal = Proposal(
            id=uuid4().hex, ticker=ticker, qty=qty, limit=limit, max_cost=limit * qty,
            expires=self._clock() + PROPOSAL_TTL, status="pending",
            extended_hours=getattr(self._broker, "extended_hours", False) is True,
        )
        with self._transaction() as db:
            db.execute(
                """INSERT INTO paper_proposals
                    (id, session_id, ticker, qty, limit_price, max_cost, expires, status,
                     extended_hours, risk, budget_usd)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (proposal.id, session_id, ticker, qty, str(limit), str(proposal.max_cost),
                 proposal.expires.isoformat(), proposal.status, proposal.extended_hours,
                 profile.risk.value, str(profile.budget_usd)),
            )
        return proposal

    @staticmethod
    def _load(db: sqlite3.Connection, session_id: str, order_id: str) -> Proposal:
        row = db.execute(
            "SELECT * FROM paper_proposals WHERE id = ? AND session_id = ?", (order_id, session_id)
        ).fetchone()
        if row is None:
            raise OrderNotFound("Paper order not found.")
        values = dict(row)
        values["limit"] = values.pop("limit_price")
        return Proposal.model_validate(values)

    @staticmethod
    def _transition(
        db: sqlite3.Connection, proposal: Proposal, status: Status,
        provider_order_id: str | None = None, provider_status: str | None = None,
        filled_qty: str | None = None, filled_avg_price: str | None = None,
    ) -> Proposal:
        fields = {"status": status, "provider_order_id": provider_order_id,
                  "provider_status": provider_status, "filled_qty": filled_qty,
                  "filled_avg_price": filled_avg_price}
        cursor = db.execute(
            """UPDATE paper_proposals SET status = ?, provider_order_id = ?, provider_status = ?,
                      filled_qty = ?, filled_avg_price = ?
               WHERE id = ? AND status = ?""",
            (status, provider_order_id, provider_status, filled_qty, filled_avg_price,
             proposal.id, proposal.status),
        )
        if cursor.rowcount != 1:
            raise TradingError("Paper order state changed unexpectedly.")
        return proposal.model_copy(update=fields)

    def _finish(
        self, proposal: Proposal, status: Status, reference: tuple[str, str] | None = None,
        fill: tuple[str | None, str | None] = (None, None),
    ) -> Proposal:
        with self._transaction() as db:
            return self._transition(db, proposal, status, *(reference or (None, None)), *fill)

    async def decide(
        self, session_id: str, order_id: str, *, confirm: bool, profile: Profile,
        extended_hours: bool = False,
    ) -> Proposal:
        self._session(session_id)
        if type(confirm) is not bool:
            raise OrderDenied("Confirmation must be a boolean.")
        if not isinstance(order_id, str) or not re.fullmatch(r"[a-f0-9]{32}", order_id):
            raise OrderNotFound("Paper order not found.")
        with self._transaction() as db:
            proposal = self._load(db, session_id, order_id)
            if proposal.status != "pending":
                return proposal
            if self._clock() >= proposal.expires:
                return self._transition(db, proposal, "expired")
            if not confirm:
                return self._transition(db, proposal, "cancelled")
            if extended_hours is not proposal.extended_hours:
                raise OrderDenied("Confirmation must match the approved trading hours.")
            if db.execute(
                "SELECT 1 FROM paper_proposals WHERE status IN ('submitting', 'unknown') LIMIT 1"
            ).fetchone():
                raise OrderDenied("Another paper order requires resolution.")
            terms = db.execute(
                "SELECT risk, budget_usd FROM paper_proposals WHERE id = ?", (proposal.id,)
            ).fetchone()
            proposal = self._transition(db, proposal, "submitting")

        try:
            if (
                terms["risk"] != profile.risk.value
                or bounded_decimal(terms["budget_usd"]) != profile.budget_usd
                or getattr(self._broker, "extended_hours", False) is not proposal.extended_hours
                or not 1 <= proposal.qty <= MAX_QTY
                or proposal.limit < CENT or proposal.limit != proposal.limit.quantize(CENT)
                or proposal.max_cost != proposal.limit * proposal.qty
            ):
                raise OrderDenied("Proposal terms must be reviewed again.")
            await self._verify(profile, proposal.ticker, proposal.qty, approved_limit=proposal.limit)
        except (Exception, asyncio.CancelledError):
            self._finish(proposal, "rejected")  # Submission has not begun.
            raise
        # Record the start of dispatch before crossing the process boundary. It is
        # evidence of a local attempt even if the provider never acknowledges it.
        with self._transaction() as db:
            started = self._clock()
            if started >= proposal.expires:
                return self._transition(db, proposal, "expired")
            method = getattr(self._broker, "submission_method", None)
            cursor = db.execute(
                """UPDATE paper_proposals SET dispatch_method = ?, dispatch_started_at = ?
                   WHERE id = ? AND status = 'submitting' AND dispatch_started_at IS NULL""",
                (method, started.isoformat(), proposal.id),
            )
            if cursor.rowcount != 1:
                raise TradingError("Paper order state changed unexpectedly.")
            proposal = proposal.model_copy(update={
                "dispatch_method": method, "dispatch_started_at": started,
            })

        try:
            async with asyncio.timeout(BROKER_TIMEOUT):
                response = await self._broker.submit_buy(
                    symbol=proposal.ticker, qty=proposal.qty, limit_price=proposal.limit,
                    client_order_id=f"asesoria-{proposal.id}",
                )
                reference = broker_reference(response)
                fill = (response.get("filled_qty"), response.get("filled_avg_price"))
                if reference[1] in {"filled", "partially_filled"} and None in fill:
                    raise ValueError
        except asyncio.CancelledError:
            self._finish(proposal, "unknown")
            raise
        except Exception:
            return self._finish(proposal, "unknown")
        status = "rejected" if reference[1] == "rejected" else "submitted"
        return self._finish(proposal, status, reference, fill)

    async def reconcile(self, session_id: str, order_id: str) -> Proposal:
        """Read the broker's view by client order ID; never submits or retries an order.

        Resolves ``unknown``/``submitting`` after a lost reply and refreshes ``submitted`` orders
        until the provider reports a fill or another terminal status.
        """
        self._session(session_id)
        if not isinstance(order_id, str) or not re.fullmatch(r"[a-f0-9]{32}", order_id):
            raise OrderNotFound("Paper order not found.")
        with self._transaction() as db:
            proposal = self._load(db, session_id, order_id)
            if proposal.status == "pending" and self._clock() >= proposal.expires:
                return self._transition(db, proposal, "expired")
        if proposal.status not in {"submitting", "submitted", "unknown"}:
            return proposal
        if proposal.provider_status in {"filled", "expired", "canceled", "replaced"} and (
            proposal.filled_qty is not None
        ):
            return proposal
        try:
            client_id = f"asesoria-{proposal.id}"
            async with asyncio.timeout(BROKER_TIMEOUT):
                response = await self._broker.order_status(client_id)
            reference = broker_reference(response)
            if proposal.provider_order_id and proposal.provider_order_id != reference[0]:
                raise ValueError
            fill = verified_fill(
                response, client_order_id=client_id, ticker=proposal.ticker, qty=proposal.qty,
                limit=proposal.limit, extended_hours=proposal.extended_hours,
            )
            if Decimal(fill[0]) < Decimal(proposal.filled_qty or "0"):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise BrokerUnavailable("Paper order status could not be verified.") from None
        except Exception:
            raise BrokerUnavailable("Paper order status is unavailable.") from None
        status: Status = "rejected" if reference[1] == "rejected" else "submitted"
        with self._transaction() as db:
            current = self._load(db, session_id, order_id)
            if current != proposal:  # A concurrent read or submission won the race.
                return current
            return self._transition(db, proposal, status, *reference, *fill)
