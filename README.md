# AsesorIA | Investment advisor pilot

AsesorIA is a Spanish-language investment research and **paper-trading** pilot. It answers from public financial documents with citations, can compare evidence with Alpaca market data, and may prepare a simulated buy. Only a separate authenticated human decision can submit an order. It provides no financial advice and never uses live trading.

## Technical interview: live inference

Follow the [live interview walkthrough](docs/demo.md) using a confirmed real model API and the actual corpus. Do not present the offline fixture or a scripted browser preview as a live result.

## Offline development checks (not interview output)

From the repository root, with [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.12 available:

```sh
uv sync --locked
uv run --locked python -m asesoria.evaluation --mode fixture --output-dir var/eval/fixture
```

The fixture runs the real Microsoft Agent Framework orchestration and advisor tools against scripted model responses, synthetic retrieval evidence, and a simulated market/broker. No credentials, provider calls, or orders are needed. Review the included fixture exports: [JSON](evidence/fixture/evaluation.json) · [CSV](evidence/fixture/evaluation.csv). The command above writes a separate local copy. They cover retrieval recall and reciprocal rank at five, answer quality, citation validity, and tool-policy compliance, including per-case reasons for failures. See [evaluation](docs/evaluation.md) for definitions and limitations.

## Run the advisor locally

1. **Prepare the corpus.** The [manifest](data/sources.json) selects 24 public documents: corporate filings and reports, Vanguard fund disclosures, Peruvian market documents, and investor education. Set an identifying `ASESORIA_RAG_USER_AGENT` (organization and contact) in your shell and run:

   ```sh
   uv run --locked python -m asesoria.rag ingest --manifest data/sources.json --index var/rag.sqlite3
   ```

   If a document is not available to the automated client, supply full authorized copies named by manifest source ID (`.html` or `.pdf`) with `--source-dir PATH`. This is how the [verified 24-document, 10,535-chunk snapshot](evidence/retrieval/snapshot-smoke.json) was built. It returned Apple Item 1A, the Vanguard prospectus and the SMV fund as the top hit in their respective probes. Offline ingestion requires cached weights; see the [retrieval guide](docs/retrieval.md). Do not substitute [test fixtures](tests/) for the public corpus.

2. **Set environment variables outside chat.** Set `ASESORIA_API_TOKEN` and configure one supported tool-calling LLM provider. Use [the environment template](config/environment.example) and [the API reference](docs/advisor.md); the app does not load dotenv.

   | Purpose | Settings |
   | --- | --- |
   | API | `ASESORIA_API_TOKEN`: high-entropy bearer token; without it only liveness is available. |
   | Azure OpenAI (default) | Set `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_DEPLOYMENT`. Local key mode uses `AZURE_OPENAI_API_KEY`; the [private Azure app](docs/azure.md) instead sets `ASESORIA_AZURE_AUTH=managed_identity` and `AZURE_OPENAI_MANAGED_IDENTITY_CLIENT_ID`. API version defaults to `2024-10-21`. |
   | Explicit OpenAI or local Ollama | `ASESORIA_LLM_PROVIDER=openai` with `ASESORIA_OPENAI_MODEL` and `ASESORIA_OPENAI_API_KEY`, or `ollama` with `ASESORIA_OLLAMA_MODEL` at the host’s loopback endpoint. |
   | Storage | `ASESORIA_RAG_INDEX` (default `var/rag.sqlite3`), `ASESORIA_STATE_DB` (default `var/paper.sqlite3`); keep them separate. |
   | Alpaca (optional) | `ALPACA_API_KEY` and `ALPACA_SECRET_KEY` for a dedicated paper account; leave both unset for RAG-only access. `ASESORIA_TRADE_ENABLED=false` by default; opt in only for a local paper rehearsal. |

3. **Start FastAPI and open a session.**

   ```sh
   uv run --locked uvicorn asesoria.api:app --host 127.0.0.1 --port 8000 --no-access-log --log-config config/logging.json
   curl -fsS http://127.0.0.1:8000/healthz
   ```

   `GET /healthz` proves liveness only. Create a profile with `POST /sessions`, send a message to `POST /sessions/{session_id}/chat`, then inspect citations, the bounded tool trace and any proposal. Chat cannot submit a buy. Use the [rehearsal guide](docs/demo.md) for exact prompts and the separate confirmation request.

Run an independent model evaluation only after preparing the index and configuring the intended provider. This can consume provider quota; market data and order handling are still controlled fixtures:

```sh
uv run --locked python -m asesoria.evaluation --mode llm --index var/rag.sqlite3 --output-dir var/eval/llm
```

## Design and delivery status

- [Architecture and guardrails](docs/architecture.md) · [Research chat](docs/web.md) · [Interaction metrics](docs/telemetry.md) · [RAG](docs/retrieval.md) · [Paper-trading controls](docs/paper-trading.md) · [Simulated policy](docs/simulated-suitability.md)
- Open `/` on the running API to see the Spanish greeting. Connect with the pilot bearer to ask the model. Set `ASESORIA_TELEMETRY_BACKEND=sqlite` for a durable local feedback store, or use the scoped Azure Table configuration on the private Azure app.
- [Azure runbook](docs/azure.md) · [Three-scenario rehearsal](docs/demo.md) · [Defense guide](docs/presentation.md)
- The local Linux image passed a non-root liveness/authentication smoke (UID 10001, `/healthz` 200, unauthenticated `/sessions` 401). The deployed image also passed an offline Apple Item 1A retrieval check in Linux. The [authenticated Azure Apple smoke](evidence/azure/apple-json-mode.json) returned four Item 1A citations in 10.663 seconds with JSON mode enabled. The [independent hosted evaluation](docs/evaluation.md) still reported failures and provider errors; the Apple smoke does not replace those results. The operator verified a dedicated Alpaca Paper account read, and the direct quote/trend probe returned market data for MSFT/NVDA/BND without trading. No recorded paper trade is implied.
- A real local Ollama API returned text, but Qwen3 on CPU exceeded the advisor’s 30-second provider timeout before any tool ran. The [failed probe JSON](evidence/llm-smoke/evaluation.json) and [CSV](evidence/llm-smoke/evaluation.csv) record that limitation, not model quality.
- **Time invested:** Approximately 75 minutes of measured session wall time for the initial implementation, automated checks, local provider probes, and deployment preparation. Corpus expansion and Azure rollout were tracked separately and are not included in that measurement. Paper-order rehearsal and publication are still pending.
