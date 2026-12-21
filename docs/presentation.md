# AsesorIA · Executive briefing and live walkthrough

Open the [standalone Spanish deck](../design/asesoria-defense/01-asesoria.html) in a browser after downloading it. Slides 1–9 make a six-minute case for supervised research; slide 10 is a metrics appendix. Use ←/→, Home/End, **N** for notes, **Esc** to close them and **F** for fullscreen if available. The notes appear on the **same** screen: close them before sharing. The walkthrough below is a separate demo, not a recording of those slides.

The deck uses the [Credicorp](https://grupocredicorp.com/) wordmark to identify the case and original [Microsoft Azure architecture icons](https://learn.microsoft.com/en-us/azure/architecture/icons/) in the diagrams. It is an independent proposal, not an official presentation.

Use the [public Azure pilot](https://ca-asesoria.yellowsand-ca87f57b.eastus2.azurecontainerapps.io/). Authenticate privately before sharing the screen. The server keeps eight previous messages and the original profile in process memory, not in Azure Tables. A restart loses session context. For a follow-up, ask how the risks affect revenue; check fresh citations rather than treating history as a source.

**Goal:** demonstrate grounded financial research and a controlled paper-order workflow, not investment performance. Use the [three-scenario rehearsal](demo.md) for the live sequence and show outcomes from the environment actually used.

## Eight-minute walkthrough

| Time | Demonstrate | Point to make |
| --- | --- | --- |
| 0:00–1:00 | [Architecture](architecture.md) and operating mode | The model selects tools, but the backend decides suitability and order authority. A health probe is not an end-to-end success. |
| 1:00–2:45 | “¿Qué riesgos menciona Apple en su último reporte anual?” | Open the cited filing and Item 1A. Show report period, exact chunk and disclaimer. Separate documents located on the web from content actually returned by retrieval. |
| 2:45–4:30 | “Tengo un perfil moderado y USD 10,000. ¿Qué oportunidades ves entre MSFT, NVDA y un ETF de bonos?” | Use BND for the comparison. Separate issuer fundamentals, dated prospectus/fact-sheet evidence and time-stamped Alpaca market data. Do not invent missing quotes, yields or news. |
| 4:30–6:15 | “Compra 5 acciones de MSFT.” | Show a real proposal only if all guards pass. Review the exact terms, then have the operator make a separate decision. Show the paper broker status only if observed. |
| 6:15–7:15 | [Five evaluator metrics](evaluation.md) | Compare source Recall@5, MRR@5, answer quality, citation validity and tool policy compliance. Clearly label scripted fixture **vs** hosted model evidence. |
| 7:15–8:00 | Cost, latency and production gaps | Explain the 128-token multilingual encoder, an immutable SQLite index, agent calls, controlled scaling, and what would need to change at larger scale. |

## When a comparison omits the fund

Start with the original question. If it omits the fund, disclose the gap before asking a narrower follow-up. For example:

> Compará MSFT, NVDA y el ETF de bonos BND para mi perfil moderado. Separá por activo los fundamentos, el precio con fecha, la tendencia y las noticias disponibles. Citá una fuente de cada emisor o fondo. Indicá qué datos no se pudieron verificar. Solo quiero investigar.

In the signed-in browser, the original wording yielded eight references across two issuers. The explicit version yielded three references per instrument in 14.231 seconds. All nine fragment IDs matched the index. Quotes and changes matched an earlier Alpaca IEX observation: the quotes were dated December 18, 2026, not fresh trading prices. The trend uses ten daily bars, not ten calendar days. News was unavailable. This is an observation from another turn with different context, not a scoring change, a suitability decision or a saved answer to play back. A standalone BND question also abstained, so the explicit symbol is not a guarantee.

## Decide what can be shown

- **Before support claims:** record the actual corpus document count, embedding model, snapshot digest and observed latest Apple filing/Item 1A hit. Citation provenance is not entailment: open the source and check that it supports the answer.
- **Before calling the cloud ready:** confirm provider deployment **and** an authenticated real request from the running app; a configured deployment or HTTP `200` on `/healthz` alone does not demonstrate model inference. Keep app, Alpaca, and evaluator validation separate.
- **Before filming:** check a dedicated Alpaca Paper account, sufficient simulated funds, market hours, a fresh quote, a fresh session and the correct environment. Redact session/account IDs as appropriate, auth headers, secrets and raw logs. Do not film or run a live brokerage session.
- **Market timing:** the [NYSE core session](https://www.nyse.com/trade/hours-calendars/) is 09:30–16:00 Eastern. On December 21, 2026, Eastern time and Lima time are both UTC−05:00. If the submission deadline is 09:00 Lima time and there is no previously recorded authorized order, the next regular session starts after the deadline. Do not bypass freshness or approval checks. Show the fail-closed behavior, disclose the missing real-order evidence, and rehearse during the afternoon session if permitted. The 09:00 deliverable would still be missing the requested recording of a paper order.
- **If acceptance is observed:** say “accepted” when Alpaca Paper returns a provider reference; say “filled” only when the broker status is `filled`. If the result is `unknown`, stop and reconcile without sending another order.

## Evidence to keep separate

- [Real retrieval smoke](../evidence/retrieval/snapshot-smoke.json): 24 public sources and 10,535 chunks; the top result for the Apple probe is `aapl-10k-2026:0296`, Item 1A. This ran independently of any chat model.
- [Scripted evaluator JSON](../evidence/fixture/evaluation.json) and [CSV](../evidence/fixture/evaluation.csv): these exercise the orchestration and guards, not hosted model quality.
- [Hosted Apple smoke](../evidence/azure/apple-json-mode.json): authenticated response in Spanish with four Item 1A citations, measured at 10.663 seconds. Open the cited filing and show which sections support the claims.
- [Hosted checkpoint `4c7dd6d`](../evidence/azure/evaluation-4c7dd6d.json): **5 pass / 1 fail / 0 error**. The comparison cited three instruments; Apple missed tariffs. This is not proof of completeness on live quotes and news. A separate isolated test produced a pending proposal with real model and Alpaca reads, but no submission capability. Never describe it as a fill.
- [Hosted results](evaluation.md): `c08dbed` scored **3 pass / 3 fail / 0 error** using a real model and index with controlled market and broker inputs. Three tasks still need work: Apple risk coverage, the three-instrument comparison and conservative suitability. The eight citations in a later live comparison covered only two of the three instruments, so it is not a substitute for a new evaluation.
- Historical hosted runs: initial `1/2/3`, JSON-mode `0/1/5`, paced `1/4/1` (pass/fail/error). In the paced run, Apple cited relevant sources but missed tariffs, the comparison did not retrieve the expected BND disclosure, and the provider filtered one case before it could be scored. Show the denominators alongside the scores. The proposal passed in the non-submitting simulator; it was not an Alpaca order.
- [Local model attempt](../evidence/llm-smoke/evaluation.json): timeout before tools; not the hosted provider demo.
- **Live market reads, not execution:** the December 20 UTC Alpaca MCP probe returned IEX quotes and ten daily bars each for MSFT, NVDA and BND. Quotes were from the December 18 close; news was unavailable. The probe ran outside core hours, did not establish order eligibility and did not submit anything.
- [Simulated suitability policy](simulated-suitability.md): explains illustrative limits; the code, not a chunk or the chat, enforces them.
- Real retrieval, Azure app, and paper evidence: record the observed result with the date and exact environment. Leave any item pending rather than replacing it with a fixture, mock order reference or missing metric.

Share a repository or an externally accessible trial URL only after the owner approves its scope and verifies access. The repository should contain the reproducible code, manifest, documentation and redacted evidence, not local secrets, brokerage state, raw documents, embeddings or private task tracking.
