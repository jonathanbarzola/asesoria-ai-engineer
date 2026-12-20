# Architecture

This single-operator FastAPI pilot uses Microsoft Agent Framework to decide which *read* tools to call, what to cite, and whether to request a proposed purchase. Python code, not the model, enforces the policy and owns the order decision.

```mermaid
flowchart LR
    operator["Operator"] -->|"Bearer: session or chat"| api["FastAPI · bearer authentication"]
    operator -->|"Bearer: explicit confirm or cancel"| api
    api -->|"Chat + server-bound profile and history"| advisor["Advisor · Microsoft Agent Framework"]
    api -->|"Decision only"| decision["Paper decision · recheck and claim once"]
    advisor <-->|"Bounded turns and tool calls"| llm["Tool-calling LLM API"]

    advisor --> search["search_knowledge"]
    advisor --> market["market_data"]
    advisor --> suitability["lookup_suitability"]
    advisor --> calc["calculate"]
    advisor --> propose["propose_buy"]

    search --> rag[("SQLite RAG · metadata and vectors")]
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

The private Container App pulls the digest-pinned image from an authenticated Basic registry. The image contains the read-only SQLite snapshot, and FastEmbed runs inside the replica for query embeddings. A scoped managed identity reads the image and calls the configured Azure OpenAI deployment; an unrelated application bearer protects the FastAPI routes. The cloud image does **not** run Alpaca or enable orders. The MCP and paper decision edges in the diagram apply to the separate local rehearsal. The Azure revision scales to zero, which discards its in-memory chat sessions.

## Controls and trade-offs

- **Constrain agency.** The model sees five typed function tools, not the discovered MCP tools or HTTP decision route. The proposal contains the ticker, quantity, USD limit, maximum cost and expiry; confirmation claims it once, rechecks current evidence, and does not retry uncertain submissions. The API binds the profile independently of chat. Session IDs separate state but are not user identities; one bearer token grants operator-level access.
- **Ground facts.** Public document sections are chunked within the embedding token budget, with modest overlap. Retrieval filters metadata in SQL, then ranks normalized multilingual vectors by exact cosine. It abstains when evidence is inadequate; citations are checked against retrieved chunk IDs, not model-written URLs. This checks provenance, not entailment. Market prices, trend and news can be missing; available filing excerpts are the source for document-backed fundamentals, not a substitute for current metrics.
- **Observe safely.** Private responses include a bounded tool trace; capture selected structured tool fields only. Documents and headlines are untrusted input. Keep raw transport, access and sensitive-data logs off, and never record credentials or real customer data. The separate evaluator measures retrieved-source ranking, answer and citation checks, and tool-policy compliance without the live order path.
- **Latency, cost and quality.** A small pinned corpus makes exact search simple but its cost grows with the filtered chunk count. Cold embedding initialization, model round trips and MCP requests dominate perceived latency; measure first and warm turns separately. The small history and excerpt caps, ten tool calls and 55-second turn budget bound work but can leave complex questions unanswered. Measure per-tool latency, LLM usage, citation support and abstentions before tuning thresholds or expanding the corpus; fixture scores are not production accuracy or latency. Use a durable, authenticated multi-user design and order reconciliation before scaling beyond this pilot.

See [API contract](advisor.md), [retrieval](retrieval.md), [paper policy](paper-trading.md) and [evaluation](evaluation.md).
