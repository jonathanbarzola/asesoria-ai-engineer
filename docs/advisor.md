# AsesorIA advisor API

The pilot uses Microsoft Agent Framework and an OpenAI-compatible Chat Completions model with tool calling. Answers are in Spanish and carry a disclaimer. The advisor can read public market evidence and prepare a paper buy, but cannot place, cancel, or confirm an order from chat.

## Run

Provision secrets in the process environment or the deployment platform's secret store; the app does not load a `.env` file. Select a model that supports tool calling and follows instructions to return JSON. The default provider is Azure OpenAI; there is no credential fallback.

| Environment variable | Purpose |
| --- | --- |
| `ASESORIA_API_TOKEN` | Required for all private routes. Use a high-entropy operator token. Without it the app exposes liveness and denies private requests. Not needed for standalone `build_chat_client()`. |
| `ASESORIA_LLM_PROVIDER` | `azure` (default), `openai`, or `ollama`. |
| `ASESORIA_LLM_JSON_MODE` | `false` by default. The hosted pilot sets it to `true` on a model that supports JSON-object mode with tools. The local draft schema and citation/order checks still apply. |
| `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_DEPLOYMENT` | Azure resource HTTPS origin and chat deployment name. Managed identity accepts only `https://<resource>.openai.azure.com`. |
| `ASESORIA_AZURE_AUTH` | `key` (default) requires `AZURE_OPENAI_API_KEY`. `managed_identity` requires an assigned `AZURE_OPENAI_MANAGED_IDENTITY_CLIENT_ID` and rejects `AZURE_OPENAI_API_KEY` and `AZURE_OPENAI_AD_TOKEN`. |
| `AZURE_OPENAI_API_VERSION` | Defaults to `2024-10-21`. |
| `ASESORIA_OPENAI_API_KEY`, `ASESORIA_OPENAI_MODEL` | Required for explicit OpenAI mode. The app does not use `OPENAI_API_KEY`, ambient OpenAI endpoints, or ambient OpenAI headers. |
| `ASESORIA_OLLAMA_MODEL` | Required in Ollama mode. Preload a local tool-calling model. The endpoint is fixed to `http://127.0.0.1:11434/v1/`. |
| `ASESORIA_RAG_INDEX` | Local built index, default `var/rag.sqlite3`; see [retrieval](retrieval.md). A missing index provides no documentary evidence. |
| `ALPACA_API_KEY`, `ALPACA_SECRET_KEY` | Both are optional for RAG-only use. Providing both enables market reads via Alpaca MCP; use a dedicated **paper** account. |
| `ASESORIA_TRADE_ENABLED` | Defaults to `false`. Enable paper proposals and decisions only with the Alpaca credentials above. |
| `ASESORIA_STATE_DB` | SQLite order state, default `var/paper.sqlite3`; use a persistent, access-controlled location distinct from the RAG index. |

```bash
uv run --locked uvicorn asesoria.api:app --host 127.0.0.1 --port 8000 --no-access-log --log-config config/logging.json
```

Use one worker: the session map is process-local and a restart drops profile and chat history. The paper order database persists; use the operator procedure in [paper trading](paper-trading.md) for any unresolved orders. Behind a proxy, require TLS and keep authorization headers, request bodies, and session/order paths out of access logs. This is a **single-operator** API: a valid bearer token grants access to any session whose UUID the operator knows; UUIDs separate state, not users. Do not expose this design as multi-tenant authentication.

## Routes

Examples use an existing `ASESORIA_API_TOKEN` and `curl`. Set `SESSION_ID` and `ORDER_ID` from the appropriate responses. Do not put actual credentials into documentation, shell history, or shared output.

```bash
curl -sS http://127.0.0.1:8000/healthz

curl -sS -X POST http://127.0.0.1:8000/sessions \
  -H "Authorization: Bearer $ASESORIA_API_TOKEN" -H 'Content-Type: application/json' \
  -d '{"risk":"moderate","budget_usd":"10000"}'

curl -sS -X POST "http://127.0.0.1:8000/sessions/$SESSION_ID/chat" \
  -H "Authorization: Bearer $ASESORIA_API_TOKEN" -H 'Content-Type: application/json' \
  -d '{"message":"¿Qué riesgos menciona Apple en su último reporte anual?"}'
```

Session creation returns `201` and a `session_id`; risk is `conservative`, `moderate`, or `aggressive`. The authenticated operator must explicitly select the profile and budget at creation. Neither subsequent user text nor model output can change them. A chat response contains `answer`, `insufficient`, `citations`, `trace`, and `proposal` (normally `null`). Render `answer` as text, and link only the validated URLs in `citations`; tool excerpts and headlines are untrusted data. With insufficient documentary support the response says `no tengo información suficiente`. Citations are resolved against this turn's retrieved chunk IDs, not the model's links. This proves source provenance, not sentence-by-sentence entailment. A public filing cannot attest to a session's order state: recognizable model-generated order-status claims trigger abstention even with a valid citation. This text check is heuristic and may reject benign wording; use only the backend proposal and decision response as authoritative order state. Price and fundamentals may be missing; the system does not invent them or substitute broker account content.

For `{"message":"Compra 5 acciones de MSFT."}`, an enabled broker may return a `pending` proposal with its ID, size, limit, maximum cost and expiration. Review these values before calling the decision endpoint. A message such as `Confirmo` cannot submit anything.

```bash
curl -sS -X POST "http://127.0.0.1:8000/sessions/$SESSION_ID/orders/$ORDER_ID/decision" \
  -H "Authorization: Bearer $ASESORIA_API_TOKEN" -H 'Content-Type: application/json' \
  -d '{"decision":"confirm"}'
```

Use `cancel` instead of `confirm` to cancel a pending proposal. Only this endpoint invokes the backend decision guard. Unknown or wrong-session orders are not found, disabled trading is unavailable, and broker uncertainty is not retried. `submitted` tells you the paper broker returned an order reference; it does not mean filled. Treat `unknown` (or a response lost during a decision) as needing operator investigation, not an invitation to retry.

## Evidence, limits, and telemetry

- The model sees exactly `search_knowledge`, `market_data`, `lookup_suitability`, `calculate`, and `propose_buy`. No tool can send a decision or call unrestricted MCP. The request wrappers bind the authenticated session/profile on the server. A proposal accepted by the guard is serialized from the backend, not parsed from model output.
- Requests use up to 16 KiB of JSON and 2,000 characters per user message. The last four chat exchanges are passed as separate user and assistant messages. Each session serializes chat and decision calls, with a five-second limit waiting for the session; the process accepts at most 256 sessions and 32 in-flight authenticated requests. The pilot has no server-side session refresh, delete, or persistence endpoint.
- The advisor limits a turn to 55 seconds, ten tool executions and up to four bounded excerpts per search. The model output limit is 1,200 completion tokens per round. A timed-out local embedding task may finish in its worker; at most two search workers hold slots per advisor. Cold model/index startup and repeated MCP calls affect latency and can cause abstention.
- The calculator accepts a finite Decimal range, using only add, subtract, multiply, divide, percent change, or simple annual compounding (rate in percent, 0–50 periods). It rounds the result to at most eight fractional places; it does not execute input as expressions.
- `asesoria.advisor` emits INFO records with a structured `tool_event` field: tool name, bounded arguments, status, and selected output. The checked-in [logging configuration](../config/logging.json) emits those events to stderr without HTTP access logs. It excludes the verbatim search query/excerpts from logs, but callers receive bounded excerpts in the private trace. Keep Agent Framework sensitive-data telemetry and raw SDK/HTTP/MCP transport logging disabled. Never put credentials or unnecessary personal data in chat. Keep traces access-controlled and do not log complete requests or responses.

The focused tests use real Microsoft Agent orchestration with scripted HTTP responses, a fixture document and a non-network paper broker. They verify routing and order guards, not live market coverage, provider quality, order acceptance, or fills.
