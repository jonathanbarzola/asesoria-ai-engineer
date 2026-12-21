# AsesorIA web design

An independent Spanish-language **investment research desk**, not a broker console. The locally installed Impeccable guidance, [product brief](PRODUCT.md), and [selected handoff](design/asesoria-research/01-evidence-desk.html) informed the layout. The optional Impeccable binary was not run after a checksum refusal. The runtime implementation is the [same-origin chat](docs/web.md), not the mockup.

## Direction

- Use black `#000000` for the masthead and main ink, off-white `#FAF7F3` for the canvas, and fuchsia `#E93CAC` sparingly for primary actions and a small abstract mark. No corporate logo, stock photography, or claim of affiliation. Black on fuchsia is roughly 5.7:1; the darker accent is used for small link text and focus rings.
- The [full-screen conversation](design/asesoria-chat/01-conversacion.html) supersedes the two-column desk. Start with the Spanish greeting, centered composer, four capability shortcuts and three scenario prompts. All suggestions fill and focus an editable draft without sending. The header holds the access panel. In conversation, keep the composer at the bottom and the seven prompts available through **Sugerencias**.
- Separate user turn, answer, primary sources and feedback. Put per-turn intent, usage, latency and tool count behind **Detalles técnicos**. Never turn an unavailable count into a zero. Vote selection changes only after acknowledgement.
- Use visible focus, labeled controls, status announcements and an accessible send arrow. Compact screens keep one reading column and two shortcut columns. Only the authenticated, session-bound Paper controls can confirm or cancel an eligible proposal.

## Verification scope

- Production HTML/CSS rendered at desktop width, and the same shell and stylesheet checked in 320- and 360-CSS-pixel browser frames. The narrow front has one column with no horizontal overflow. This is a layout check, not a test on a physical phone.
- The local FastAPI preview exercised real auth, a cited answer through an SDK script, vote replacement/retry with isolated SQLite, and an out-of-scope reply with zero model tokens and tool calls. Scripted citation and model counts do not prove hosted output. Tab focus reached the submit control; keyboard-only activation and a physical-device screen-reader audit were not verified. The Linux image separately exercises the packaged assets and routes. See [telemetry](docs/telemetry.md) for the difference between local measurements and the private Azure data plane.
