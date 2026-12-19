# Container and Azure Container Apps runbook

**Status:** prepared for review, not deployed. The Docker build was not run here (no Linux Docker engine); Azure CLI was unavailable and no Azure resources were touched. The recommended Azure mode is a document-only, non-trading demo. Rehearse paper orders on a local single-worker process with persistent order state instead.

## Choose a container build

The root `Dockerfile` uses Python 3.12 slim and uv `0.11.23`. It installs the package from the lock without the development group, then runs one unprivileged Uvicorn worker on port `8000` with no reload or access logs. Use Docker with BuildKit and a trusted Linux builder; the build pulls base images and locked dependencies. No build secrets are required.

From the repository root, a **liveness-only smoke test**:

```sh
docker build --tag asesoria:smoke .
docker run --rm -p 127.0.0.1:8000:8000 asesoria:smoke
# From another terminal:
curl -fsS http://127.0.0.1:8000/healthz
```

Expected: `{"status":"ok"}`. This image has no index; it is not a full-service demo. Without a bearer token the app only serves liveness; even if a provider and token are configured, RAG abstains without documentary evidence.

For the document demo, first build and validate a trusted `var/rag.sqlite3` locally as in the [README](../README.md). Close the ingest process before building; provide the finished standalone database, not a live database or a test fixture:

```sh
docker build --build-arg INCLUDE_RAG_INDEX=1 --tag asesoria:rag .
```

The opt-in build copies only that index into the image, at `/opt/asesoria/index/rag.sqlite3`; missing or empty input fails the build. The root context allowlist permits that file if present, even in a smoke build, so use a trusted builder; build from a checkout without the index for a context that must not transfer it. Raw filings, SQLite state/sidecars, ordinary caches, test data and environment files are excluded. The index stays read-only at runtime. FastEmbed may download model weights on first use and writes to `/var/cache/asesoria/fastembed`; preflight that egress and budget for the cold start. The image also supplies `uvx` and a writable `UV_CACHE_DIR` at `/var/cache/asesoria/uv` for the [pinned Alpaca MCP server](paper-trading.md) in operator-controlled environments. Do not install or configure that server for the Azure RAG-only demo.

## Owner-operated Azure setup

1. **Check costs and access first.** Confirm the trial subscription can use [Container Apps](https://learn.microsoft.com/azure/container-apps/overview) and has capacity in the chosen region. Check Azure OpenAI model/deployment availability and quota separately; the app and model need not share a region, but latency and data routing matter. Review [Container Apps pricing](https://azure.microsoft.com/pricing/details/container-apps/), registry and model costs, and log ingestion. A trial is not a guarantee of free resources. Set a budget and deletion date before creating anything.
2. **Prepare the image.** Use one existing owner-controlled registry if possible; a new [Azure Container Registry](https://learn.microsoft.com/azure/container-registry/container-registry-intro) is optional and can incur charges. Once authorized, publish only the verified RAG image to that registry and use an immutable digest. Configure private image pulls with a managed identity and repository/pull permissions as described in [Azure's image-pull guide](https://learn.microsoft.com/azure/container-apps/managed-identity-image-pull). Do not embed registry or application credentials in the image.
3. **Create the app.** Use the Azure portal [Container Apps quickstart](https://learn.microsoft.com/azure/container-apps/quickstart-portal) to select the owner’s subscription, resource group, environment, and image. Set one active revision and min/max replicas both to `1` for the rehearsal. One warm replica costs more than scale-to-zero but avoids intentional idle resets. Start with resources that accommodate ONNX; check memory and startup latency with a real document query before sharing. This leaves sessions ephemeral, and a restart or new revision discards the in-memory session history. The design does not use durable Azure order state.
4. **Configure the RAG-only environment.** Use [secret references](https://learn.microsoft.com/azure/container-apps/manage-secrets) for `ASESORIA_API_TOKEN` and the selected LLM key (e.g. `AZURE_OPENAI_API_KEY`); set provider, deployment and endpoint as ordinary variables using [the template](../config/environment.example). Use a hosted tool-calling provider; the Ollama loopback address does not point to your laptop from a container. Keep `ASESORIA_TRADE_ENABLED=false` and `ENABLE_SENSITIVE_DATA=false`. Set neither Alpaca credential. Do not copy local paper state, attach an order-state volume, or load the ingest identity in this read-only demo.
5. **Control ingress and check the revision.** Prefer internal ingress if the reviewers have authorized network access; otherwise use time-limited external HTTPS ingress, disable insecure HTTP and restrict source IPs where feasible. Set the HTTP target port to `8000` and use `GET /healthz` as an HTTP probe, allowing startup time. Verify health, a private request without a token returning `401`, and a fresh session whose Apple response cites the pinned report. Do not put bearer tokens or chat content in portal or proxy logs. A healthy probe proves neither provider nor retrieval readiness; a successful chat does not verify Alpaca.
6. **Close the rehearsal.** Disable access afterwards, rotate shared tokens, and remove only resources the owner created for the demo when no longer needed. Confirm charges stopped; leaving a registry, log workspace, or model deployment behind may still incur costs.

Keep the full paper-trading flow local: configure the dedicated paper credentials, the writable persistent SQLite path and explicit trading opt-in according to [paper trading](paper-trading.md), then run the [rehearsal](demo.md).
