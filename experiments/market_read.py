"""Read only public market fields via the paper adapter. Never open the trading toolset."""

import asyncio
import json
from datetime import UTC, datetime
from time import perf_counter

from asesoria.alpaca import AlpacaMCP
from asesoria.settings import AlpacaSettings


async def main():
    settings = AlpacaSettings()
    t0 = perf_counter()
    async with AlpacaMCP(
        settings.alpaca_key.get_secret_value(),
        settings.alpaca_secret.get_secret_value(),
        trading=False,
    ) as market:
        result = {
            "utc": datetime.now(UTC).isoformat(),
            "transport": "MCPStdioTool",
            "server": "alpaca-mcp-server==2.4.1",
            "trading": False,
            "startup_ms": round(1000 * (perf_counter() - t0), 2),
            "samples": [],
        }
        for symbol in ("MSFT", "NVDA", "BND"):
            t0 = perf_counter()
            data = await market.market(symbol)
            result["samples"].append(
                {
                    "symbol": symbol,
                    "elapsed_ms": round(1000 * (perf_counter() - t0), 2),
                    "quote_as_of": data["quote"].get("timestamp"),
                    "bars": data["daily"].get("bars"),
                    "headlines": len(data["headlines"])
                    if isinstance(data["headlines"], list)
                    else None,
                }
            )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
