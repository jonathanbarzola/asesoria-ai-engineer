import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from pydantic import ValidationError

from asesoria.trading import (
    BrokerUnavailable,
    OrderDenied,
    OrderNotFound,
    Profile,
    TradingService,
    suitability,
)

NOW = datetime(2026, 1, 12, 15, tzinfo=UTC)
PROFILE = Profile(risk="moderate", budget_usd=Decimal("10000"))


class Clock:
    now = NOW

    def __call__(self):
        return self.now


class Broker:
    def __init__(self, clock):
        self.clock = clock
        self.ask = "499.991"
        self.cash = "10000"
        self.buying_power = "20000"
        self.quote_age = 0
        self.holdings = []
        self.pending = []
        self.submissions = []
        self.entered = asyncio.Event()
        self.resume = None
        self.fail = False
        self.reads = []
        self.update = {}

    async def order_status(self, client_order_id):
        self.reads.append(client_order_id)
        return {
            "client_order_id": client_order_id, "id": "paper-123", "status": "filled",
            "symbol": "MSFT", "qty": "5", "limit_price": "500.00", "side": "buy",
            "type": "limit", "time_in_force": "day", "extended_hours": False,
            "filled_qty": "5", "filled_avg_price": "499.99", **self.update,
        }

    async def quote(self, symbol):
        return {
            "ask": self.ask,
            "timestamp": self.clock.now - timedelta(seconds=self.quote_age),
        }

    async def account(self):
        return {"cash": self.cash, "buying_power": self.buying_power, "trading_blocked": False}

    async def positions(self):
        return self.holdings

    async def open_orders(self):
        return self.pending

    async def submit_buy(self, *, symbol, qty, limit_price, client_order_id):
        self.submissions.append((symbol, qty, limit_price, client_order_id))
        self.entered.set()
        if self.resume is not None:
            await self.resume.wait()
        if self.fail:
            raise TimeoutError("provider response lost")
        return {"id": "paper-123", "status": "accepted"}


@pytest.fixture
def setup():
    clock = Clock()
    broker = Broker(clock)
    with TemporaryDirectory() as scratch:
        path = Path(scratch) / "orders.sqlite"
        service = TradingService(path, broker, clock=clock)
        yield service, broker, clock, path


def test_profile_and_demo_suitability():
    conservative = Profile(risk="conservative", budget_usd="10000")
    assert suitability(conservative, "BND")["eligible"] is True
    assert suitability(conservative, "MSFT")["eligible"] is False
    assert suitability(PROFILE, "MSFT")["max_exposure_usd"] == "3500.00"
    for value in ("NaN", "Infinity", "0", "-1"):
        with pytest.raises(ValidationError):
            Profile(risk="moderate", budget_usd=value)


async def test_explicit_approval_is_session_bound_durable_and_single_winner(setup):
    service, broker, clock, path = setup
    proposal = await service.propose("session-1", PROFILE, " msft ", 5)
    assert proposal.model_dump(mode="json") == {
        "id": proposal.id,
        "ticker": "MSFT",
        "qty": 5,
        "limit": "500.00",
        "max_cost": "2500.00",
        "expires": "2026-01-12T15:02:00Z",
        "status": "pending",
        "provider_order_id": None,
        "provider_status": None,
        "filled_qty": None,
        "filled_avg_price": None,
        "extended_hours": False,
        "dispatch_method": None,
        "dispatch_started_at": None,
    }
    other_instance = TradingService(path, broker, clock=clock)
    with pytest.raises(OrderNotFound, match="^Paper order not found\\.$"):
        await other_instance.decide("session-2", proposal.id, confirm=True, profile=PROFILE)
    with pytest.raises(OrderDenied, match="^Confirmation must be a boolean\\.$"):
        await other_instance.decide("session-1", proposal.id, confirm="true", profile=PROFILE)
    assert broker.submissions == []

    broker.resume = asyncio.Event()
    task = asyncio.create_task(
        service.decide("session-1", proposal.id, confirm=True, profile=PROFILE)
    )
    try:
        await asyncio.wait_for(broker.entered.wait(), 1)
        replay = await other_instance.decide("session-1", proposal.id, confirm=True, profile=PROFILE)
        assert replay.status == "submitting"
    finally:
        broker.resume.set()
        submitted = await task
    assert submitted.status == "submitted"
    assert submitted.provider_status == "accepted"
    assert submitted.provider_order_id == "paper-123"
    assert await other_instance.decide(
        "session-1", proposal.id, confirm=True, profile=PROFILE
    ) == submitted
    assert broker.submissions == [("MSFT", 5, Decimal("500.00"), f"asesoria-{proposal.id}")]


async def test_cancel_expire_and_replay_never_submit(setup):
    service, broker, clock, _ = setup
    first = await service.propose("session", PROFILE, "MSFT", 1)
    second = await service.propose("session", PROFILE, "MSFT", 1)
    cancelled = await service.decide("session", first.id, confirm=False, profile=PROFILE)
    assert cancelled.status == "cancelled"
    assert await service.decide("session", first.id, confirm=True, profile=PROFILE) == cancelled
    clock.now = second.expires
    expired = await service.decide("session", second.id, confirm=True, profile=PROFILE)
    assert expired.status == "expired"
    assert await service.decide("session", second.id, confirm=False, profile=PROFILE) == expired
    assert broker.submissions == []


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"quote_age": 121}, "A fresh ask is unavailable."),
        ({"quote_age": -6}, "A fresh ask is unavailable."),
        ({"ask": "NaN"}, "A fresh ask is unavailable."),
        ({"ask": "1e99999999999999"}, "A fresh ask is unavailable."),
        ({"ask": "0"}, "A fresh ask is unavailable."),
        ({"cash": "2400"}, "Insufficient unreserved cash or buying power."),
        ({"buying_power": "2400"}, "Insufficient unreserved cash or buying power."),
        (
            {"holdings": [{"symbol": "MSFT", "market_value": "1100"}]},
            "This purchase exceeds the profile's symbol exposure limit.",
        ),
        (
            {"pending": [{"symbol": "MSFT", "side": "buy", "qty": "3", "limit_price": "400"}]},
            "This purchase exceeds the profile's symbol exposure limit.",
        ),
        (
            {"pending": [{"symbol": "AAPL", "side": "buy", "qty": "20", "limit_price": "400"}]},
            "Insufficient unreserved cash or buying power.",
        ),
        (
            {"pending": [{"symbol": "AAPL", "side": "buy", "qty": "1", "limit_price": None}]},
            "Open buy exposure could not be verified.",
        ),
    ],
)
async def test_proposal_denies_unsafe_market_or_exposure(setup, change, message):
    service, broker, _, _ = setup
    for name, value in change.items():
        setattr(broker, name, value)
    with pytest.raises(OrderDenied) as denied:
        await service.propose("session", PROFILE, "MSFT", 5)
    assert str(denied.value) == message
    assert broker.submissions == []


async def test_proposal_denies_unsupported_quantity_symbol_and_risk(setup):
    service, broker, _, _ = setup
    for symbol, qty, profile, message in (
        ("TSLA", 1, PROFILE, "Ticker is outside the demo universe."),
        ("MSFT", True, PROFILE, "Quantity must be a whole number from 1 to 1000."),
        ("MSFT", 1001, PROFILE, "Quantity must be a whole number from 1 to 1000."),
        ("MSFT", 11, PROFILE, "This purchase exceeds the USD 5,000 order limit."),
        (
            "AAPL", 1, Profile(risk="conservative", budget_usd="10000"),
            "Ticker is not eligible for this profile.",
        ),
    ):
        with pytest.raises(OrderDenied) as denied:
            await service.propose("session", profile, symbol, qty)
        assert str(denied.value) == message
    assert broker.submissions == []


@pytest.mark.parametrize("change", ["price", "profile", "budget", "hours", "cash", "pending", "stale"])
async def test_confirmation_revalidates_without_raising_approved_limit(setup, change):
    service, broker, _, _ = setup
    proposal = await service.propose("session", PROFILE, "MSFT", 5)
    profile = PROFILE
    if change == "price":
        broker.ask = "500.01"
    elif change == "profile":
        profile = Profile(risk="conservative", budget_usd="10000")
    elif change == "budget":
        profile = Profile(risk="moderate", budget_usd="12000")
    elif change == "hours":
        broker.extended_hours = True
    elif change == "cash":
        broker.cash = "2499"
    elif change == "pending":
        broker.pending = [{"symbol": "MSFT", "side": "buy", "qty": "3", "limit_price": "400"}]
    else:
        broker.quote_age = 121
    with pytest.raises(OrderDenied):
        await service.decide("session", proposal.id, confirm=True, profile=profile)
    rejected = await service.decide("session", proposal.id, confirm=True, profile=PROFILE)
    assert rejected.status == "rejected"
    assert rejected.limit == proposal.limit
    assert broker.submissions == []


async def test_confirmation_uses_original_limit_after_ask_decreases(setup):
    service, broker, _, _ = setup
    proposal = await service.propose("session", PROFILE, "MSFT", 5)
    broker.ask = "450"
    submitted = await service.decide("session", proposal.id, confirm=True, profile=PROFILE)
    assert submitted.status == "submitted"
    assert broker.submissions == [("MSFT", 5, Decimal("500.00"), f"asesoria-{proposal.id}")]


async def test_uncertain_submit_is_durable_and_never_retried(setup):
    service, broker, clock, path = setup
    broker.submission_method = "synthetic-transport"
    proposal = await service.propose("session", PROFILE, "MSFT", 5)
    second = await service.propose("session", PROFILE, "NVDA", 1)
    broker.fail = True
    unknown = await service.decide("session", proposal.id, confirm=True, profile=PROFILE)
    assert unknown.status == "unknown"
    assert unknown.provider_order_id is None
    assert unknown.provider_status is None
    assert unknown.dispatch_method == "synthetic-transport"
    assert unknown.dispatch_started_at == NOW

    other_instance = TradingService(path, broker, clock=clock)
    assert await other_instance.decide(
        "session", proposal.id, confirm=True, profile=PROFILE
    ) == unknown
    with pytest.raises(OrderDenied, match="^Another paper order requires resolution\\.$"):
        await other_instance.decide("session", second.id, confirm=True, profile=PROFILE)
    assert broker.submissions == [("MSFT", 5, Decimal("500.00"), f"asesoria-{proposal.id}")]

    broker.update = {"status": "partially_filled", "filled_qty": "2"}
    partial = await other_instance.reconcile("session", proposal.id)
    assert partial.provider_status == "partially_filled" and partial.filled_qty == "2"
    broker.update["filled_qty"] = "1"
    with pytest.raises(BrokerUnavailable):
        await other_instance.reconcile("session", proposal.id)
    broker.update = {}
    filled = await other_instance.reconcile("session", proposal.id)
    assert filled.status == "submitted" and filled.provider_status == "filled"
    assert filled.dispatch_method == "synthetic-transport" and filled.dispatch_started_at == NOW
    assert (filled.filled_qty, filled.filled_avg_price) == ("5", "499.99")
    assert await service.reconcile("session", proposal.id) == filled
    assert broker.reads == [f"asesoria-{proposal.id}"] * 3
    assert len(broker.submissions) == 1


@pytest.mark.parametrize("invalid", [
    {"client_order_id": None}, {"client_order_id": "other"}, {"id": "different"},
    {"symbol": "NVDA"}, {"qty": "6"}, {"limit_price": "501"}, {"side": "sell"},
    {"type": "market"}, {"time_in_force": "gtc"}, {"extended_hours": True},
    {"filled_qty": "-1"}, {"filled_qty": "6"}, {"filled_qty": "4"},
    {"filled_avg_price": "NaN"}, {"filled_avg_price": None}, {"filled_avg_price": "501"},
    {"status": "partially_filled"}, {"status": "rejected"}, {"status": "bogus"},
])
async def test_inconsistent_broker_report_preserves_previous_state(setup, invalid):
    service, broker, _, _ = setup
    proposal = await service.propose("session", PROFILE, "MSFT", 5)
    accepted = await service.decide("session", proposal.id, confirm=True, profile=PROFILE)
    broker.update = invalid
    with pytest.raises(BrokerUnavailable):
        await service.reconcile("session", proposal.id)
    assert await service.decide("session", proposal.id, confirm=False, profile=PROFILE) == accepted
    assert len(broker.submissions) == 1


async def test_extended_session_requires_matching_explicit_choice(setup):
    service, broker, clock, _ = setup
    broker.extended_hours = True
    proposal = await service.propose("session", PROFILE, "MSFT", 5)
    assert proposal.extended_hours is True
    with pytest.raises(OrderDenied):
        await service.decide("session", proposal.id, confirm=True, profile=PROFILE)
    assert await service.reconcile("session", proposal.id) == proposal
    clock.now = proposal.expires
    assert (await service.reconcile("session", proposal.id)).status == "expired"
    assert broker.submissions == [] and broker.reads == []
