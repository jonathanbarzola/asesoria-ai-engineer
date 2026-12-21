# Azure Container Apps runbook

## Public Paper pilot · December 21, 2026

The [HTTPS pilot](https://ca-asesoria.yellowsand-ca87f57b.eastus2.azurecontainerapps.io/) uses external ingress, no insecure HTTP, single revision mode, one worker and zero to one replica. The shell and health endpoint are public; unauthenticated API calls must return `401`. Retain the application token and both dedicated Paper credentials as secret references. Keep sensitive logging off.

The environment identity mounts a dedicated 1 GiB Azure Files share read/write at `/mnt/asesoria-paper`, without shared keys. The existing ledger uses `ASESORIA_STATE_DB=file:%2Fmnt%2Fasesoria-paper%2Fpaper.sqlite3?mode=rw&vfs=unix-excl`. The default SQLite lock upgrade failed on this mount. The exclusive VFS passed rollback, reopen and competing-writer checks for this pilot only. Do not remove locking, recreate a missing ledger or fall back to ephemeral storage.

Before changing the image, verify the mount, database path, integrity, unresolved-submission index and absence of pending, submitting or unknown orders. Stop on any mismatch. Preserve identities, scale, HTTPS, telemetry, references and `ASESORIA_TRADE_ENABLED=true`. Verify the active digest and traffic after rollout, then check authentication and read-only broker access. Do not use a purchase as a health probe.

## Private reference deployment

The rest of this runbook describes the internal, trading-disabled baseline. **Do not apply the base template over the public pilot:** it does not preserve the Paper overlay.

The original pilot uses **one internal app, one authenticated Basic registry, one Azure OpenAI chat deployment, and a read-only SQLite snapshot**. The updated chat also supports optional, separately scoped [Azure Table telemetry](telemetry.md). The [experience revision evidence](../evidence/azure/experience-table.json) (December 21, 2026 UTC, image `sha256:0bc36dd1b0ef52934d1204beba1b862487aabc3ef5ef55711a0e2fd66f2b5afd`) verifies, through the replica's authenticated loopback API, that the first turn after a fresh start recorded its metric and that a replaced vote was read back from Azure Tables (allowlisted fields only), plus one real cited Apple answer. That revision had no Alpaca variables. The [later market check](#enable-optional-alpaca-paper-market-reads) was separate. These checks describe previous revisions. Validate current ingress and Paper settings independently. The latest ARM inspection differed from the reference template.

The earlier hosted evidence below describes the original app. The registry is access-controlled; Basic does not imply a network-private endpoint. The [verified December 20, 2026 UTC rehearsal](../evidence/azure/apple-json-mode.json) used image `sha256:a8d600bd411dbcce38165596a777b85ae4c937a09b06fdb5252349bbf495676e`. It returned health `200`, unauthenticated `401`, session `201`, and a Spanish response with four Apple FY2026 Form 10-K Item 1A citations. End-to-end chat took 10.663 seconds for that request. The revision returned to `0..1` replicas, with private ingress and trading disabled. The separate [hosted evaluator](evaluation.md) still reported failures.

The first revision provisioned but restarted: offline Linux reproduction showed the missing SDK async transport, fixed by `azure-core[aio]`. The [first authenticated smoke](../evidence/azure/initial-smoke.json) reached the model and retrieved evidence but abstained. A [redacted draft-shape probe](../evidence/azure/draft-shape-initial.json) identified invalid JSON without capturing the model's draft. The corrected deployment opts into JSON-object mode without removing the app's schema, citation and order checks.

## Build and verify before uploading

Use the locked Python 3.12 image with a trusted Linux Docker builder. The explicit inputs are `Dockerfile`, `.dockerignore`, `pyproject.toml`, `uv.lock`, `src/asesoria/*.py`, the three allowlisted `src/asesoria/static/` assets, `config/logging.json`, the two public `data/` manifests, and optionally the finished `var/rag.sqlite3`. Do not put `.env`, raw documents, model caches, a paper database, or output containing credentials in the build context. Each runtime container uses UID 10001 and one Uvicorn worker.

```sh
docker build --build-arg INCLUDE_RAG_INDEX=1 --tag asesoria:rag .
docker run --rm -p 127.0.0.1:8000:8000 asesoria:rag
# From another terminal:
curl -fsS http://127.0.0.1:8000/healthz
```

Build the index first as described in the [retrieval guide](retrieval.md). The opt-in copies the standalone SQLite snapshot to `/opt/asesoria/index/rag.sqlite3`; without that build option or a separately provided trusted index, document searches cannot return evidence. With credentials the app can still create sessions and use policy, market and enabled Paper services. An unauthenticated `POST /sessions` must return `401`; `GET /` and its two static assets must return `200` from the installed wheel, not just from an editable checkout. FastEmbed may download its public weights at first use into the writable runtime cache. Measure cold start separately from warm filtered retrieval. The evaluator's public input manifests are in `/opt/asesoria/data`; they do not include runtime credentials or broker state.

## Bind only the Azure permissions the selected features need

1. Use a dedicated resource group, a **Basic** registry with the admin account disabled, and a consumption environment with no paid logging workspace for this rehearsal. Check the [registry and build rates](https://azure.microsoft.com/pricing/details/container-registry/), [Container Apps rates](https://azure.microsoft.com/pricing/details/container-apps/), and [model rates](https://azure.microsoft.com/pricing/details/cognitive-services/openai-service/) before creating resources. At the pilot's East US 2 public list price, Basic costs USD 0.1666 per day while it exists, even when the app is idle. Local build avoids metered cloud build tasks. Managed identities do not provision a new model service.
2. Give one app-specific user-assigned identity only image-pull permission on the registry (`AcrPull` for registry RBAC or the applicable repository reader for ABAC) and `Cognitive Services OpenAI User` on the **single** pilot model resource. See [image pull identity](https://learn.microsoft.com/azure/container-apps/managed-identity-image-pull) and [Azure OpenAI RBAC](https://learn.microsoft.com/azure/foundry-classic/openai/how-to/role-based-access-control). Allow time for role propagation instead of granting broader roles when an initial call returns `403`.
3. Authenticate the Docker CLI to the approved registry using the operator's Azure sign-in, without asking Azure to expose a token; push the locally verified image to that private registry. Deploy by digest (`registry/repository@sha256:…`), not by a mutable tag. Keep the exact snapshot provenance with the recorded image digest.

## Deploy privately without copying a model key

The [ARM template](../deploy/containerapp.json) sets internal ingress, one potential replica with scale-to-zero, `ASESORIA_TRADE_ENABLED=false`, and `ENABLE_SENSITIVE_DATA=false`. It binds the managed identity and configures `ASESORIA_AZURE_AUTH=managed_identity` with the explicitly assigned identity client ID. `ASESORIA_LLM_JSON_MODE=true` requires a model and API version that support JSON-object mode with tool calls. Do **not** configure an Azure OpenAI API key or static Azure token. The base template omits Alpaca; add market access separately by secret reference, never by putting credentials in the template. Azure generates the application bearer as a `secureString` and injects it by app secret reference. An authorized in-container probe can use the configured bearer in memory for loopback authentication; never print, export, or retrieve it through the management plane. Reapplying the template without a provided secure parameter rotates that bearer. Scaling to zero or replacing a replica drops its in-memory sessions.

Use `az deployment group validate` and then `az deployment group create` with `deploy/containerapp.json`, setting the environment resource ID, identity resource ID and client ID, registry server, exact image digest, Azure OpenAI resource endpoint, and deployment name. These parameters are resource locators, not secrets. The runtime supports only a public Azure OpenAI **resource origin** (`https://<resource>.openai.azure.com`) when using managed identity. Reach the app through the Container Apps environment or an operator-authorized internal management session; the template does not expose an Internet demo URL.

The optional [table template](../deploy/telemetry.json) uses a separate Standard LRS account, no shared keys or public blobs, and grants the app identity `Storage Table Data Contributor` only at the table scope. The app template defaults to telemetry off unless `telemetryStorageAccount` is supplied. Validate the template before provisioning, keep the existing bearer on an app update, and check the actual write/readback separately. Test with a harmless local refusal and a replacement vote; only allowlisted metrics should be present in one entity. A template-only `Succeeded` is not a data-plane result.

## Enable optional Alpaca Paper market reads

Start with the working private deployment. Confirm the selected subscription, app, pinned image, internal HTTPS ingress, `0..1` replicas and `ASESORIA_TRADE_ENABLED=false` before changing it. In **Container App → Secrets**, the owner creates two **Container Apps secrets** from the same dedicated **Paper** account: `alpaca-api-key` (API key ID) and `alpaca-secret-key` (secret key). Never put the values in shell history, source control or logs.

With `SUBSCRIPTION`, `GROUP` and `APP` set to the verified target, add just these references. `--set-env-vars` retains the other settings.

```sh
az containerapp update --subscription "$SUBSCRIPTION" --resource-group "$GROUP" --name "$APP" \
  --set-env-vars ALPACA_API_KEY=secretref:alpaca-api-key ALPACA_SECRET_KEY=secretref:alpaca-secret-key \
  --query '{state:properties.provisioningState,latest:properties.latestRevisionName,ready:properties.latestReadyRevisionName}'
```

- Wait for the new revision to be ready and healthy. `Succeeded` can precede the traffic switch. A cold replica needs outbound access for `uvx` to start `alpaca-mcp-server==2.4.1` and for market data.
- Check that both variables use `secretRef`, not literal values. Recheck the image, identity, telemetry, ingress, scale and trading flag. The application must not create a trading service. This is an application restriction, **not** a claim about broker key permissions.
- From inside the revision, check health and anonymous rejection, then use the configured market adapter for a dated IEX quote and daily bars. Do not call account or order tools. Check the references again after a template redeploy or secret rotation; the base template does not manage this optional binding.

**December 21, 2026 UTC check:** the deployed service returned `200` for health and `401` for anonymous session creation. A separate process in that replica started the real application, confirmed trading was absent, and read an MSFT quote dated December 18 plus ten daily bars. News was unavailable. This was neither a fresh trading quote nor a model-generated chat test.

## Verify liveness, authorization, and actual grounding separately

- Check the new revision's image, status, ingress, scale and disabled trading setting in the Azure control plane. If you temporarily reserve one rehearsal replica for verification, return to zero minimum when finished, even if a check fails.
- From an authorized internal session, verify `/healthz` returns `200` and `POST /sessions` without a bearer returns `401`. Use a process that reads the app's secret locally to exercise the authenticated Apple prompt without printing that secret. Require a real grounded answer and Item 1A evidence; an empty or unavailable answer is not a pass.
- Run the separate evaluator in the same trusted image, with `--mode llm --cases /opt/asesoria/data/evaluation.json --sources /opt/asesoria/data/sources.json --index /opt/asesoria/index/rag.sqlite3 --output-dir /var/lib/asesoria/eval`. This uses the model and real index but controlled market and broker fixtures. It never submits an order. Keep output for the defense only if it is redacted and clearly separated from the scripted fixture.
- Rehearse the paper buy locally in an authorized dedicated paper account. Do not enable trading, share a bearer, or publish the internal app by default.
- Before creating paid resources, set a rehearsal end time, assign a cleanup owner, and configure a resource-group budget alert if the subscription supports it. Budget alerts lag and are not a hard spending cap. Watch actual model and compute use in Cost Management. Estimate the rehearsal separately from indefinite hosting: at East US 2 list rates, a continuously active 1 vCPU/2 GiB replica is about USD 0.108/hour before free grants, model tokens and other usage. Scale back to zero minimum after testing, and delete the private registry once it is no longer needed to stop its fixed charge.
