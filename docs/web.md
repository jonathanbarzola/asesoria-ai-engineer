# AsesorIA research chat

Open `/` on the running [local API](../README.md) for the Spanish research desk. The greeting and suggested questions are public; selecting a question fills the composer without sending it. The only additional UI resources are `/assets/chat.css` and `/assets/chat.js`. This is an independent technical pilot, not a Credicorp product or financial advice.

## Connect and ask

1. Open **Acceso al piloto** and enter the configured pilot API bearer. Do not put it in the chat, in a URL, or on a shared screen.
2. Choose a risk profile and USD budget before connecting. The default is an example: moderate, USD 10,000. The server binds the profile to the session, regardless of what a chat message says. To change it, use **Reiniciar sesión**, then connect with the new profile.
3. Use **Consultar** to send a question. Try the [original research questions](demo.md):
   - ¿Qué riesgos menciona Apple en su último reporte anual?
   - Tengo un perfil moderado y USD 10,000. ¿Qué oportunidades ves entre MSFT, NVDA y un ETF de bonos?

An unsuccessful request leaves the draft available. After an unauthorized or missing/expired session error, connect again and submit the draft only if you still want to send it. The browser does not retry automatically; a missing reply does not prove the server never received the request. Reset clears the local transcript, draft, and connection; it does not revoke the bearer or delete server-side records.

## Read sources and rate the answer

A response shows source titles, sections, report dates and source/fragment IDs. Open **Ver fragmento recuperado** to inspect a passage matched to both its source and chunk in this turn. Long reference lists are collapsed. **Titulares de mercado por instrumento** shows the external sample and missing coverage. The page renders excerpts and headlines as plain text. Only credential-free HTTPS citations are clickable. Expand the technical details for tool outcomes in completion order and duration. Keep the nested interaction and order identifiers closed during screen sharing. They remain in the authenticated response and DOM. This display choice does not provide access control.

When Paper is enabled, a pending proposal has a separate decision panel. Review the quantity, limit, maximum cost, DAY duration, trading hours and expiry before choosing. Only an explicit click can post this decision. Chat text and votes cannot authorize it. Buttons lock on the first decision. After an uncertain result use **Consultar estado** for a read-only update. Keep the session open and follow the [operator procedure](paper-trading.md).

Use the thumbs below an actual answer to vote. The selection changes only after server acknowledgment. You can replace the vote, or retry a failed save; the last acknowledged choice stays selected until a replacement is acknowledged. A disabled vote means that answer cannot accept feedback. **Detalles técnicos de la interacción** shows detected intent, outcome, input/output tokens, latency and tool calls; zero is distinguished from unavailable data.

## Browser boundary and verification

The connection form clears the password field as soon as it is read. The browser code holds the bearer only in memory and sends it in the `Authorization` header on explicit same-origin API calls, without cookies or redirect following. It does not persist the credential. Chat and metadata are rendered as literal text, not HTML. For access beyond loopback, serve the pilot only over HTTPS. Keep the shell on a restrictive CSP such as `default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'`.

The server sends the shell with the restrictive CSP above and accepts bearer authentication on data routes only. For local persistence set `ASESORIA_TELEMETRY_BACKEND=sqlite` and keep `ASESORIA_TELEMETRY_DB` separate from the index and Paper order database. If telemetry is off or a write fails, the answer still appears, but voting for that turn is unavailable.

`node --test tests/web/*.test.mjs` exercises the shipped assets with local DOM and transport stubs. `tests/test_experience.py` covers routing, authenticated feedback and local persistence. A real loopback preview exercised the session, cited fixture answer, vote replacement/retry and local refusal. The same HTML and CSS rendered at 320 and 360 CSS pixels without horizontal overflow. These checks do not establish hosted model quality or real order execution. See [the design notes](../DESIGN.md) and [the metrics contract](telemetry.md).
