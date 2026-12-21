# AsesorIA advisor API

The pilot uses a **single Microsoft Agent Framework agent with a model/tool loop**, not a supervisor, multi-agent team, or agent handoff. On each eligible turn the model selects from a fixed set of tools, the framework feeds the tool results back to the same model, and the server validates its final draft. Answers are in Spanish and carry a disclaimer. Chat can initiate a pending paper proposal, but cannot place, cancel, or confirm an order.

The server does not read filings, market data or suitability before the model asks. For comparisons of two or three supported instruments or an explicit eligibility question about one instrument, it offers `research_instruments`. The model can use individual tools instead. Only the current question determines the group; BND is an example for a generic bond ETF, not a recommendation.

The group retrieves one filing per instrument. The model chooses `include_market` and `include_suitability` independently. A full three-instrument comparison costs nine reads. Each execution is traced and charged to the same ten-call, 55-second budget. The group cannot propose or submit an order.

For a broad latest 10-K overview the model can set `annual_risks=true` with a ticker, `latest=true` and a business query. Three additional searches cover operations, competition and international trade. These are search terms, not findings. This mode cannot be combined with `related_queries`. Each search preserves the issuer and annual filing filters. `annual_risks` and `research_instruments` check the full planned cost first. The separate `related_queries` mode checks each read and may return partial results at the limit.

For broad filing questions the model can group a primary query and up to two `related_queries` into one tool request. Every search uses the same ticker, form and latest flag, counts separately toward the ten-call limit, and produces its own trace when executed. The model chooses the topics. Single searches keep their original output. Grouping reduces round trips; it does not guarantee complete coverage or authorize citations from another turn.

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

Open `/` for the [Spanish research chat](web.md). Only the inert shell, its CSS/JS and `/healthz` are public to the app's ingress; model interactions, feedback and Paper actions require the pilot bearer. The examples use an existing `ASESORIA_API_TOKEN` and `curl`. Set `SESSION_ID` and `ORDER_ID` from the appropriate responses. Do not put actual credentials into documentation, shell history, or shared output.

```bash
curl -sS http://127.0.0.1:8000/healthz

curl -sS -X POST http://127.0.0.1:8000/sessions \
  -H "Authorization: Bearer $ASESORIA_API_TOKEN" -H 'Content-Type: application/json' \
  -d '{"risk":"moderate","budget_usd":"10000"}'

curl -sS -X POST "http://127.0.0.1:8000/sessions/$SESSION_ID/chat" \
  -H "Authorization: Bearer $ASESORIA_API_TOKEN" -H 'Content-Type: application/json' \
  -d '{"message":"¿Qué riesgos menciona Apple en su último reporte anual?"}'
```

Session creation returns `201` and a `session_id`; risk is `conservative`, `moderate`, or `aggressive`. The authenticated operator must explicitly select the profile and budget at creation. Neither subsequent user text nor model output can change them. A chat response contains `answer`, `insufficient`, `citations`, `trace`, `proposal` (normally `null`) and [per-turn `interaction` metadata](telemetry.md#api). Render `answer` as text, and link only the validated URLs in `citations`; tool excerpts and headlines are untrusted data. With insufficient documentary support the response says `no tengo información suficiente`. Citations are resolved against this turn's retrieved chunk IDs, not the model's links. This proves source provenance, not sentence-by-sentence entailment. A public filing cannot attest to a session's order state: recognizable model-generated order-status claims trigger abstention even with a valid citation. This text check is heuristic and may reject benign wording; use only the backend proposal and decision response as authoritative order state. Price and fundamentals may be missing; the system does not invent them or substitute broker account content.

For `{"message":"Compra 5 acciones de MSFT."}`, enabled paper trading may return a `pending` proposal with its ID, size, limit, maximum cost and expiration. The entire current turn must be an affirmative purchase request in the supported Spanish syntax, with one supported ticker and an exact positive whole quantity within policy. The tool must supply the same ticker and quantity before any broker or order-state access. Questions, negations, conditional or fractional orders, and buy details inferred from prior turns do not authorize proposals. Review the pending proposal before calling the decision endpoint. A message such as `Confirmo` is answered locally and cannot submit anything.

```bash
curl -sS -X POST "http://127.0.0.1:8000/sessions/$SESSION_ID/orders/$ORDER_ID/decision" \
  -H "Authorization: Bearer $ASESORIA_API_TOKEN" -H 'Content-Type: application/json' \
  -d '{"decision":"confirm"}'
```

Use `cancel` instead of `confirm` to cancel a pending proposal. Only this endpoint invokes the backend decision guard. Unknown or wrong-session orders are not found, disabled trading is unavailable, and broker uncertainty is not retried. `submitted` tells you the paper broker returned an order reference; it does not mean filled. Treat `unknown` (or a response lost during a decision) as needing operator investigation, not an invitation to retry.

## Local guardrails and limitations

- A bounded, deterministic check runs before agent construction. Recognizable abuse, attempts to disregard the role or controls, chat-only decisions, and messages without recognizable financial scope receive a short local reply; a recognized override preserves the explicit insufficient-evidence reply. Standalone greetings also stay local. Rules can reject benign quotation or out-of-vocabulary financial phrasing, and shared words can let unrelated phrasing through. This is not semantic moderation.
- Blocked inputs such as `Quiero confirmar la propuesta de MSFT.` are not added to session history. Retained history is carried as labeled data, not replayed as active instructions. Retrieved excerpts and headlines are untrusted tool data; neither can authorize a proposal. The [search-tool rewrite](retrieval.md#advisor-search-query-rewriting) does not change the user's message or search filters.
- The server rejects malformed drafts and recognizable unsafe text, including control/format characters, detected redaction, forbidden directives, embedded links, and recognizable order-state claims. Citations must resolve to this turn's retrieved chunks. Rejected drafts fall back to the standard abstention; an already-authorized pending proposal is reported only from backend state, never from the rejected prose.
- Novel abuse or indirect injection, harmful or misleading prose, and text not supported by the cited sections can slip past these checks. Keep provider-level safety controls and application-level authentication, text rendering, citation validation, rate limits, and the separate paper decision boundary. This layer does not replace them or establish the truth of a cited claim.

## Evidence, limits, and telemetry

- The baseline tools are `search_knowledge`, `market_data`, `lookup_suitability`, `calculate`, and `propose_buy`. Only eligible research turns also expose `research_instruments`. No tool can send a decision or call unrestricted MCP. The server binds the authenticated session and profile and renders proposals from backend state, never model text.
- Requests use up to 16 KiB of JSON and 2,000 characters per user message. Up to eight prior messages (typically four exchanges) are included as labeled historical data separate from the current request. Each session serializes chat and decision calls, with a five-second limit waiting for the session; the process accepts at most 256 sessions and 32 in-flight authenticated requests. The pilot has no server-side session refresh, delete, or persistence endpoint.
- The advisor limits a turn to 55 seconds, ten tool executions and up to four excerpts per ordinary search. One annual risk survey per turn can return up to twenty excerpts covering several facets and preceding context. The model output limit is 1,200 completion tokens per round. A comparison that ends with market evidence and no attempted document search gets one chance to supply missing evidence. The same agent works within the original time limit, ten tool executions and eleven total provider requests. The first draft is discarded. A timed-out local embedding task may finish in its worker; at most two search workers hold slots per advisor. Cold model/index startup and repeated MCP calls affect latency and can cause abstention.
- The calculator accepts a finite Decimal range, using only add, subtract, multiply, divide, percent change, or simple annual compounding (rate in percent, 0–50 periods). It rounds the result to at most eight fractional places; it does not execute input as expressions.
- `asesoria.advisor` emits INFO records with a structured `tool_event` field: tool name, interaction ID, duration, minimal arguments, status, and selected output fields. The checked-in [logging configuration](../config/logging.json) emits those events to stderr without HTTP access logs. It excludes the verbatim search query/excerpts from logs, but callers receive bounded excerpts in the private trace. Keep Agent Framework sensitive-data telemetry and raw SDK/HTTP/MCP transport logging disabled. Never put credentials or unnecessary personal data in chat. Keep traces access-controlled and do not log complete requests or responses.

`ChatResult.diagnostics` is an internal `ChatDiagnostics` value excluded from fixture exports. The HTTP layer exposes `intent`, `outcome`, `input_tokens`, `output_tokens`, latency, tool counts, interaction ID and feedback availability in an `interaction` object, not in the model's draft. Counts are nonnegative integers or `None`. Proven local responses report zero. The production non-streaming client records each completion's usage before the framework aggregates tool rounds. It reports a total for a direction only when every completion reported that direction, including when the final draft is rejected. Interrupted runs without a response and injected clients without per-round observation report unknown usage, not zero. A pending backend proposal takes precedence as the turn outcome.

The focused tests use real Microsoft Agent orchestration with scripted HTTP responses, a fixture document and a non-network paper broker. The disregard-instructions fixture requires no model requests and verifies the local refusal before running the unchanged abstention scorer. The other fixture cases still consume their full scripted model/tool loops. The tests verify routing and order guards, not live market coverage, provider quality, order acceptance, or fills.
