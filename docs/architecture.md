# Arquitectura

Consulta [la arquitectura, las secuencias y los ADR de la versión local](../ARCHITECTURE.md) y [la guía de despliegue](azure.md).

This is a **single-agent, bounded tool-calling loop** in Microsoft Agent Framework. The model requests typed tools and drafts an answer; Python owns input/output policy, citations and Paper order authority. There is no supervisor, autonomous planner, second rewrite LLM, or multi-agent delegation in the product. The independent evaluator is a separate client, not a second decision-making agent.

```mermaid
flowchart LR
    operator["Operator"] -->|"Open greeting; connect explicitly"| web["AsesorIA · same-origin research chat"]
    web -->|"Bearer: session, chat, vote"| api["FastAPI · bearer authentication"]
    operator -->|"Bearer: separate confirm or cancel"| api
    api -->|"Persist allowlisted counters and votes"| metrics[("SQLite or Azure Tables")]
    api -->|"Chat and server-bound profile"| policy["Local input policy"]
    policy -->|"Admit allowed turns only"| advisor["Advisor · Microsoft Agent Framework"]
    advisor -->|"Strict draft with retrieved citation IDs"| output["Output validation"]
    output -->|"Answer, abstention or pending proposal"| api
    api -->|"Decision only"| decision["Paper decision · recheck and claim once"]
    advisor <-->|"Bounded turns and tool calls"| llm["Tool-calling LLM API"]

    advisor --> search["search_knowledge"]
    advisor --> market["market_data"]
    advisor --> suitability["lookup_suitability"]
    advisor --> calc["calculate"]
    advisor --> propose["propose_buy"]
    advisor -->|"Eligible turns only"| research["research_instruments"]
    research --> search
    research --> market
    research --> suitability

    search -->|"Rewrite narrow terms and keep filters"| rag[("SQLite RAG · metadata and vectors")]
    market -->|"Projected reads"| mcp["Official Alpaca MCP · bounded stdio adapter"]
    propose -->|"Validate and create pending proposal"| orders[("SQLite order state")]
    propose -->|"Account and quote reads only"| mcp
    decision --> orders
    decision -->|"Recheck, then permitted paper buy"| mcp
    mcp --> alpaca["Alpaca data and paper APIs"]

    cases["Labeled cases"] --> evaluator["Independent evaluator CLI"]
    evaluator --> evalAdvisor["Separate Advisor instance · fixture or configured LLM"]
    evalAdvisor --> evalRag["Synthetic evidence or local RAG index"]
    evalAdvisor --> evalMarket["Controlled market and proposal-only fake broker"]
    evaluator --> reports["JSON and CSV"]
```

## Azure rehearsal boundary

The public HTTPS pilot pulls a digest-pinned image from an authenticated Basic registry. FastEmbed searches the bundled read-only index. Managed identity grants access to Azure resources. A separate bearer protects sessions, chat, votes and decisions. The [Azure runbook](azure.md) distinguishes this environment from the internal, trading-disabled template.

Two secret references connect the official MCP server to a dedicated Paper account. One worker in at most one replica writes the order ledger on Azure Files. Scaling to zero discards chat sessions but not the ledger or Azure Table metrics. A pending proposal is session-bound; a new session cannot approve an old proposal. An unresolved submission must be reconciled before any further submission.

## Controls and trade-offs

- **Constrain agency.** The model sees five base tools plus `research_instruments` on eligible turns. It cannot access raw MCP tools or the HTTP decision route. A separate decision claims the proposal once, rechecks its terms and never retries an uncertain submission. The API binds the profile independently of chat. Session IDs separate state but are not user identities; one bearer token grants operator-level access.
- **Ground facts.** Public document sections are chunked within the embedding token budget, with modest overlap. Retrieval filters metadata in SQL, then ranks normalized multilingual vectors by exact cosine. It abstains when evidence is inadequate; citations are checked against retrieved chunk IDs, not model-written URLs. This checks provenance, not entailment. Market prices, trend and news can be missing; available filing excerpts are the source for document-backed fundamentals, not a substitute for current metrics.
- **Observe safely.** Private responses include a bounded tool trace; capture selected structured tool fields only. Documents and headlines are untrusted input. Keep raw transport, access and sensitive-data logs off, and never record credentials or real customer data. The separate evaluator measures retrieved-source ranking, answer and citation checks, and tool-policy compliance without the live order path.
- **Latency, cost and quality.** A small pinned corpus makes exact search simple but its cost grows with the filtered chunk count. Cold embedding initialization, model round trips and MCP requests dominate perceived latency; measure first and warm turns separately. The small history and excerpt caps, ten tool calls and 55-second turn budget bound work but can leave complex questions unanswered. Measure per-tool latency, LLM usage, citation support and abstentions before tuning thresholds or expanding the corpus; fixture scores are not production accuracy or latency. Use a durable, authenticated multi-user design and order reconciliation before scaling beyond this pilot.

## Why these boundaries matter

- A single tool-calling agent keeps the trace inspectable. The deterministic evaluator is independent, not an LLM supervisor. Concept matching can miss paraphrases and negation; human review is still necessary.
- Local embeddings and SQLite avoid a hosted vector service for this corpus. Short chunks respect the encoder limit. [Facet searches](retrieval.md) trade additional input tokens for broader retrieval. Ingestion should run separately from the serving process.
- The MCP allowlist and narrow Python adapter both constrain access. A market order or a model-callable submit tool would bypass the operator’s review of price and cost. Filings require citations; simulated suitability comes from server policy, not a document.
- Use [benchmark.py](../experiments/benchmark.py) for repeated runs, per-case timings and token counts and [compare.py](../experiments/compare.py) for matched evaluation sets. These supersede the historical shell runner. Count errors separately. When pooling unequal repetitions, average applicable observations within each case before averaging cases so frequently repeated cases do not dominate.
- Size capacity using the [measured token distribution](../PERFORMANCE_REPORT.md), not only average latency. A single comparison can exceed one minute of a 20,000 TPM allocation. Prompt caching is a possible optimization, not a measured saving.

See [API contract](advisor.md), [retrieval](retrieval.md), [web chat](web.md), [telemetry](telemetry.md), [paper policy](paper-trading.md) and [evaluation](evaluation.md).
