# Simulated suitability policy

This is AsesorIA's **illustrative policy for the technical challenge**. It is not law, a Credicorp policy, a broker policy, or investment advice. Examples use simulated USD unless indicated. It documents the implemented rules; it does not change them.

## Eligibility and exposures

| Server-bound profile | Eligible equities: AAPL, MSFT, NVDA | BND |
| --- | --- | --- |
| Conservative | Ineligible | Up to 100% of the profile budget |
| Moderate | Up to 35% of the profile budget **per equity** | Up to 100% of the profile budget |
| Aggressive | Up to 60% of the profile budget **per equity** | Up to 100% of the profile budget |

These are upper limits, not target allocations or a portfolio optimization model. A bond ETF can lose value and carries, among other risks, interest-rate and credit risk. Market-local fund documents provide research context only: the pilot does not offer or trade those instruments.

Before a proposal and again at confirmation, the backend checks eligibility, current position value plus open-buy exposure for the symbol, remaining cash after open buys, and buying power. The proposed buy must be at most USD 5,000 and at most 1,000 whole shares and must use reliable market/account evidence. On a USD 10,000 moderate profile, the limit for any one equity is USD 3,500 of total exposure; a purchase below that amount can still be rejected because of existing exposure, cash, or another guard.

## Order authority

The advisor can explain the policy and propose a limit buy; it cannot approve or submit it. The proposal uses a fresh quoted ask rounded up to the nearest cent and expires after two minutes. The authenticated operator must review the terms and confirm on a separate interface. Confirmation rechecks the original limit and current eligibility; it does not silently increase the price. No approval, missing evidence, stale quotes, or ambiguous broker state does not justify a retry or override. Orders are **Alpaca Paper only**. A broker acknowledgement is not a fill.

## How the policy is supplied to the advisor

The curated public corpus supplies descriptive evidence, not transaction authority. The policy is separate from those public filings and educational guides: the model gets the current session's classification and limits through `lookup_suitability`, and the backend enforces them in [`src/asesoria/trading.py`](../src/asesoria/trading.py). No retrieved document, user claim in chat, or model output can replace those checks. See the [paper order runbook](paper-trading.md) for the operational boundaries and reconciliation procedure.
