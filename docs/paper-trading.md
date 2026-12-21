# Operación de Alpaca Paper

Piloto de un solo operador. Usa fondos simulados y una [política de idoneidad de ejemplo](simulated-suitability.md). Esto no constituye asesoría financiera real.

## Preparación y confirmación personal

1. Sigue la [instalación local](../README.md#run-the-real-chat) con un solo proceso. Inyecta `ALPACA_API_KEY` y `ALPACA_SECRET_KEY` de una cuenta Paper dedicada en el servidor. Usa una base SQLite persistente exclusiva para ella en `ASESORIA_STATE_DB`. Protege el archivo, los identificadores de sesión y los de propuesta. La API usa un bearer compartido y no identifica a una persona.
2. Para investigar, deja `ASESORIA_TRADE_ENABLED=false`. Para preparar una compra Paper, cambia esa variable a `true` antes de iniciar el proceso. El modo regular requiere `get_clock` abierto y vigente al comprobar la cuenta. `ASESORIA_PAPER_EXTENDED_HOURS=true` permite solicitar explícitamente una orden DAY elegible para horario extendido y omite esa comprobación del horario regular. Se mantiene la exigencia de una oferta IEX reciente. Menor liquidez, mercado cerrado o ausencia de contraparte pueden impedir una ejecución. Consulta las [condiciones y estados de Alpaca](https://docs.alpaca.markets/us/docs/orders-at-alpaca).
3. Abre una sesión moderada con presupuesto de USD 10 000. Pide «Compra 5 acciones de MSFT». Revisa en `proposal` el identificador, símbolo, cantidad, límite en USD, costo máximo, horario y vencimiento. Anota en privado la sesión y la propuesta. Una respuesta sin propuesta no habilita la decisión.
4. Decide personalmente sobre la propuesta concreta. Solo el endpoint autenticado `POST /sessions/{session_id}/orders/{order_id}/decision` acepta la decisión. Usa `{"decision":"cancel"}` para descartar una propuesta pendiente. Una aprobación regular requiere `{"decision":"confirm"}`. Para una propuesta con `extended_hours=true`, la aprobación debe incluir también `"extended_hours":true`. No hay confirmación por texto, voto ni instrucción recuperada. La API rechaza campos extra y cambios de cantidad, precio o perfil. Para cambiar términos cancela la propuesta pendiente y revisa otra. Una decisión ya enviada al proveedor no se revierte desde este piloto.
5. Consulta el estado con `GET /sessions/{session_id}/orders/{order_id}`. La consulta lee el registro y, cuando hace falta, actualiza el estado local desde `get_order_by_client_id`. Nunca envía otra compra. Después de reiniciar, solo esta lectura sigue disponible con el par original, el bearer vigente y la misma base. Una sesión perdida no sirve para confirmar.

## Cómo interpretar una respuesta

| Campo o resultado | Interpretación operativa |
| --- | --- |
| `status=pending` | Espera la decisión. No hay reserva de fondos. Caduca en dos minutos. |
| `cancelled` o `expired` local | La propuesta no se ha enviado. |
| `submitting` o `unknown` | El resultado sigue pendiente de verificación. Ambos bloquean nuevos envíos de esta base. Consultar estado, nunca repetir la compra. |
| `submitted` | Hay referencia del proveedor. Comprobar `provider_status` por separado. |
| `accepted`, `pending_new`, `new` del proveedor | Recepción o procesamiento. No prueban ejecución. |
| `partially_filled` | Comparar cantidad acumulada y precio medio. Puede quedar saldo abierto. |
| `filled` | Verificar `provider_order_id`, `filled_qty == qty` y `0 < filled_avg_price <= limit`. |
| `canceled`, `expired`, `replaced` del proveedor | Fin de esa referencia. Revisar posibles ejecuciones parciales y cualquier reemplazo en Paper. |
| `rejected` | Rechazo local o del proveedor, según exista referencia. |
| HTTP 503 al consultar | Sin evidencia verificable. El último registro se conserva. Revisar la cuenta Paper por `asesoria-<proposal.id>` y escalar cualquier discrepancia. No borrar la fila para desbloquear envíos. |

Para acreditar una ejecución conserva en privado la propuesta, la decisión y la respuesta verificada del proveedor. Contrasta con la cuenta Paper por `client_order_id = asesoria-<proposal.id>` y el ID de Alpaca. El registro local y la API incluyen `dispatch_method` y `dispatch_started_at` en UTC. El adaptador oficial declara `alpaca-mcp-server==2.4.1/place_stock_order`. Estos campos se guardan justo antes de llamar al adaptador. Prueban el inicio del intento local, incluso si el proceso cae antes de transmitirlo. La prueba de recepción y ejecución requiere contraste independiente con Paper. En una grabación oculta bearer, sesión, cuenta, credenciales y referencias completas. Nunca presentes una respuesta sintética como una ejecución externa.

News is a sample of up to three validated headlines from the first page. A continuation token does not invalidate that sample. The adapter never follows it or passes it to the model. An empty or unusable page means news is unavailable, not that nothing happened.

For positions and open orders, the pinned MCP server can wrap a list as `{"result": [...]}` inside its security envelope. An explicit `{"result": []}` is an empty snapshot. A missing list, a paginated result, an error or a row missing required fields is not evidence of zero exposure. The adapter stops the purchase in those cases.

## Confirmation and ordering

## Controles y límites

- `TradingService._verify` usa `Decimal` y aplica los [límites por perfil](simulated-suitability.md). Cuenta posición absoluta a valor de mercado, compras abiertas del símbolo al límite por cantidad completa y costo máximo nuevo. Esta reserva puede sobreestimar exposición tras un llenado parcial. Para liquidez exige costo nuevo ≤ mínimo entre efectivo menos reserva por todas las compras abiertas y poder de compra. El presupuesto limita exposición por símbolo, sin optimización global de cartera.
- Se rechaza una foto incompleta de órdenes abiertas, incluidas paginación, 50 filas o compras sin cantidad y límite verificables. La oferta puede tener hasta 120 segundos de antigüedad y cinco de adelanto. Se redondea hacia arriba al centavo solo al proponer. Al decidir, una oferta mayor invalida la operación. La comprobación del reloj regular no elimina el intervalo entre lectura y envío.
- `decide` reclama la propuesta por transacción SQLite inmediata. Un índice único impide dos envíos sin resolver por base. Revalida presupuesto, perfil, horario, saldo, exposición, límite y expiración. Dos clics sobre el mismo ID no producen un segundo envío. Dos propuestas independientes tienen IDs distintos. Una base diferente, actividad externa o retrasos del proveedor quedan fuera de esa garantía.
- `reconcile` verifica los términos, la identidad, la cantidad acumulada y el precio antes de actualizar. Una lectura contradictoria conserva el estado previo. No existe desbloqueo automático ante una referencia ausente ni un proceso en segundo plano. Protege los registros persistentes de perfil, presupuesto, ID de sesión y términos. El piloto carece de purga automática y de historial inmutable.

## Contrato MCP comprobable

El proceso hijo usa `uvx` y el [servidor oficial 2.4.1](https://pypi.org/project/alpaca-mcp-server/2.4.1/). `_PaperStdioTool` deriva de `MCPStdioTool` de Microsoft Agent Framework. Fija `ALPACA_PAPER_TRADE=true`, desactiva dotenv, usa la URL oficial para datos y limita parámetros al esquema descubierto. El adaptador convierte errores de transporte antes de que el framework pueda repetir una escritura. Mantén `ENABLE_SENSITIVE_DATA=false`, un PATH confiable, registro de acceso desactivado y sin trazas crudas del transporte.

| Configuración | Grupos del servidor | Métodos permitidos por el adaptador |
| --- | --- | --- |
| Investigación con Alpaca | `stock-data,news` | `get_stock_latest_quote`, `get_stock_bars`, `get_news` |
| Paper habilitado | Añade `account,trading,assets` | Añade `get_clock`, `get_account_info`, `get_all_positions`, `get_orders`, `get_order_by_client_id`, `place_stock_order` |

Los grupos del servidor incluyen más operaciones que la lista de la aplicación. El modelo solo recibe funciones locales. `market_data` resume precio de oferta, cambio entre cierres y hasta tres titulares no confiables. Una página de titulares es suficiente para la muestra. Las posiciones y órdenes exigen una lista completa, que FastMCP puede envolver en `data.result`. La escritura está restringida a compra limitada DAY bajo confirmación.

Las pruebas en `tests/test_trading.py`, `tests/test_api.py` y `tests/test_alpaca.py` usan dobles sin conexión. Para comprobar además el descubrimiento stdio con el servidor ya almacenado en la caché de uvx, ejecuta desde PowerShell con la ruta de caché apropiada, sin credenciales reales.

```powershell
$env:UV_CACHE_DIR = (Resolve-Path var/uv-cache).Path
$env:ASESORIA_TEST_CACHED_MCP = "1"
uv run --locked --no-env-file python -m pytest -q tests/test_alpaca.py -k cached_official
```

La prueba añade `--offline` al proceso uvx, usa identificadores ficticios y comprueba nombres y parámetros por descubrimiento. No invoca operaciones de cuenta, mercado ni compraventa.

## Comprobante local para una revisión privada

Antes de proponer o decidir, el adaptador bloquea respuestas de exposición con listas ambiguas, campos ausentes, símbolos no normalizados o errores incrustados. Si el proveedor cambia el formato hay que confirmar el contrato y repetir las pruebas de lectura antes de habilitar Paper.

Después de consultar el estado y cotejar los datos con Alpaca Paper, detén el escritor y prepara una copia coherente mediante la copia de seguridad de SQLite en una ubicación privada. Conserva el original y sus archivos auxiliares. No pases una base activa. La [utilidad](../experiments/paper_receipt.py) abre exclusivamente una instantánea independiente de solo lectura. Si hay varias propuestas usa `--select` e introduce el identificador local fuera de la grabación. Si la copia tiene una sola propuesta se puede omitir ese indicador.

```sh
uv run --locked --no-env-file python experiments/paper_receipt.py --snapshot var/copia-privada.sqlite3 --select
```

La salida sustituye los identificadores por referencias seudónimas, omite perfil, saldo y sesión, y conserva condiciones, estado e intento de despacho cuando constan. Ante incoherencias falla sin emitir el JSON. Los importes y tiempos siguen siendo sensibles. Este comprobante no actualiza la orden ni autentica la procedencia de la base. Para documentar la ejecución contrasta en privado los identificadores originales, el estado y las cifras con el proveedor. Las [pruebas](../tests/test_paper_receipt.py) solo usan bases sintéticas.
