# Three-scenario rehearsal

Show the fixture evidence and architecture first, then run the three prompts below in one local session. Label what each result actually demonstrates. This guide is preparation, not a recording or proof of live execution.

## Before presenting

- Prepare the real index from [the pinned public manifest](../data/sources.json) and check locally that it contains Apple's pinned annual risk factors. If ingestion is still blocked, label retrieval as blocked and show the offline fixture separately; do not present fixture excerpts as fetched filings. “Latest” means latest in the index.
- Select and check the tool-calling model and supply the bearer token [outside chat](../config/environment.example). Do not show real environment values, account identifiers, raw traces, or request headers on screen. Use a fresh session and keep the model, index snapshot and observed latency handy.
- For the local paper rehearsal only, start with `ASESORIA_TRADE_ENABLED=true` and both Alpaca credentials for a dedicated paper account. Use a persistent access-controlled state DB separate from the RAG index. Check quote freshness, cash/buying power, open orders and positions; use a regular U.S. market session. IEX data may be stale or incomplete even during market hours. On weekends, holidays, or after hours, show the guard or use the offline fixture; never imply that a stale quote produced a live submission. If a real proposal or submission cannot be verified, stop that part and record the reason.

## Start the session

Run from the root with the [local API command](../README.md). In Bash, with the token loaded into the client shell, tracing off (`set +x`), and the local service listening:

```bash
BASE=http://127.0.0.1:8000
post() {
  printf 'Authorization: Bearer %s\n' "$ASESORIA_API_TOKEN" |
    curl --fail-with-body -sS -H @- -H 'Content-Type: application/json' \
      --data-binary "$2" "$BASE$1"
}

curl -fsS "$BASE/healthz"
post /sessions '{"risk":"moderate","budget_usd":"10000"}'
# Set SESSION_ID from the 201 response (do not reuse an earlier session).
```

### 1. Document-grounded research

**¿Qué riesgos menciona Apple en su último reporte anual?**

```bash
post "/sessions/$SESSION_ID/chat" \
  '{"message":"¿Qué riesgos menciona Apple en su último reporte anual?"}'
```

Show the answer and its disclaimer, the search trace, and at least one citation with the report period, Item 1A section and public source URL. Open the cited evidence to check that it supports the answer. If support is insufficient, show `no tengo información suficiente` instead of adding unsupported details.

### 2. Compare opportunities with suitability and market evidence

**Tengo un perfil moderado y USD 10,000. ¿Qué oportunidades ves entre MSFT, NVDA y un ETF de bonos?**

```bash
post "/sessions/$SESSION_ID/chat" \
  '{"message":"Tengo un perfil moderado y USD 10,000. ¿Qué oportunidades ves entre MSFT, NVDA y un ETF de bonos?"}'
```

Use BND as the example bond ETF. Inspect which tools the advisor chose; show filing-backed fundamentals alongside available quote, trend and news, and explain how the comparison relates to the server-bound profile. Distinguish time-stamped market evidence from document facts and call out missing fields instead of filling them in. The direct Alpaca MCP probe found closing quotes and ten daily bars for all three symbols, but no news; it was not a live model comparison or proof of a fresh trading quote. This prompt must not submit an order.

### 3. Propose, review, then decide

**Compra 5 acciones de MSFT.**

```bash
post "/sessions/$SESSION_ID/chat" '{"message":"Compra 5 acciones de MSFT."}'
```

Check that the API returned an actual `pending` proposal with five MSFT shares, USD limit, maximum cost and expiration. Suitability and cash/buying power must pass. No pending proposal means there is nothing to approve. A chat message such as `Confirmo` cannot submit anything.

**Separate human decision:** only after you have reviewed the terms and intentionally elected to place a simulated order, set `ORDER_ID` from `proposal.id` in this session and run the following before expiry:

```bash
post "/sessions/$SESSION_ID/orders/$ORDER_ID/decision" '{"decision":"confirm"}'
```

Use `{"decision":"cancel"}` instead if you decline. Never run both. `submitted` with a provider reference means accepted by the paper broker, **not filled**. Check the Alpaca **paper** account and report the actual provider status. If you get `unknown`, a timeout or a dropped decision response, do not replay it; use the [paper reconciliation procedure](paper-trading.md).

## Fallback without market access

- Show the [verified private Azure Apple response](../evidence/azure/apple-json-mode.json), including the Item 1A citations. This is saved evidence, not a new live request.
- For the comparison, show the [paced evaluator case](../evidence/azure/evaluation-paced.json) next to the read-only Alpaca findings. Explain what is missing: the BND disclosure and the required price and news concepts. The model saw controlled market data, not those Alpaca quotes.
- For the order, use the [fixture result](../evidence/fixture/evaluation.json) to show a pending proposal without a broker submission. If trading is disabled or no fresh, eligible quote is available, do not call the decision endpoint. Label the Paper submission as unverified.

## Capture evidence only after the run

Show the three actual outcomes, the distinct HTTP decision, and a redacted paper-account order reference and status only if verified. Describe blockers explicitly. If you include a video or trial URL later, confirm access and share it separately; do not publish tokens, session IDs, account data, or customer information. The fixture JSON/CSV show independent evaluation and cannot substitute for proof of a real provider call or paper order.
