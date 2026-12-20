# Private Azure Container Apps runbook

The pilot uses **one internal app, one private Basic registry, the existing Azure OpenAI chat deployment, and a read-only SQLite snapshot**. Docker Linux liveness and the 24-document local index were verified separately; a provisioned cloud revision is not evidence of a successful authenticated answer. Paper orders stay disabled in Azure.

## Build and verify before uploading

Use the locked Python 3.12 image with a trusted Linux Docker builder. The explicit inputs are `Dockerfile`, `.dockerignore`, `pyproject.toml`, `uv.lock`, `src/asesoria/*.py`, `config/logging.json`, the two public `data/` manifests, and optionally the finished `var/rag.sqlite3`. Do not put `.env`, raw documents, model caches, a paper database, or output containing credentials in the build context. Each runtime container uses UID 10001 and one Uvicorn worker.

```sh
docker build --build-arg INCLUDE_RAG_INDEX=1 --tag asesoria:rag .
docker run --rm -p 127.0.0.1:8000:8000 asesoria:rag
# From another terminal:
curl -fsS http://127.0.0.1:8000/healthz
```

Build the index first as described in the [retrieval guide](retrieval.md). The opt-in copies the standalone SQLite snapshot to `/opt/asesoria/index/rag.sqlite3`; without the build argument, the image is liveness-only unless separately provided a trusted index. An unauthenticated `POST /sessions` must return `401`. FastEmbed may download its public weights at first use into the writable runtime cache. Measure cold start separately from warm filtered retrieval. The evaluator's public input manifests are in `/opt/asesoria/data`; they do not include runtime credentials or broker state.

## Bind only the two Azure permissions the app needs

1. Use a dedicated resource group, a **Basic** registry with the admin account disabled, and a consumption environment with no paid logging workspace for this rehearsal. Check the [registry and build rates](https://azure.microsoft.com/pricing/details/container-registry/), [Container Apps rates](https://azure.microsoft.com/pricing/details/container-apps/), and [model rates](https://azure.microsoft.com/pricing/details/cognitive-services/openai-service/) before creating resources. At the pilot's East US 2 public list price, Basic costs USD 0.1666 per day while it exists, even when the app is idle. Local build avoids metered cloud build tasks. Managed identities do not provision a new model service.
2. Give one app-specific user-assigned identity only image-pull permission on the registry (`AcrPull` for registry RBAC or the applicable repository reader for ABAC) and `Cognitive Services OpenAI User` on the **single** pilot model resource. See [image pull identity](https://learn.microsoft.com/azure/container-apps/managed-identity-image-pull) and [Azure OpenAI RBAC](https://learn.microsoft.com/azure/foundry-classic/openai/how-to/role-based-access-control). Allow time for role propagation instead of granting broader roles when an initial call returns `403`.
3. Authenticate the Docker CLI to the approved registry using the operator's Azure sign-in, without asking Azure to expose a token; push the locally verified image to that private registry. Deploy by digest (`registry/repository@sha256:…`), not by a mutable tag. Keep the exact snapshot provenance with the recorded image digest.

## Deploy privately without copying a model key

The [ARM template](../deploy/containerapp.json) sets internal ingress, one potential replica with scale-to-zero, `ASESORIA_TRADE_ENABLED=false`, and `ENABLE_SENSITIVE_DATA=false`. It binds the managed identity and configures `ASESORIA_AZURE_AUTH=managed_identity` with the explicitly assigned identity client ID. Do **not** configure an Azure OpenAI API key, static bearer token, or Alpaca keys in this app. It generates the application bearer as an Azure `secureString` default and refers to it as an app secret; do not retrieve, print, or place it in logs. Reapplying the template without a provided secure parameter rotates that bearer.

Use `az deployment group validate` and then `az deployment group create` with `deploy/containerapp.json`, setting the environment resource ID, identity resource ID and client ID, registry server, exact image digest, Azure OpenAI resource endpoint, and deployment name. These parameters are resource locators, not secrets. The runtime supports only a public Azure OpenAI **resource origin** (`https://<resource>.openai.azure.com`) when using managed identity. Reach the app through the Container Apps environment or an operator-authorized internal management session; the template does not expose an Internet demo URL.

## Verify liveness, authorization, and actual grounding separately

- Check the new revision's image, status, ingress, scale and disabled trading setting in the Azure control plane. If you temporarily reserve one rehearsal replica for verification, return to zero minimum when finished, even if a check fails.
- From an authorized internal session, verify `/healthz` returns `200` and `POST /sessions` without a bearer returns `401`. Use a process that reads the app's secret locally to exercise the authenticated Apple prompt without printing that secret. Require a real grounded answer and Item 1A evidence; an empty or unavailable answer is not a pass.
- Run the separate evaluator in the same trusted image, with `--mode llm --cases /opt/asesoria/data/evaluation.json --sources /opt/asesoria/data/sources.json --index /opt/asesoria/index/rag.sqlite3 --output-dir /var/lib/asesoria/eval`. This uses the model and real index but controlled market and broker fixtures. It never submits an order. Keep output for the defense only if it is redacted and clearly separated from the scripted fixture.
- Rehearse the paper buy locally in an authorized dedicated paper account. Do not enable trading, share a bearer, or publish the internal app by default. After the defense, stop unused app compute and arrange explicit deletion of the private registry when it is no longer needed so its fixed daily charge stops. Azure budget alerts are not a hard spending cap.
