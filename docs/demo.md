# Live interview walkthrough

Use a **running API backed by a real tool-calling model**, with the actual indexed filings. Start a fresh authenticated session and send a research question during the interview. Do not use the scripted preview, fixture responses, or a saved answer in place of a live turn. The [private Azure API smoke](../evidence/azure/apple-json-mode.json) proves an earlier deployed revision; it does not prove the updated web chat. Use that chat for the walkthrough only after a browser-to-model turn on the intended deployment has been verified.

## Before presenting

- Use the real index from [the pinned public manifest](../data/sources.json) and verify Apple's annual risk factors before the session. If retrieval or model access is unavailable, state what failed; do not switch to a scripted response. “Latest” means latest in the index.
- Select and check the tool-calling model and supply the bearer token [outside chat](../config/environment.example). Do not show real environment values, account identifiers, raw traces, or request headers on screen. Use a fresh session and keep the model, index snapshot and observed latency handy.
- Open the [Azure chat](https://ca-asesoria.yellowsand-ca87f57b.eastus2.azurecontainerapps.io/) and connect as the authorized operator before sharing your screen. Use the moderate profile and USD 10,000. Send the three original questions below, not follow-ups that reveal an expected answer. The shell is public; chat and decisions are not.
- Use only the dedicated Paper account. Verify regular hours, a fresh ask, buying power, positions and open orders. The pilot sends a [day limit buy](https://docs.alpaca.markets/docs/trading/orders/) without extended hours. The December 21 regular session opens at 09:30 Lima, after the 09:00 deadline. If a guard stops the proposal, disclose that the execution requirement is still open.

## Start the session

Use the [web chat](web.md) if it is running against the verified live backend. The equivalent HTTP walkthrough below must also use the real-provider app. Run it within the authorized network boundary; for a loopback run, use the [normal API startup command](../README.md), not a fixture server. Keep shell tracing off (`set +x`) and do not show the real token.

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

**Separate human decision:** review the exact terms and expiration. In the web chat, the operator can choose **Confirmar compra simulada** or **Cancelar propuesta**. Do not send a second decision by API. The command below is an alternative only for an API-only session, after the operator has explicitly chosen to submit. Set `ORDER_ID` from this session's `proposal.id` and act before expiry:

```bash
post "/sessions/$SESSION_ID/orders/$ORDER_ID/decision" '{"decision":"confirm"}'
```

Use `{"decision":"cancel"}` instead if you decline. Never run both. `submitted` with a provider reference means accepted by the paper broker, **not filled**. Check the Alpaca **paper** account and report the actual provider status. If you get `unknown`, a timeout or a dropped decision response, do not replay it; use the [paper reconciliation procedure](paper-trading.md).

## When a live prerequisite is missing

- If the web deployment is not verified, do not present its scripted preview. If an authorized live API is available, show an actual request to it and say that the newer browser path remains unverified.
- If markets are unavailable, keep the comparison's missing quote, trend or news explicit. No paper decision without trading eligibility, a fresh quote and a separate human approval.
- If no live model call succeeds, present the exact failure as incomplete. [Recorded hosted evidence](../evidence/azure/apple-json-mode.json) is historical evidence only. Scripted fixtures are software tests, not interview output.

## Capture evidence only after the run

Show the three actual outcomes, the distinct HTTP decision, and a redacted paper-account order reference and status only if verified. Describe blockers explicitly. If you include a video or trial URL later, confirm access and share it separately; do not publish tokens, session IDs, account data, or customer information. The fixture JSON/CSV show independent evaluation and cannot substitute for proof of a real provider call or paper order.
