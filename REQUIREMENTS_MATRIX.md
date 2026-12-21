# Trazabilidad del reto de Credicorp Capital

**Veredicto de entrega.** No está acreditado el cumplimiento absoluto. El riesgo más importante es la ausencia de una orden realmente ejecutada en Alpaca Paper en una demo accesible. El código de confirmación, la prueba de un doble y una referencia de envío no acreditan una ejecución.

La fuente es el enunciado *AsesorIA – Reto Técnico AI Engineer* entregado por el candidato. Agrupé exigencias repetidas y separé alcance de entregables. Es una interpretación propia. **C** indica implementado con evidencia proporcional al requisito. **P** significa parcial o pendiente de prueba externa y vale cero en el porcentaje estricto. **F** indica que falta el entregable. Una prueba con dobles basta para un contrato local y no acredita resultados de un proveedor. Las referencias a módulos son relativas a [src/asesoria](src/asesoria), las de pruebas a [tests](tests). Los nombres de prueba omiten el prefijo `test_`.

| # | Exigencia original agrupada | Estado | Archivo y responsable | Evidencia y prueba automatizada | Brecha y prioridad |
| --- | --- | :---: | --- | --- | --- |
| 1 | Backend Python | C | api.py · create_app | [Validación](evidence/audit/engineering.json), test_api · authentication_fails_closed_and_health_remains_public | Mantener Python 3.12 · P1 |
| 2 | Microsoft Agent Framework | C | advisor.py · Advisor.chat, Agent.run y @tool | test_advisor · agent_routes_tools_and_resolves_only_backend_citation, [corridas](EVALUATION_REPORT.md) | Reprobar cambios del SDK · P1 |
| 3 | LLM por API, local o nube | C | advisor.py · build_chat_client | Azure OpenAI con consumo observado. test_advisor · provider_routing_never_sends_inherited_credentials | La alternativa local no está certificada · P2 |
| 4 | Base vectorial de documentos financieros | C | rag.py · RagIndex.search | [Inventario](evidence/retrieval/corpus-audit.json), test_rag · ingest_search_cite_latest_annual_and_abstain | El índice no está en Git · P0 |
| 5 | Ingesta, segmentación y embeddings justificados | C | rag.py · _ingest, _sections, _chunks, LocalEmbedder | Reconstrucción local de 24 fuentes y 10 535 fragmentos. [Método](docs/retrieval.md) y test_rag | Se pierde formato de tablas · P1 |
| 6 | Servidor MCP público, Alpaca obligatorio para Paper | C | alpaca.py · AlpacaMCP.__init__ | [Lectura real](evidence/audit/market.json), test_alpaca · cached_official_mcp_discovery_only | El envío se juzga en 11 · P0 |
| 7 | Conexión MCP usando herramientas del framework | C | alpaca.py · _PaperStdioTool, _call | Descubrimiento stdio real y llamadas desde el adaptador. test_alpaca · pinned_stdio_and_explicit_paper_credentials | Método interno del SDK y aviso de ping · P1 |
| 8 | Restringir herramientas MCP | C | alpaca.py · listas permitidas y _call | 3 lecturas o 9 funciones. test_alpaca · unavailable_evidence_is_safe_and_dispatch_denies_other_tools | Las claves pueden tener privilegios mayores · P1 |
| 9 | Tool local RAG y respuesta con citas de fuente | C | advisor.py · search_knowledge y _Draft | test_advisor · unavailable_and_fabricated_sources_abstain y [respuesta](evidence/azure/apple-json-mode.json) | Cita válida no prueba respaldo de cada frase · P1 |
| 10 | Oportunidades con precio, tendencia, noticias, fundamentales y perfil | P | advisor.py · market_data, search_knowledge, lookup_suitability | [Pruebas](EVALUATION_REPORT.md), test_alpaca · market_normalizes_known_fields_and_ignores_untrusted_payload | Cobertura irregular, datos antiguos y BND sin titulares en lectura MCP. Sin normalización contable · P0 |
| 11 | Ejecutar compra mediante Alpaca Paper | P | trading.py · decide y reconcile, alpaca.py · submit_buy | test_trading · uncertain_submit_is_durable_and_never_retried, test_alpaca · broker_shapes_and_limit_buy_parameters | Solo pruebas de contrato. Falta recibo real con cantidad y precio de ejecución · P0 |
| 12 | Confirmación explícita previa al envío | C | api.py · decide, trading.py · decide, static/chat.js · orderDecision | test_trading · explicit_approval_is_session_bound_durable_and_single_winner y [pruebas DOM](tests/web/chat.test.mjs) | Un bearer compartido no prueba identidad individual · P0 |
| 13 | Calculadora financiera local | C | advisor.py · calculate, _arithmetic | test_advisor · arithmetic_and_tool_errors_fail_closed_without_provider_details y prueba de enrutamiento | Validar pertinencia de la fórmula elegida · P1 |
| 14 | Perfil e idoneidad local | C | trading.py · Profile, suitability y _verify | test_trading · profile_and_demo_suitability, test_advisor · policy_excludes_contradictory_cited_prose | Política ficticia, sin KYC · P1 |
| 15 | Evaluador independiente del flujo del usuario | C | evaluation.py · evaluate, _observe_advisor | test_evaluation · fixture_cli_runs_actual_advisor_with_pending_only_proposal | Independiente en ejecución, acoplado al esquema del asesor · P1 |
| 16 | Contexto de sesión y perfil | C | api.py · _Session, start_session y chat | test_api · session_policy_history_and_explicit_order_confirmation | Volátil y sin caducidad de sesión · P1 |
| 17 | Prompt con rol, límites y aviso | C | advisor.py · _INSTRUCTIONS, DISCLAIMER | test_advisor · local_preflight_never_constructs_an_agent y respuestas exportadas | El texto no sustituye control financiero · P1 |
| 18 | Endpoint simple | C | api.py · POST /sessions y chat | test_api y [contrato](docs/advisor.md) | Verificar el ingreso efectivo antes de compartir el enlace · P0 |
| 19 | Elección autónoma de recursos y de cuándo proponer, trazable | P | advisor.py · Advisor.chat, policy.py · classify_input | Secuencias distintas en [evaluaciones](evidence/audit/after/run-1/evaluation.json). test_advisor · model_must_search_first_and_hears_only_the_recognized_buy | El LLM decide llamadas, pero el servidor reconoce el mandato y le indica proponer. Interpretación estricta del requisito clave · P0 |
| 20 | Abstención si la base no respalda | C | advisor.py · _Draft y Advisor.chat | test_advisor · market_data_alone_does_not_ground_an_uncited_answer, pronóstico privado y [prueba de timeout](tests/test_correlation.py) | No hay verificador semántico universal. La política tiene otra fuente · P1 |
| 21 | Registro de tools, entradas y salidas | C | advisor.py · invoke y record, api.py · chat | Traza privada con datos acotados, evento minimizado con ID. test_correlation · events_join_only_their_own_interaction_and_omit_financial_values | Sin reconstrucción integral de operaciones de terceros · P1 |
| 22 | Diagrama simple con ambos componentes | C | [ARCHITECTURE.md](ARCHITECTURE.md) · vista lógica | Parser Mermaid sobre 7 bloques y el README | Sin validación visual en GitHub · P1 |
| 23 | README con flujo, variables y tiempo | C | [README](README.md), settings.py, [configuración](config/environment.example) | Instalación en entorno nuevo y contraste de 23 alias. Sin prueba de duración humana | Horas posteriores no registradas · P0 |
| 24 | Código mediante enlace de GitHub | C | [Rama de entrega](https://github.com/jonathanbarzola/asesoria-ai-engineer/tree/codex/entrega-verificada) | Repositorio público. Clonado de la rama y comprobación de revisión por Git | Compartir el enlace de esta rama y no asumir que main contiene las mejoras · P0 |
| 25 | Cinco métricas en JSON y CSV | C | evaluation.py · _score, _export | [Informes por caso](evidence/audit), test_evaluation · source_ranks_applicability_and_macro_means y policy_failures_and_safe_consistent_exports | El enunciado compartido no incluye las fórmulas. Se conserva la rúbrica existente · P0 |
| 26 | Video o enlace con los tres escenarios y una orden ejecutada | F | [Recorrido](docs/demo.md) y [operación](docs/paper-trading.md) | Evidencia parcial de consultas, propuesta y controles. La verificación final es humana | Falta demo completa, autorizada y accesible con ejecución Paper · P0 |

**Resultado estricto.** 18 de 21 requisitos funcionales y de implementación (85,7 %). Cuatro de cinco entregables completos. En conjunto **22/26 (84,6 %)**, con tres parciales y uno faltante. Se mantiene el mismo denominador aun cuando haya mejoras de calidad. El documento sitúa la selección de 20–50 documentos en fuentes sugeridas. Se satisface con 24 y no se vuelve a puntuar. Un segundo MCP es opcional. La evaluación ponderada de preparación en el resumen ejecutivo es otro instrumento.

### Qué podría determinar un descarte

La falta de una ejecución demostrable y el acceso del jurado son riesgos directos de entrega. También son defendibles las objeciones de autonomía parcial, cobertura financiera en mercado real y disponibilidad de las fuentes para reinstalar. No existe en el enunciado una regla de descalificación automática ni un mínimo oficial de puntuación.

### Prioridad y esfuerzo relativo

| Orden | Acción | Riesgo mitigado | Esfuerzo estimado |
| --- | --- | --- | --- |
| P0 | Verificar de extremo a extremo en Paper únicamente por decisión personal, conservar recibo y grabación con datos protegidos | Entregable obligatorio sin evidencia | Bajo en código, condicionado por mercado y autorización |
| P0 | Compartir el enlace a la rama exacta y revisar acceso como receptor | Primera instalación del jurado | Bajo |
| P0 | Revisar la comparación contra cada fuente y la abstención en preguntas nuevas | Afirmaciones financieras incompletas | Medio, requiere revisión humana |
| P1 | Identidad, registro por usuario, TTL y almacenamiento central, control de permisos de documentos | Aislamiento y pérdida de estado | Alto |
| P1 | Calibrar cobertura semántica, conservar períodos y unidades y ampliar casos independientes | Falsos positivos en métricas | Medio a alto |
| P2 | Probar reranking, índices aproximados y carga solo con una necesidad medida | Complejidad sin mejora verificada | Variable |

No ampliaría la cantidad de agentes ni desplegaría infraestructura para resolver los faltantes de evidencia.
