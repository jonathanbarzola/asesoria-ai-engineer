# AsesorIA · Investment research in Spanish

Ask **“¿Qué riesgos menciona Apple en su último reporte anual?”** and inspect the filing, section, report date and retrieved passage behind the answer. AsesorIA combines a searchable collection of US and Peruvian financial documents with optional Alpaca market reads. If the evidence is insufficient, the assistant should say so rather than invent a source.

This is a single-operator engineering pilot. **Esto no constituye asesoría financiera real.** Trading is off by default. When enabled, a chat turn can create a pending proposal. The web interface has a separate, authenticated decision panel for the operator. A Paper fill remains unverified.

[Summary](EXECUTIVE_SUMMARY.md) · [Requirements](REQUIREMENTS_MATRIX.md) · [Architecture and decisions](ARCHITECTURE.md) · [Evaluation](EVALUATION_REPORT.md) · [Latency and cost](PERFORMANCE_REPORT.md) · [Security](SECURITY.md)

[Quick check](#quick-check-without-credentials) · [Real chat](#run-the-real-chat) · [Architecture](#how-a-turn-works) · [Results](#what-has-been-verified) · [Azure](#azure-deployment) · [Troubleshooting](#troubleshooting)

**[Open the Azure pilot](https://ca-asesoria.yellowsand-ca87f57b.eastus2.azurecontainerapps.io/)** · [Try the three scenarios](docs/demo.md). The shell is public. An authorized operator must connect privately with the application token, not an Alpaca or model key. This is a test link, not proof of a filled order.

**[Diagrama funcional · 16 vistas](design/asesoria-defense/diagrama-funcional.html)** · **[Arquitectura técnica · 12 diagramas interactivos](design/asesoria-defense/diagramas-arquitectura.html)** · [Presentación ejecutiva](design/asesoria-defense/01-asesoria.html) · [Preguntas y respuestas](PRESENTATION_FACTS.md)

On GitHub, choose **Download raw file** and open the HTML locally. Use **← / →** to navigate. In the architecture deck, **F** opens fullscreen, **Z** zooms and **Reproducir** starts the tour. It describes `37650d2`, including the Azure template and the [recorded Apple query](evidence/audit/reads-final.json).

The functional walkthrough uses pilot `b1679ef`: **4/6** on the controlled evaluation and **1/3** on separate live research checks. The executive deck shows earlier checkpoints. The [audit runs](EVALUATION_REPORT.md) are separate experiments. None of these results verifies a Paper fill or a deployment of this merged revision.

## Quick check without credentials

Use **Python 3.12** and [uv](https://docs.astral.sh/uv/getting-started/installation/). The first sync downloads the locked dependencies. No database server, frontend build, Azure account or broker account is required for this check.

```sh
git clone https://github.com/jonathanbarzola/asesoria-ai-engineer.git
cd asesoria-ai-engineer
uv sync --locked
uv run --locked --no-env-file python -m asesoria.evaluation --mode fixture --output-dir var/eval/fixture
```

Open `var/eval/fixture/evaluation.json` for the per-case reasoning and `evaluation.csv` in the same directory for the aggregate and case rows. Expect **six passes and zero submission attempts**. Compare with the checked-in [JSON](evidence/audit/fixture/evaluation.json) and [CSV](evidence/audit/fixture/evaluation.csv); generated proposal IDs can differ.

**This tests the wiring, not the model.** It exercises the real orchestration and policy code with scripted model calls, synthetic retrieval and a controlled market and broker. It neither starts the chat nor provides answers to it. For an interview or live demo, use the next section.

## Run the real chat

You need a model API with tool calling, the local document index and a separate application token. **Alpaca is optional** for document research. Run the commands from the repository root. Examples use Bash; in PowerShell, set process variables with `$env:NAME = 'value'` and run each command on one line.

### 1. Build the document index

The repository ships a [manifest](data/sources.json), not the downloaded corpus, embedding weights or SQLite database. Set an identifying SEC user agent with your real organization and contact before ingesting. Replace the example value below; keep contact details out of Git.

```sh
export ASESORIA_RAG_USER_AGENT='Your Organization contact@example.org'
export FASTEMBED_CACHE_PATH=var/fastembed-cache
uv run --locked --no-env-file python -m asesoria.rag ingest --manifest data/sources.json --index var/rag.sqlite3
```

The first run needs network access for public documents and model weights. The manifest covers 15 corporate disclosures, two Vanguard BND documents, four SMV/BVL documents and three investor-education sources. **“Latest” means the latest matching document in the index**, not a live search of the web.

If a publisher refuses automated access, do not index an error page. Follow the [authorized local-copy procedure](docs/retrieval.md#use-authorized-local-copies) with a complete set of files named by source ID and cached model weights. The [verified snapshot](evidence/retrieval/snapshot-smoke.json) used 21 publisher downloads and three full SEC browser copies: **24 documents, 10,535 chunks**. Publisher content can change. An unsuccessful build does not replace the previous index.

### 2. Configure one provider and the pilot token

Use a secret manager or inject values into the server process. [config/environment.example](config/environment.example) lists names and placeholders; it is not a file to fill in or commit with real values. The application does not load dotenv. The commands here use the current process environment explicitly.

| Setting | Local Azure OpenAI path |
| --- | --- |
| `ASESORIA_API_TOKEN` | Generate a long random secret with a password manager. This is the **only** credential you enter in the web UI. |
| `ASESORIA_LLM_PROVIDER` | `azure` (default). Local `ASESORIA_AZURE_AUTH=key` uses `AZURE_OPENAI_API_KEY` on the server only. |
| `AZURE_OPENAI_ENDPOINT` | HTTPS resource origin, e.g. `https://<resource>.openai.azure.com`, not a chat-completions URL. |
| `AZURE_OPENAI_DEPLOYMENT` | Your deployment name, not necessarily the underlying model name. API version defaults to `2024-10-21`. |
| `ASESORIA_LLM_JSON_MODE` | Set `true` for a deployment that supports JSON-object responses with tools, as in the verified GPT-4.1 mini pilot. |
| `ASESORIA_TELEMETRY_BACKEND` | `off` by default. Use `sqlite` to enable durable local metrics and thumbs feedback. |
| `ASESORIA_TRADE_ENABLED` | Keep `false` for research. Omit both Alpaca variables for document-only use. |

For OpenAI or a local tool-capable Ollama model, use the [provider-specific settings](docs/advisor.md#run) instead of the Azure credentials. The app does not silently switch providers or fall back to scripted answers.

To add **market reads**, supply both `ALPACA_API_KEY` and `ALPACA_SECRET_KEY` from one dedicated **Paper** account. The official `alpaca-mcp-server==2.4.1` starts via `uvx`; allow network access on a cold start. Quotes and daily bars use IEX. Always check the quote timestamp. A historical ask is neither a live execution price nor a guaranteed fill.

### 3. Start the API and connect

```sh
uv run --locked --no-env-file uvicorn asesoria.api:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log --log-config config/logging.json
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/). The greeting is local. Under **Acceso al piloto**, paste the application token without the `Bearer ` prefix, select a risk profile and USD budget, and connect. The server binds the profile at session creation. Use **Reiniciar sesión** to change it; typing a different profile in chat does not change the policy.

In a second terminal, check the public and private boundaries:

```sh
curl -i http://127.0.0.1:8000/healthz
curl -i -X POST http://127.0.0.1:8000/sessions -H 'Content-Type: application/json' -d '{}'
```

Expect `200` for health and `401` for anonymous session creation. Neither proves that inference works. A successful authenticated `POST /sessions` returns `201`; then ask a new question. See [HTTP examples and response fields](docs/advisor.md#routes).

### 4. Inspect the evidence

| Try in the chat | What to check |
| --- | --- |
| ¿Qué riesgos menciona Apple en su último reporte anual? | Open the SEC citation and compare the answer with Item 1A. Check both coverage and attribution. |
| Tengo un perfil moderado y USD 10,000. ¿Qué oportunidades ves entre MSFT, NVDA y un ETF de bonos? | Use the moderate profile and enable market reads. Check dates, separate issuer sources, ETF evidence and disclosed gaps. |
| ¿Es idóneo comprar acciones de NVDA con mi perfil conservador? | Start a conservative session. Distinguish the simulated eligibility rule from facts in the issuer filing. |
| ¿Qué tiempo hará mañana? | Expect a local refusal without model or tool usage. |

Open **Ver fragmento recuperado** to inspect the text of a cited passage. **Titulares de mercado por instrumento** shows dated headlines when available. Expand **Detalles técnicos de la interacción** for intent, outcome, latency, token counts and tool calls. Keep private identifiers collapsed while sharing your screen. A proven local turn uses zero tokens; unknown usage is not zero. With telemetry enabled, a second vote replaces the first after the server acknowledges it. See the [web guide](docs/web.md) and [live walkthrough](docs/demo.md).

## How a turn works

```mermaid
flowchart LR
    UI[Spanish web chat] -->|Bearer + session| API[FastAPI]
    API --> Policy[Local input checks]
    Policy -->|Eligible turn| Agent[Microsoft Agent Framework]
    Agent <-->|Tool calls and draft| Model[Chat model]
    Agent -->|search_knowledge| RAG[FastEmbed + SQLite]
    Agent -->|market_data| MCP[Alpaca MCP]
    Agent -->|Suitability and calculation| Rules[Server rules]
    Agent -->|Draft and tool evidence| Check[Output and citation checks]
    Check -->|Answer or abstention| UI
    API -->|Optional metrics and votes| Store[SQLite or Azure Tables]
    Agent -->|Propose only| Pending[Pending Paper terms]
    Pending -->|Display| UI
    UI -->|Separate authenticated decision| API
    API -->|Claim once and recheck on confirmation| Paper[Paper order service]
    Paper -->|Limit buy only after revalidation| MCP
    Cases[Six labeled cases] --> Evaluator[Independent evaluator CLI]
    Evaluator -->|Isolated run| Isolated[Advisor with non-submitting broker]
    Isolated -->|Hosted mode| Model
    Isolated -->|Hosted mode| RAG
    Evaluator -->|Five metrics and denominators| Exports[JSON and CSV]
```

- **One bounded agent.** [The advisor](src/asesoria/advisor.py) permits ten tool calls per turn. An ordinary search returns up to four excerpts. Once per annual risk survey the backend can expand to four additional facets and neighboring context, capped at twenty distinct excerpts. GPT-4.1 mini supports the tool and JSON contracts. We have no comparative benchmark establishing model superiority.
- **Local multilingual retrieval.** [The index](src/asesoria/rag.py) stores section-aware chunks and 384-dimensional vectors from `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`. Spanish questions can retrieve English filings without a paid embedding endpoint. The [deterministic rewrite](docs/retrieval.md#advisor-search-query-rewriting) changes search text, not the user message or metadata filters.
- **Server-owned evidence.** The server resolves citation IDs against successful searches from this turn. Without adequate evidence, the assistant can answer `no tengo información suficiente.` A valid citation proves provenance, not that every claim follows from it. Input and output checks are heuristic, not complete protection against prompt injection.
- **Separate records.** Keep the retrieval index (`var/rag.sqlite3`), Paper state (`var/paper.sqlite3`) and local metrics (`var/interaction-metrics.sqlite3`) separate. Interaction metrics exclude prompts, answers, document excerpts and broker payloads. Protect private API traces separately. [Telemetry contract](docs/telemetry.md) · [Architecture](docs/architecture.md)

### Why chat cannot place an order

With Paper execution explicitly enabled, `Compra 5 acciones de MSFT.` can request a **pending proposal**. The server checks the exact ticker and whole quantity against the current instruction and [simulated suitability rules](docs/simulated-suitability.md). Neither a quoted document, a thumbs vote nor `Confirmo` in chat can authorize submission.

The **Revisar compra en Alpaca Paper** panel shows quantity, limit, maximum cost, DAY terms, hours and expiry. Only an explicit decision posts to `/sessions/{session_id}/orders/{order_id}/decision`. The backend rechecks eligibility, market conditions, fresh pricing and exposure. To reconcile an uncertain result use **Consultar estado** (GET only). Never repeat a purchase on a timeout. Check `provider_status`, filled quantity and average price separately. See the [Paper operator guide](docs/paper-trading.md).

## What has been verified

| Check | Observed result | What it establishes |
| --- | --- | --- |
| [Controlled evaluator](evidence/audit/fixture/evaluation.json) | 6/6 passed, zero submissions | Scripted integration only. |
| [Market adapter](evidence/audit/market.json) | All three dated IEX quotes and nine daily bars each. Headlines for MSFT and NVDA only | Separate read-only MCP test. The quotes had expired for trading. |
| [Real document retrieval](evidence/retrieval/snapshot-smoke.json) | Rank-one hits for Apple Item 1A, BND prospectus and an SMV fund | Search on the indexed snapshot, not an end-to-end chat answer. |
| [Real Azure OpenAI turn](evidence/azure/apple-json-mode.json) | Four Apple Item 1A citations in 10.663 s | One authenticated response, not complete risk coverage. |
| [Azure Tables](evidence/azure/experience-table.json) | First-turn metric persisted; replacement vote read back | Persistence across the storage boundary, not durable chat sessions. |
| [Alpaca from Azure](docs/azure.md#enable-optional-alpaca-paper-market-reads) | Dated MSFT quote and ten daily bars; news unavailable | Actual market adapter access. No order was sent. |

The [original Azure run](evidence/audit/historical/evaluation.json) passed **3/6**. Two final runs with the real model and index, controlled market and a non-submitting broker passed **5/6 and 4/6**. Both runs on ten [additional questions](evidence/audit/holdout-final/run-1/evaluation.json) passed **5/10**. See the [case-by-case comparison](evidence/audit/case_status.csv), [failure analysis](EVALUATION_REPORT.md) and [separate API checks with real market access](evidence/audit/reads-final.json). An accepted citation only establishes its origin. A pending order is not a fill.

**Hosted checkpoint `4c7dd6d`: 5 of 6 passed.** The comparison cited all three instruments. Apple still missed trade risk despite 12 citations. This run used the real model and index in a separate container with a controlled market and zero submission attempts. [JSON summary](evidence/azure/evaluation-4c7dd6d.json) · [CSV metrics](evidence/azure/evaluation-4c7dd6d.csv) · [Limitations](docs/evaluation.md).

**Hosted checkpoint `ce65aa6`: 4 of 6 passed**, compared with 3 of 6 on `c08dbed`. Conservative suitability passed. Apple missed two risk themes. The comparison retrieved all three sources but returned no citations. Both runs used a real model and index with controlled market data and no order submission. See the [five metrics](evidence/azure/evaluation-ce65aa6.json), [CSV](evidence/azure/evaluation-ce65aa6.csv) and [evaluation history](docs/evaluation.md). A [more specific browser question](docs/presentation.md#when-a-comparison-omits-the-fund) is not a substitute for the original test.

### Run tests and evaluate a real model

```sh
uv lock --check
uv run --locked --no-env-file ruff check .
uv run --locked --no-env-file pytest -q
node --test tests/web/chat.test.mjs tests/web/shell.test.mjs
```

Node.js is needed only for the web tests. To evaluate your configured provider against the real index, run the following **separately**. It consumes provider quota. Both evaluation modes use controlled market and broker data and never submit orders.

```sh
uv run --locked --no-env-file python -m asesoria.evaluation --mode llm --index var/rag.sqlite3 --output-dir var/eval/llm
```

Read the failure reasons, case counts and each metric's denominator `n`. The [six cases](data/evaluation.json) measure `source_recall_at_5`, `source_mrr_at_5`, `answer_quality`, `citation_validity` and `tool_policy_compliance`. Cases with execution errors stay in the report but do not enter the averages. [Scoring rules and caveats](docs/evaluation.md#las-cinco-métricas)

## Azure deployment

The [deployment runbook](docs/azure.md) covers building the non-root Linux image with its index, deploying by digest to internal Azure Container Apps, and checking [Azure OpenAI identity](deploy/containerapp.json) and [table-scoped access](deploy/telemetry.json). The reference configuration uses managed identity, secret references, internal HTTPS, zero to one replica and disabled trading. **The last ARM inspection differed from this template.** Verify effective ingress, authentication, Paper settings and storage before starting any rehearsal. Do not use the same Paper account from separate databases.

The [base template](deploy/containerapp.json) defaults to internal ingress and disabled trading. The [public pilot](docs/azure.md) adds external HTTPS, dedicated Alpaca Paper credentials by reference, and a persistent order ledger. The app uses managed identities for Azure access and [table-scoped telemetry](deploy/telemetry.json). On December 21 the broker reads succeeded, but a stale ask prevented a proposal. No order was submitted in that check.

This version uses one bearer for one operator. Session IDs separate state, not tenants. A restart or scale-to-zero discards in-memory sessions. Do not expose this configuration as multi-user authentication.

## Troubleshooting

| Symptom | First check |
| --- | --- |
| Greeting appears but connection fails | Check the application token, not the Azure or Alpaca key. Restart the server after changing its environment and reconnect. |
| Responses lack sources | Check the index path, embedding cache and document filters. BND's summary prospectus is a `497K`, not a `10-K`. |
| A market call is unavailable | Check both Paper secret references, `uvx`, outbound access and the quote date. Missing news is not evidence that nothing happened. |
| Feedback is disabled | Enable a telemetry backend and check storage access. The chat can still respond when a metrics write fails. |
| A model call fails or takes too long | Inspect the provider's quota and status, then the tool count. More capacity cannot fix missing evidence. Never substitute a saved answer. |

For a technical discussion, start with the [defense guide](docs/presentation.md).

**Time invested** was about 75 minutes measured for the initial implementation, automation, local provider probes and deployment preparation. The subsequent corpus expansion, Azure rollout, testing and presentation were not timed separately. A separate audit started at 01:35 Lima on December 21, 2026. About 90 minutes elapsed through verification of the audit branch, including parallel tests and provider waits. Total person-hours were not recorded.
