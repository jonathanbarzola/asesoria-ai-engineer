"""Private Alpaca paper adapter. Expose only the summarized market read to the advisor."""

import asyncio
import json
import os
import re
import sys
import unicodedata
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from agent_framework import Content, MCPStdioTool
from agent_framework.exceptions import ToolExecutionException
from agent_framework.observability import OBSERVABILITY_SETTINGS
from mcp.client.stdio import StdioServerParameters, stdio_client

from .trading import (
    CENT,
    MAX_ORDER,
    MAX_QTY,
    OPEN_ORDERS_LIMIT,
    QUOTE_AGE,
    UNIVERSE,
    BrokerUnavailable,
    aware_timestamp,
    bounded_decimal,
    broker_reference,
    normalize_symbol,
    verified_fill,
)

_SUBMIT = "place_stock_order"
_SERVER = "alpaca-mcp-server==2.4.1"
_MARKET_TOOLS = frozenset({"get_stock_latest_quote", "get_stock_bars", "get_news"})
_PAPER_TOOLS = _MARKET_TOOLS | {
    "get_account_info", "get_all_positions", "get_orders", "get_order_by_client_id",
    "get_clock", _SUBMIT,
}
_MAX_PAYLOAD = 512_000
_REQUEST_TIMEOUT = 10
_UNAVAILABLE = "Alpaca paper broker evidence is unavailable."


class _PaperStdioTool(MCPStdioTool):
    @asynccontextmanager
    async def get_mcp_client(self):
        # Keep third-party process diagnostics out of application logs.
        server = StdioServerParameters(command=self.command, args=self.args, env=self.env)
        with open(os.devnull, "w", encoding="utf-8") as stderr:
            async with stdio_client(server, errlog=stderr) as streams:
                yield streams

    async def logging_callback(self, params) -> None:
        # Server log notifications may contain private brokerage data.
        pass

    async def _invoke_tool(self, tool_name, kwargs, trace_context):
        # The pinned framework retries transport losses in call_tool. Convert them at
        # the RPC boundary so an ambiguous order is never sent a second time.
        declared = self._tool_param_names_by_name.get(tool_name)
        if declared is None or not kwargs.keys() <= declared:
            raise ToolExecutionException("Alpaca paper order schema could not be verified.")
        try:
            return await super()._invoke_tool(tool_name, kwargs, trace_context)
        except Exception:
            raise ToolExecutionException(_UNAVAILABLE) from None


def _parse_result(result):
    # Agent Framework includes parser text in errors; never return provider diagnostics.
    if result.is_error:
        return _UNAVAILABLE
    if result.structured_content is not None:
        return json.dumps(result.structured_content, separators=(",", ":"))
    return [
        Content.from_text(item.text) for item in result.content if getattr(item, "type", None) == "text"
    ]


def _data(value):
    if isinstance(value, dict):
        if "error" in value or "errors" in value or value.get("isError") is True:
            raise ValueError
        if "_alpaca_mcp_security" in value:
            return _data(value["data"])
    return value


def _unpack(result):
    parts = [result] if isinstance(result, str) else result
    if not isinstance(parts, list) or not 1 <= len(parts) <= 500:
        raise ValueError
    decoded = []
    size = 0
    for part in parts:
        if not isinstance(part, str):
            if getattr(part, "type", None) != "text":
                raise ValueError
            part = part.text
        if not isinstance(part, str):
            raise ValueError
        size += len(part)
        if size > _MAX_PAYLOAD:
            raise ValueError
        decoded.append(_data(json.loads(part, parse_float=str)))
    return decoded[0] if len(decoded) == 1 else decoded


def _rows(data, field: str, *, maximum: int = 500) -> list[dict]:
    if isinstance(data, dict):
        if field != "news" and data.get("next_page_token"):
            raise ValueError
        if field in {"orders", "positions"} and "result" in data:
            # FastMCP wraps OpenAPI top-level arrays in a structured result object.
            if data.keys() != {"result"}:
                raise ValueError
            data = data["result"]
        elif field in data:
            data = data[field]
        elif "symbol" in data:  # Some MCP text arrays contain one record per block.
            data = [data]
    if not isinstance(data, list) or len(data) > maximum or not all(
        isinstance(row, dict) for row in data
    ):
        raise ValueError
    return data


def _short_text(value: object, limit: int) -> str:
    if not isinstance(value, str):
        raise ValueError
    # Strip whitespace/control/format characters; omission of the article body is intentional.
    cleaned = "".join(" " if unicodedata.category(c).startswith("C") else c for c in value[:1024])
    cleaned = " ".join(cleaned.split())[:limit]
    if not cleaned:
        raise ValueError
    return cleaned


def _news_url(value: object) -> str:
    if not isinstance(value, str) or len(value) > 512 or any(
        c.isspace() or unicodedata.category(c).startswith("C") for c in value
    ) or "\\" in value:
        raise ValueError
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https" or not parsed.hostname
        or parsed.username is not None or parsed.password is not None
    ):
        raise ValueError
    return urlunsplit(("https", parsed.netloc, parsed.path, "", ""))


def _iso(value: object) -> str:
    return aware_timestamp(value).isoformat().replace("+00:00", "Z")


class AlpacaMCP:
    submission_method = f"{_SERVER}/{_SUBMIT}"

    def __init__(
        self, api_key: str, secret_key: str, *, trading: bool = False, extended_hours: bool = False,
    ):
        if not all(
            isinstance(value, str) and 1 <= len(value) <= 256
            and value.isascii() and value.isprintable() and not any(c.isspace() for c in value)
            for value in (api_key, secret_key)
        ):
            raise ValueError("Explicit Alpaca paper credentials are required.")
        self._secrets = (api_key, secret_key)
        self._tools = _PAPER_TOOLS if trading is True else _MARKET_TOOLS
        groups = "account,trading,assets,stock-data,news" if trading is True else "stock-data,news"
        self._mcp = _PaperStdioTool(
            name="alpaca-paper", command="uvx",
            args=["--python", sys.executable, _SERVER],
            env={
                "ALPACA_API_KEY": api_key,
                "ALPACA_SECRET_KEY": secret_key,
                "ALPACA_PAPER_TRADE": "true",
                "ALPACA_TOOLSETS": groups,
                "DATA_API_URL": "https://data.alpaca.markets",
                "PYTHON_DOTENV_DISABLED": "1",
                "UV_CACHE_DIR": os.environ.get("UV_CACHE_DIR", str(Path("var/uv-cache").resolve())),
                "UV_PYTHON_DOWNLOADS": "never",
            },
            allowed_tools=self._tools,
            load_prompts=False,
            request_timeout=_REQUEST_TIMEOUT,
            max_discovery_items=128,
            parse_tool_results=_parse_result,
        )
        self._active = False
        # Opt-in: lets a day limit buy rest in pre-market/after-hours sessions (Alpaca requires
        # type=limit, time_in_force=day). It does not relax the quote-freshness checks.
        self._extended_hours = trading is True and extended_hours is True

    @property
    def extended_hours(self) -> bool:
        return self._extended_hours

    async def __aenter__(self):
        if self._active or OBSERVABILITY_SETTINGS.SENSITIVE_DATA_ENABLED:
            raise BrokerUnavailable("Alpaca paper broker configuration is unsafe.")
        try:
            async with asyncio.timeout(30):
                await self._mcp.__aenter__()
        except Exception:
            raise BrokerUnavailable("Alpaca paper broker could not be started.") from None
        self._active = True
        return self

    async def __aexit__(self, exc_type, exc, tb):
        self._active = False
        try:
            await self._mcp.__aexit__(None, None, None)
        except Exception:
            if exc_type is None:
                raise BrokerUnavailable("Alpaca paper broker could not be closed.") from None

    async def _call(self, name: str, **kwargs):
        if name not in self._tools or name == _SUBMIT and (
            kwargs.get("side"), kwargs.get("type"), kwargs.get("time_in_force")
        ) != ("buy", "limit", "day"):
            raise BrokerUnavailable("Paper broker operation is not allowed.")
        if not self._active or OBSERVABILITY_SETTINGS.SENSITIVE_DATA_ENABLED:
            raise BrokerUnavailable(_UNAVAILABLE)
        try:
            async with asyncio.timeout(_REQUEST_TIMEOUT):
                return _unpack(await self._mcp.call_tool(name, **kwargs))
        except Exception:
            raise BrokerUnavailable(_UNAVAILABLE) from None

    @staticmethod
    def _ticker(symbol: str) -> str:
        ticker = normalize_symbol(symbol)
        if ticker not in UNIVERSE:
            raise BrokerUnavailable("Market ticker is not supported.")
        return ticker

    async def quote(self, symbol: str) -> dict:
        ticker = self._ticker(symbol)
        try:
            response = await self._call("get_stock_latest_quote", symbols=ticker, feed="iex")
            row = response["quotes"][ticker]
            ask, bid = bounded_decimal(row["ap"]), bounded_decimal(row["bp"])
            if ask <= 0 or bid < 0 or bid > ask:
                raise ValueError
            return {"price": str(ask), "ask": str(ask), "bid": str(bid), "timestamp": _iso(row["t"])}
        except (KeyError, TypeError, ValueError, OverflowError):
            raise BrokerUnavailable(_UNAVAILABLE) from None

    async def _daily(self, ticker: str) -> dict:
        data = await self._call(
            "get_stock_bars", symbols=ticker, timeframe="1Day", days=14,
            feed="iex", limit=10, adjustment="all",
        )
        rows = _rows(data["bars"], ticker, maximum=10)
        closes = {aware_timestamp(row["t"]): bounded_decimal(row["c"]) for row in rows}
        if len(closes) < 2 or any(close <= 0 for close in closes.values()):
            raise ValueError
        first, last = closes[min(closes)], closes[max(closes)]
        change = (last / first - 1) * 100
        return {
            "bars": len(closes), "return_pct": str(change.quantize(CENT)),
            "trend": "up" if change > 0 else "down" if change < 0 else "flat",
        }

    async def _headlines(self, ticker: str) -> list[dict]:
        data = await self._call("get_news", symbols=ticker, limit=3)
        headlines = []
        for row in _rows(data, "news", maximum=3):
            try:
                item = {
                    "headline": _short_text(row["headline"], 180),
                    "source": _short_text(row["source"], 48),
                    "date": _iso(row["created_at"]),
                    "url": _news_url(row["url"]),
                }
                if not any(secret in value for secret in self._secrets for value in item.values()):
                    headlines.append(item)
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
        if not headlines:
            raise ValueError
        return sorted(headlines, key=lambda item: item["date"], reverse=True)

    async def market(self, symbol: str) -> dict:
        ticker = self._ticker(symbol)
        result = {"ticker": ticker}
        for key, read in (("quote", self.quote), ("daily", self._daily), ("headlines", self._headlines)):
            try:
                result[key] = await read(ticker)
            except (BrokerUnavailable, KeyError, TypeError, ValueError, ArithmeticError):
                result[key] = {"status": "unavailable"}
        return result

    async def account(self) -> dict:
        try:
            if not self.extended_hours:
                clock = await self._call("get_clock")
                now = datetime.now(UTC)
                age = now - aware_timestamp(clock["timestamp"])
                if (
                    clock["is_open"] is not True or not -timedelta(seconds=5) <= age <= QUOTE_AGE
                    or aware_timestamp(clock["next_close"]) <= now
                ):
                    raise ValueError
            data = await self._call("get_account_info")
            if data["status"] != "ACTIVE" or data["currency"] != "USD":
                raise ValueError
            return {
                "cash": str(bounded_decimal(data["cash"])),
                "buying_power": str(bounded_decimal(data["buying_power"])),
                "trading_blocked": any(data.get(key) is not False for key in (
                    "account_blocked", "trade_suspended_by_user",
                )) or data["trading_blocked"] is not False,
            }
        except (KeyError, TypeError, ValueError, OverflowError):
            raise BrokerUnavailable(_UNAVAILABLE) from None

    async def _records(self, tool: str, field: str, fields: tuple[str, ...], **kwargs) -> list[dict]:
        data = await self._call(tool, **kwargs)
        try:
            records = []
            for row in _rows(data, field):
                # Never omit an ambiguous row when the buyer's exposure is at stake.
                if (not set(fields).issubset(row) or not row["symbol"]
                        or normalize_symbol(row["symbol"]) != row["symbol"]
                        or row.keys() & {"error", "errors", "isError", "next_page_token"}):
                    raise ValueError
                records.append({name: row[name] for name in fields})
            return records
        except ValueError:
            raise BrokerUnavailable(_UNAVAILABLE) from None

    async def positions(self) -> list[dict]:
        return await self._records("get_all_positions", "positions", ("symbol", "market_value"))

    async def open_orders(self) -> list[dict]:
        return await self._records(
            "get_orders", "orders", ("symbol", "side", "qty", "limit_price"),
            status="open", limit=OPEN_ORDERS_LIMIT,
        )

    async def submit_buy(
        self, *, symbol: str, qty: int, limit_price: Decimal, client_order_id: str,
    ) -> dict:
        ticker = self._ticker(symbol)
        if not (
            type(qty) is int and 1 <= qty <= MAX_QTY
            and isinstance(limit_price, Decimal) and limit_price.is_finite()
            and CENT <= limit_price <= MAX_ORDER / qty and limit_price == limit_price.quantize(CENT)
            and isinstance(client_order_id, str)
            and re.fullmatch(r"asesoria-[A-Za-z0-9]{1,32}", client_order_id)
        ):
            raise BrokerUnavailable("Paper buy parameters are invalid.")
        data = await self._call(
            _SUBMIT, symbol=ticker, side="buy", qty=str(qty), type="limit", time_in_force="day",
            limit_price=str(limit_price.quantize(CENT)), client_order_id=client_order_id,
            **({"extended_hours": True} if self._extended_hours else {}),
        )
        try:
            order_id, status = broker_reference(data)
            if any(secret in order_id for secret in self._secrets):
                raise ValueError
            filled, price = verified_fill(
                data, client_order_id=client_order_id, ticker=ticker, qty=qty,
                limit=limit_price, extended_hours=self.extended_hours,
            )
        except (KeyError, TypeError, ValueError):
            raise BrokerUnavailable(_UNAVAILABLE) from None
        return {"id": order_id, "status": status, "filled_qty": filled, "filled_avg_price": price}

    async def order_status(self, client_order_id: str) -> dict:
        """Project the provider's order by our idempotency key; read-only."""
        if not isinstance(client_order_id, str) or not re.fullmatch(
            r"asesoria-[A-Za-z0-9]{1,32}", client_order_id
        ):
            raise BrokerUnavailable("Paper order reference is invalid.")
        data = await self._call("get_order_by_client_id", client_order_id=client_order_id)
        try:
            order_id, status = broker_reference(data)
            if data.get("client_order_id") != client_order_id or any(
                secret in order_id for secret in self._secrets
            ):
                raise ValueError
            return {key: data[key] for key in (
                "id", "status", "client_order_id", "filled_qty", "filled_avg_price",
                "symbol", "qty", "limit_price", "side", "type", "time_in_force", "extended_hours",
            )}
        except (KeyError, TypeError, ValueError):
            raise BrokerUnavailable(_UNAVAILABLE) from None
