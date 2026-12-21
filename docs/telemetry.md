# Interaction metrics and feedback

AsesorIA records one operational row for each completed authenticated chat turn when the selected store accepts it. A vote replaces the rating for that row; it does not create another interaction. The independent [quality evaluator](evaluation.md) still measures its five labeled metrics. Thumbs and traffic counters are production signals, not substitutes for evaluator scores or citation review.

| Signal | What it helps investigate |
| --- | --- |
| Detected intent and outcome | Off-topic, abuse/override refusals, eligible proposals, abstention and provider errors. Intent is a bounded heuristic, not ground truth. |
| Input and output tokens | Model usage and cost trends. A local response that never reached the provider has `0`; a missing round or direction makes the affected total unknown. SQLite JSON uses `null`; Azure omits unknown token properties. |
| Advisor latency and tool calls/errors | Slower or degraded turns. Advisor milliseconds exclude the metrics-storage write; tool counters count recorded events, not model calls. |
| Citation count | Discover turns that answered without sources or abstained. The count does not measure entailment. |
| Up/down feedback | One latest rating per turn. Report rating counts and their denominator, not thumbs as accuracy. |

No question, answer, excerpt, raw trace, profile/budget, IP, operator identity, model credential or brokerage payload goes to this store. The UTC timestamp, interaction UUID and server-generated pseudonymous session partition are retained with those fields. Sessions and chat history are process-local, separate from metrics, the immutable RAG index and Paper order state. Scale-to-zero can end sessions; stored metrics survive, but an expired session can no longer rate a turn.

## API

Open [the research chat](web.md), or use authenticated `POST /sessions/{id}/chat` to receive `interaction` metadata on the existing chat envelope. Submit `PUT /sessions/{id}/interactions/{interaction_id}/feedback` with exactly `{"vote":"up"}` or `{"vote":"down"}`. Acknowledgment returns that vote. An interaction missing in the named session returns `404`; blocked writes or a disabled store return `503`. Missing/invalid bearer returns `401` before payload parsing. A storage outage does not stop research, cannot place an order, and never gets a false success acknowledgment.

## Select a store

- `off` (default): no durable writes; model diagnostics remain visible and voting is unavailable.
- `sqlite`: set `ASESORIA_TELEMETRY_BACKEND=sqlite`; `ASESORIA_TELEMETRY_DB` defaults to `var/interaction-metrics.sqlite3`. Keep it separate from the RAG index and Paper database, and out of Git. For a non-root container use a writable volume and path.
- `azure_table`: Azure Table Storage is a partition-key/row-key service with flexible entity properties, suitable for pilot volume and closer to DynamoDB's access pattern than a log stream. It does not have SQL indexes or automatic per-row TTL. Avoid provisioned database throughput for this workload. Use a separate Standard LRS storage account and one table; scope the app identity's `Storage Table Data Contributor` to that table only. The adapter creates a single entity and merges only its vote, with no retries or account-wide key fallback. Startup waits up to 5 s for the identity's storage token and logs `interaction_metrics_warmup_unavailable` if it cannot get one, without failing startup: in the pilot a cold token took about 2.7 s, longer than the 0.8 s metrics deadline, so the first turn after a scale-from-zero start otherwise lost its metric and vote. The regional Azure Storage endpoint is authenticated, not a network-private endpoint.

## Private Azure setup

[deploy/telemetry.json](../deploy/telemetry.json) provisions the account, table and table-level assignment when the operator explicitly deploys it: `storageAccountName`, `tableName` (default `AsesoriaInteractions`), and the managed identity's **principal** ID. The app needs the same identity's **client** ID, the account and table names, and `ASESORIA_TELEMETRY_BACKEND=azure_table`. The [app template](../deploy/containerapp.json) opts in only when `telemetryStorageAccount` is supplied. For an existing app, update those environment variables without rotating its bearer, changing private ingress, increasing replica limits or enabling trading. Do not publish either application or stored telemetry.

Before a cloud run, verify allocation and current spend. [Table pricing](https://azure.microsoft.com/en-us/pricing/details/storage/tables/) is usage based, not a hard cap. Retain metrics only for the pilot and have the operator remove the table/account when no longer needed; no background deletion is configured. Azure SDK/ARM tests are offline unless a separate observed deployment/readback is recorded.
