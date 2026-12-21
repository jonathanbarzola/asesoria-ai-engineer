# Rendimiento, resiliencia y costos de AsesorIA

**Corte del 21 de diciembre de 2026, Lima.** La evidencia publicada permite medir algunos turnos y estimar un presupuesto. La revisión de ARM fue de solo lectura. No verifica la factura ni la capacidad productiva. No se desplegaron recursos para esta auditoría.

## Pruebas locales de esta revisión

El [benchmark](experiments/benchmark.py) mide el tiempo del ejecutor por caso, fuera del transporte HTTP y del almacenamiento de métricas. Usa sesiones nuevas y conserva las muestras en `timings.json`. El mercado está controlado y el bróker no puede enviar órdenes. Una ejecución `fixture` usa respuestas programadas y búsquedas sintéticas. El tiempo de `market_data` en esa ejecución no mide MCP.

### Asesor local con Azure OpenAI y herramientas de evaluación

Tiempo transcurrido del ejecutor, en ms, incluidas las lecturas y la base temporal de la propuesta. La media y la mediana coinciden para una o dos observaciones. No se informa p95 con menos de veinte muestras. LLM y herramientas indican llamadas por turno. Los tokens y el costo de lista por turno son promedios por fila. RAG es la suma media de las duraciones de búsqueda y puede incluir trabajo en paralelo. La primera búsqueda puede cargar el modelo. Sin desagregación inicial se indica s/d. No se incluye tiempo de MCP porque el evaluador lo sustituye.

| Versión y caso | n | Media y p50 ms | RAG ms | LLM / tools | Entrada / salida | USD LLM | Errores técnicos |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [Inicial](evidence/audit/before/timings.json) · Apple | 1 | 7059,0 | s/d | s/d / 1,0 | 2380,0 / 275,0 | 0,0013920 | 0/1 |
| [Inicial](evidence/audit/before/timings.json) · Comparación | 1 | 11131,2 | s/d | s/d / 9,0 | s/d / s/d | s/d | 1/1 |
| [Inicial](evidence/audit/before/timings.json) · Propuesta | 1 | 2550,6 | 0,0 | s/d / 1,0 | 1722,0 / 71,0 | 0,0008024 | 0/1 |
| [Intermedia](evidence/audit/after/timings.json) · Apple | 2 | 6184,2 | 1488,7 | 2,0 / 1,0 | 2876,0 / 304,5 | 0,0016376 | 0/2 |
| [Intermedia](evidence/audit/after/timings.json) · Comparación | 2 | 8529,7 | 147,6 | 4,0 / 9,0 | 8712,0 / 712,0 | 0,0046240 | 0/2 |
| [Intermedia](evidence/audit/after/timings.json) · Propuesta | 2 | 2689,9 | 0,0 | 2,0 / 1,0 | 2256,0 / 63,0 | 0,0010032 | 0/2 |
| [Ajustada](evidence/audit/optimized/timings.json) · Apple | 2 | 6355,3 | 1290,8 | 2,0 / 1,0 | 5943,0 / 487,0 | 0,0031564 | 0/2 |
| [Ajustada](evidence/audit/optimized/timings.json) · Comparación | 2 | 4654,8 | 0,0 | 2,0 / 6,0 | 2901,0 / 351,0 | 0,0017220 | 0/2 |
| [Ajustada](evidence/audit/optimized/timings.json) · Propuesta | 2 | 2520,4 | 0,0 | 2,0 / 1,0 | 2432,0 / 62,5 | 0,0010728 | 0/2 |
| [Corrección](evidence/audit/final/timings.json) · Apple | 2 | 8456,4 | 2836,1 | 2,0 / 1,0 | 5943,0 / 488,5 | 0,0031588 | 0/2 |
| [Corrección](evidence/audit/final/timings.json) · Comparación | 2 | 7064,5 | 149,4 | 4,0 / 9,0 | 9054,5 / 668,5 | 0,0046914 | 0/2 |
| [Corrección](evidence/audit/final/timings.json) · Propuesta | 2 | 2477,8 | 0,0 | 2,0 / 1,0 | 2432,0 / 63,0 | 0,0010736 | 0/2 |
| [Financiera](evidence/audit/financial/timings.json) · Apple | 2 | 10194,1 | 4697,6 | 2,0 / 1,0 | 6245,0 / 504,5 | 0,0033052 | 0/2 |
| [Financiera](evidence/audit/financial/timings.json) · Comparación | 2 | 9777,6 | 337,4 | 4,0 / 9,0 | 9042,0 / 909,0 | 0,0050712 | 0/2 |
| [Financiera](evidence/audit/financial/timings.json) · Propuesta | 2 | 2310,1 | 0,0 | 2,0 / 1,0 | 2590,0 / 64,0 | 0,0011384 | 0/2 |

Un error técnico excluye la observación de las métricas de calidad. Un turno bloqueado o con respuesta incorrecta puede consumir tokens aunque HTTP sea exitoso. Para la tasa de éxito funcional véase [evaluación](EVALUATION_REPORT.md).

### Pruebas con mercado real

La [sonda MCP](evidence/audit/market.json) tardó 3 514,94 ms en iniciar el adaptador. Las lecturas independientes de MSFT, NVDA y BND tomaron 1 409,16 / 441,93 / 459,27 ms, una muestra por símbolo, sin LLM. Cada lectura hizo tres solicitudes. Las tres trajeron oferta y nueve barras, dos trajeron titulares. En BND no hubo evidencia de noticias utilizable. El reloj de las ofertas era del 18 de diciembre. Los tiempos de las siguientes pruebas incluyen FastAPI en proceso, autenticación, inferencia y herramientas, sin red de navegador ni arranque del servicio. Mercado mide la mayor duración de la herramienta de mercado y no se suma a la columna ASGI.

| Código y caso | ASGI ms | RAG acumulado ms | Mercado máx. ms | Tools | Tokens entrada / salida | USD LLM | Resultado |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| [c982d11](evidence/audit/reads.json) · Apple | 7577,27 | 2931,39 | 0,00 | 1 | 5891 / 534 | 0,0032108 | blocked_output |
| [c982d11](evidence/audit/reads.json) · Comparación | 5295,2 | 0,00 | 898,51 | 6 | 2935 / 439 | 0,0018764 | abstained |
| [c07c97c](evidence/audit/reads-verified.json) · Apple | 9679,54 | 4742,40 | 0,00 | 1 | 5943 / 472 | 0,0031324 | answered |
| [c07c97c](evidence/audit/reads-verified.json) · Comparación | 10327,14 | 493,19 | 1080,63 | 9 | 9274 / 821 | 0,0050232 | answered |
| [5342a63](evidence/audit/reads-final.json) · Apple | 11489,08 | 5203,42 | 0,00 | 1 | 6101 / 449 | 0,0031588 | answered |
| [5342a63](evidence/audit/reads-final.json) · Comparación | 9696,6 | 521,79 | 1044,62 | 9 | 9651 / 819 | 0,0051708 | answered |

### Integración controlada

El [ensayo secuencial](evidence/audit/fixture-20.json) tiene 20 muestras por caso, seis casos y 120 turnos. Hubo 0/120 errores y 0 solicitudes a proveedores de inferencia o mercado. Tiempo en ms con media / p50 / p95 interpolado inclusivo. El costo externo de esos turnos es USD 0, sin monetizar CPU local. El protocolo emula llamadas HTTP sin generar tokens facturables.

- Apple · 67,37 / 56,5 / 143,6 ms.
- Comparación · 131,65 / 117,92 / 194,41 ms.
- Propuesta · 79,49 / 75,31 / 128,47 ms.

Las veinte repeticiones se ejecutaron en serie. No constituyen una prueba de capacidad concurrente. Para reproducir, usar el [benchmark](experiments/benchmark.py) con `--mode fixture --runs 20 --out var/ensayo`. El informe publicado compacta la lista de herramientas de cada turno al número de llamadas.

### Gasto de la auditoría

El [registro de esta auditoría](evidence/audit/inference.json) recoge **299 498 tokens de entrada y 18 333 de salida** con consumo observado en 164 de 165 peticiones de evaluación, incluidas sondas y lecturas. Medición del campo de uso de la API. Quedan fuera de la suma las peticiones sin uso informado. Con USD 0,40 y 1,60 por millón de tokens, entrada y salida respectivamente, el costo de lista sin caché se estima en **USD 0,149132**. El control conservador contabilizó USD 0,399180, incluida la reserva por uso desconocido. Ninguna de estas cifras es una factura.

En los 12 turnos de la variante financiera, el importe teórico de inferencia de todos los intentos suma USD 0,0242772. Al dividirlo entre los 9 casos aprobados resulta USD 0,0026975 por aprobado de la rúbrica. Incluye los rechazos locales sin tokens. No incluye trabajo de especialistas ni establece el costo de resolver una tarea real. [Muestras por turno](evidence/audit/financial/timings.json).

## Evidencia histórica en Azure

| Medición y fuente | Muestra | Tiempo | Tokens de entrada / salida | Resultado |
| --- | ---: | ---: | ---: | --- |
| [API privada, pregunta abierta de Apple](evidence/azure/apple-json-mode.json) | 1 turno HTTP | 10 663 ms | sin registro | HTTP 200, una búsqueda, cuatro citas de Item 1A |
| [API privada, aranceles](evidence/azure/interview-targeted.json) | 1 turno HTTP | 10 278 ms | sin registro | HTTP 200 y búsqueda correcta, abstención sin citas. Falló la prueba temática |
| [Asesor, Apple antes de precalentar la identidad de almacenamiento](evidence/azure/experience-table.json) | 1 turno | 7 506 ms | 2 254 / 261 | una búsqueda, cuatro citas |
| [Asesor, Apple tras el ajuste](evidence/azure/experience-table.json) | 1 turno | 7 134 ms | 2 233 / 252 | una búsqueda, cuatro citas |

Los dos turnos del asesor sumaron 2 515 y 2 485 tokens respectivamente. En ambos se registró `answered`. No hay contador histórico de llamadas al modelo ni tiempos desagregados de recuperación. Las preguntas y revisiones varían y los relojes HTTP y de asesor cubren tramos distintos. No procede computar un p95 combinado ni atribuir la diferencia al precalentamiento. Una cita válida tampoco prueba que se cubrieran todos los riesgos.

**Un fallo diagnosticado.** La [sonda de Tables](evidence/azure/experience-table.json) registró 2 700 ms para el primer token de identidad y 953 / 9 ms para dos consultas consecutivas. El límite de escritura del chat es 800 ms. Tras adelantar la adquisición del token al inicio, se verificó una escritura y el reemplazo del voto en la primera interacción local de una réplica nueva. Es una prueba puntual de persistencia. El [chequeo independiente de mercado](docs/azure.md#enable-optional-alpaca-paper-market-reads) obtuvo una cotización fechada y diez barras de MSFT, sin noticias disponibles. No aporta tiempo de MCP ni ejecución de órdenes.

## Qué se puede reconstruir

- [`api.chat`](src/asesoria/api.py) asigna el UUID de `interaction.id` antes de llamar al asesor. Lo propaga mediante `ContextVar` a los eventos de herramienta y restablece el contexto en `finally`. `latency_ms` abarca `Advisor.chat`. Excluye autenticación, espera del bloqueo, persistencia, serialización y red. [`TurnMetrics`](src/asesoria/telemetry.py) guarda opcionalmente por partición seudónima la hora UTC, intención, resultado, tokens, latencia y conteos de herramientas, errores y citas. El voto reemplaza el anterior. Con telemetría deshabilitada no se escribe. Ante timeout, la persistencia queda sin confirmar.
- [`Advisor.chat`](src/asesoria/advisor.py) registra nombre, argumentos, salida, estado y en esta revisión `duration_ms` de cada ejecución instrumentada. La traza HTTP privada puede incluir consultas, extractos y condiciones de compra. El evento `advisor_tool` de [logging](config/logging.json) retiene el identificador del turno, herramienta, duración y estado. Para RAG conserva longitud de consulta, indicador de versión más reciente e IDs y fechas de los aciertos. Para otras herramientas limita las entradas a operación o símbolo admitido y la salida a nombres de campos. No registra el texto de las consultas, importes ni fragmentos. El contador de herramientas mide eventos registrados. Una sola llamada `market_data` puede provocar tres lecturas MCP. Las duraciones solapadas no se suman para obtener el tiempo de pared.
- [`_ProjectChatCompletionClient._inner_get_response`](src/asesoria/advisor.py) observa cada ronda sin streaming. Suma cada dirección solo con cobertura completa. Un turno local consume cero tokens. Un dato ausente queda desconocido, incluso si ya pudo generar gasto. `llm_calls` se usa en el benchmark interno. No hay un costo liquidado por interacción ni una tarifa configurada en el servicio.
- **Falta correlación completa.** La fila de métricas, el voto y los eventos de herramienta del chat HTTP comparten identificador. No se puede reconstruir cada RPC de MCP, petición al LLM y decisión del bróker con una única traza distribuida. Para el piloto propongo extender la correlación a esas dependencias, añadir tiempos, versión de modelo, prompt, política e índice, estado normalizado y correlación seudónima de la propuesta. Separar el registro de aprobaciones con identidad verificada. Excluir conversaciones, claves, payloads financieros y razonamiento privado.

## Límites e incidentes previsibles

| Componente | Comportamiento del código | Qué hacer si falla |
| --- | --- | --- |
| API | [`_PrivateAPI` y `_Session.serialize`](src/asesoria/api.py) limitan cuerpo a 16 384 bytes, lectura y espera del bloqueo a 5 s cada una, solicitudes privadas simultáneas a 32 y sesiones en memoria a 256 por proceso | Un cuerpo lento recibe 408. Saturación o bloqueo de sesión recibe 503. No hay expulsión automática de sesiones antiguas |
| Modelo | [`build_chat_client` y `Advisor.chat`](src/asesoria/advisor.py) configuran 30 s en el cliente, cero reintentos del SDK, 55 s compartidos por `agent.run` y la posible corrección documental, 10 llamadas de herramienta, 11 peticiones máximas al modelo y 1 200 tokens de salida por petición | Ante fallo se devuelve una abstención con diagnóstico `provider_error`, salvo que haya quedado una propuesta pendiente. HTTP 200 puede ocultar un fallo funcional. No hay presupuesto monetario ni plazo único desde el navegador |
| RAG | [`RagIndex.search`](src/asesoria/rag.py) abre SQLite solo lectura, filtra, carga filas, vectoriza y puntúa exhaustivamente. Hay dos plazas de búsqueda por asesor y un bloqueo para embeddings. El hilo nativo puede seguir tras una cancelación | Índice ausente o sin coincidencias devuelve cero resultados. Excepción o demora se traduce en herramienta no disponible o agotada. Sin citas válidas no se debe afirmar contenido documental. La política local es una fuente separada |
| Alpaca | [`AlpacaMCP`](src/asesoria/alpaca.py) espera hasta 30 s al conectar y 10 s por llamada. `market` lee cotización, barras y noticias secuencialmente. La herramienta tiene 32 s dentro del presupuesto de turno | Si falla el inicio con Alpaca configurada, puede fallar el arranque completo. En ejecución, una sola sección disponible basta para marcar éxito parcial como `ok`. Medir ausencias por campo. Nunca interpretar noticias indisponibles como ausencia de noticias |
| Paper | [`TradingService`](src/asesoria/trading.py) separa los límites de verificación y envío de la decisión humana. La propuesta caduca a los dos minutos | Sin datos válidos bloquear. Si se pierde la respuesta al envío, conservar la incertidumbre y consultar por identificador sin reenvío. Ver [procedimiento de operador](docs/paper-trading.md) |
| Telemetría | [`_warm_telemetry`](src/asesoria/api.py) espera hasta 5 s al iniciar. [`build_azure_telemetry`](src/asesoria/azure_telemetry.py) desactiva reintentos, usa límites de conexión y lectura de 0,6 y 0,7 s. El endpoint acota la operación a 0,8 s | El chat continúa si falla la escritura. El voto no se reconoce como guardado si el servicio no pudo validarlo |

No hay cortacircuitos general. Propondría un reintento acotado de consultas idempotentes ante errores transitorios, con espera aleatoria, respeto de `Retry-After` y presupuesto restante. No repetir el turno entero después de una propuesta. Nunca reintentar automáticamente una compra. Para mercado se pueden evaluar lecturas concurrentes por instrumento o por tipo de dato, limitadas por cuota y previa prueba de multiplexación del transporte. La validación financiera final requiere estado actualizado y orden explícito.

Priorizaría cachear el modelo de embeddings y resultados documentales por versión del índice, filtros, consulta y ámbito de permisos hasta cambiar corpus o accesos. Para investigación, probar barras cerradas hasta el siguiente cierre validado y titulares hasta 60 s con hora y fuente visibles. Son propuestas. No reutilizar cotizaciones, cuenta, posiciones, órdenes pendientes ni aprobaciones para una nueva decisión.

### Admisión local y alertas propuestas

La [prueba ASGI](experiments/admission.py) usó un proceso nuevo por tamaño, sesiones sintéticas creadas en serie y un chat por sesión admitida. El asesor de prueba retiene las respuestas hasta contabilizar la ráfaga completa. En [tres ráfagas](evidence/audit/admission.json), una por tamaño, se observó lo siguiente.

| Intentos de usuario | Sesiones creadas | 503 al crear | Chats 200 | 503 en chat |
| ---: | ---: | ---: | ---: | ---: |
| 10 | 10 | 0 | 10 | 0 |
| 100 | 100 | 0 | 32 | 68 |
| 1 000 | 256 | 744 | 32 | 224 |

Reproducir con `uv run --locked --no-env-file python experiments/admission.py`. Cero llamadas externas. Se valida la protección por proceso. El ensayo excluye red, inferencia, RAG y MCP. No estima solicitudes por segundo ni tasas esperadas de rechazo.

Diez peticiones de sesiones distintas caben en el límite de entrada, pero las búsquedas compiten por dos plazas y las llamadas por cuota. Las sesiones desaparecen al reiniciar y dos réplicas no compartirían memoria ni las restricciones de unicidad de un SQLite local. Antes de escalar, externalizar sesiones con caducidad y el registro transaccional de órdenes con idempotencia central.

Medir por intención y versión los p50 y p95 de extremo a extremo, cola, búsquedas, MCP por operación, llamadas y tokens conocidos, costos, 429/503, errores de proveedor, abstenciones, datos faltantes y escrituras de métricas perdidas. Alertar de inmediato ante una propuesta sin control o envío incierto. Como umbrales iniciales propuestos, investigar más de 2 % de errores técnicos o p95 superior a 30 s en ventanas con al menos 100 consultas. Calibrar con datos reales. Antes de cambiar prompt, modelo o índice, repetir los casos congelados y una muestra independiente por intención, comparar por caso incluidos errores, revisar respaldo con un especialista y detener el despliegue ante regresiones críticas.

## Azure y operación

### Inventario consultado y configuración declarada

La [consulta ARM acotada al grupo del proyecto](evidence/audit/azure-inventory.json) a las 02:03 de Lima encontró en East US 2 siete recursos de primer nivel. Incluyen una cuenta OpenAI S0, un registro Basic, una identidad asignada por usuario, el entorno y la Container App, y dos cuentas StorageV2 Standard LRS. El despliegue de modelo devuelve GPT-4.1 mini de 2025-04-14, GlobalStandard y 20 unidades. Reportó límites de 20 solicitudes y 20 000 tokens por 60 segundos. Una pregunta puede necesitar varias solicitudes. La comprobación no activó la aplicación.

Dos inspecciones del registro activo, separadas por unos 50 minutos, mostraron diferencias de ingreso y habilitación operativa respecto del diseño de referencia. El detalle sensible queda fuera de Git. Antes de usarlo hay que verificar red, versión, identidad y permiso de ejecución. Los escenarios de costo presupuestan la plantilla de referencia. No incluyen consumo de archivos del entorno activo, cuyo volumen y transacciones se desconocen.

### Qué está acreditado

El [registro de ejecución](evidence/azure/experience-table.json) y las [notas del despliegue](docs/azure.md) documentan una Container App con acceso interno, Azure OpenAI por identidad administrada, registro Basic y una revisión con Azure Tables y voto leído de vuelta. En esa revisión no se configuró Alpaca. Otra comprobación separada sí accedió a mercado. El indicador de trading estaba apagado. Ninguna de esas pruebas demuestra que la rama actual esté desplegada.

[La plantilla de la app](deploy/containerapp.json) usa Consumption, modo `Single`, HTTPS interno, una réplica de 1 vCPU y 2 GiB como máximo y mínimo cero. El [contenedor](Dockerfile) arranca Uvicorn con un trabajador sin privilegios. El entorno, registro, identidad y Azure OpenAI se pasan como prerrequisitos. No se crean todos con esa plantilla. En local también se admiten clave, OpenAI u Ollama, métricas SQLite y Paper optativo. Un arranque frío puede descargar pesos o iniciar `uvx`. `/healthz` verifica que el proceso responde, sin probar inferencia, índice ni mercado. Medir el primer turno por separado. Antes de reservar capacidad permanente, empaquetar artefactos verificados y probar su arranque sin red de paquetes.

**Por qué Container Apps.** FastAPI, el modelo local de embeddings, la instantánea SQLite y un subproceso MCP caben en una imagen versionada. La escala a cero encaja con ensayos discontinuos, a cambio de perder sesiones y pagar el tiempo de activación. Consideraría Functions para ingestas activadas por eventos, App Service para una API HTTP estable con un plan ya contratado y AKS si se necesita control del clúster y existe un equipo que lo opere. Véase la [comparación de cómputo de Microsoft](https://learn.microsoft.com/en-us/azure/architecture/microservices/design/compute-options).

**Identidad y red.** Una identidad asignada por el usuario permite [extraer la imagen](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity-image-pull) y [consultar Azure OpenAI](https://learn.microsoft.com/en-us/azure/foundry-classic/openai/how-to/role-based-access-control). El runbook prescribe permisos de lectura del registro y `Cognitive Services OpenAI User` sobre el recurso. [La plantilla de telemetría](deploy/telemetry.json) deshabilita claves compartidas y limita [Storage Table Data Contributor a la tabla](https://learn.microsoft.com/en-us/azure/storage/tables/assign-azure-role-data-access). El token del operador y las claves opcionales de Alpaca se inyectan por referencias a secretos. La app base no incluye esas referencias de Alpaca y puede regenerar el token al reaplicarse. No se verificó el conjunto de permisos efectivos en la suscripción.

El ingreso interno no demuestra aislamiento de red completo. Para uso corporativo plantearía autenticación individual Entra, autorización por cliente y documento, VNet y DNS privado, extremos privados donde se admitan, salida filtrada a terceros, Key Vault con rotación y auditoría de acceso, revisión de residencia del modelo y continuidad. Esto exigiría revisar SKU y costos. Véase [redes en Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/networking).

### Cambio de índice y recuperación

1. Construir fuera del servicio una nueva instantánea, verificar integridad, cobertura, versiones y pruebas de regresión. El argumento `INCLUDE_RAG_INDEX=1` incluye el SQLite de solo lectura en la imagen. Cada réplica que ejecute el mismo digest obtiene esa copia. No hay sincronización incremental.
2. Para renovar sin cortar la atención, propongo validar una revisión aislada con una consulta documental real y conector de solo lectura, drenar sesiones o moverlas a almacenamiento externo, luego cambiar tráfico. En [modo Single](https://learn.microsoft.com/en-us/azure/container-apps/revisions) la plataforma espera disponibilidad de la nueva revisión, pero el sondeo actual deja sin probar dependencias y el cambio puede romper sesiones.
3. Ante regresión, desplegar de nuevo el digest y manifiesto anteriores, revisar por separado secretos, esquema de datos, identidad y versión del LLM. No restituir una copia vieja del estado de órdenes como si fuera autoritativa. Validar salud, rechazo anónimo, recuperación y persistencia. El rollback integral no está ensayado.
4. Hoy existen puntos únicos de fallo en la réplica, región, proveedor de modelo y conector. Ante caída, pasar al flujo manual, bloquear decisiones y reconciliar pendientes. Para continuidad, respaldar artefactos y estado transaccional cifrado, probar restauración y capacidad regional alternativa autorizada, y pactar con Riesgo una pérdida máxima admisible de datos y tiempo de recuperación. No hay RPO/RTO medidos.

## Presupuesto en USD

### Tarifas de referencia

Consulta pública del 21 de diciembre de 2026 para `eastus2` (East US 2), consumo bajo demanda, en USD. Los enlaces devuelven la tarifa vigente al volver a consultarlos. Usé `retailPrice` y `unitOfMeasure` de la [API oficial de precios de Azure](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices). La región se verificó en ARM y **GPT-4.1 mini Global** coincide con el SKU observado. El costo efectivo depende del contrato y del consumo.

| Partida | Precio de lista utilizado | Tratamiento |
| --- | ---: | --- |
| [Container Registry Basic](https://prices.azure.com/api/retail/prices?api-version=2023-01-01-preview&$filter=armRegionName%20eq%20%27eastus2%27%20and%20meterName%20eq%20%27Basic%20Registry%20Unit%27) | 0,1666/día | Fijo mientras exista. USD 4,998 en 30 días, dentro de los [10 GB incluidos](https://azure.microsoft.com/en-us/pricing/details/container-registry/) |
| [Container Apps Standard](https://prices.azure.com/api/retail/prices?api-version=2023-01-01-preview&$filter=armRegionName%20eq%20%27eastus2%27%20and%20serviceName%20eq%20%27Azure%20Container%20Apps%27%20and%20priceType%20eq%20%27Consumption%27) | 0,000024/vCPU-s activa + 0,000003/GiB-s activa. 0,40 por millón de solicitudes facturables | Variable. Una réplica activa cuesta 0,000030/s, 0,108/h, 2,592/día completo o 77,76/30 días antes de franquicias |
| [Azure OpenAI, medidores `gpt 4.1 mini Inp glbl Tokens` y `Outp glbl Tokens`](https://prices.azure.com/api/retail/prices?api-version=2023-01-01-preview&$filter=armRegionName%20eq%20%27eastus2%27%20and%20contains%28meterName%2C%274.1%20mini%27%29%20and%20priceType%20eq%20%27Consumption%27) | 0,0004 y 0,0016 por mil tokens respectivamente | Variable. Equivale a 0,40 y 1,60 por millón sin caché. El catálogo regional muestra 0,44 y 1,76 por millón |
| [Tables Standard LRS](https://prices.azure.com/api/retail/prices?api-version=2023-01-01-preview&$filter=armRegionName%20eq%20%27eastus2%27%20and%20productName%20eq%20%27Tables%27%20and%20skuName%20eq%20%27Standard%20LRS%27) | 0,045/GB-mes y 0,00036 por 10 000 escrituras | Variable. Suponemos 1 kB por turno almacenado durante un mes completo y dos escrituras, métrica y voto |

[La franquicia mensual](https://learn.microsoft.com/en-us/azure/container-apps/billing) comparte por suscripción 180 000 vCPU-s, 360 000 GiB-s y 2 millones de solicitudes. Con esta configuración son hasta 50 horas activas. A cero réplicas no se devenga cómputo. Con mínimo cero las réplicas encendidas se presupuestan activas. Solo se facturan solicitudes que entran desde fuera del entorno. Se asume tráfico interno y ausencia de perfiles dedicados, extremos privados o mantenimiento programado. El embedding local no añade una tarifa por token, pero usa CPU y memoria.

### Costo estimado por turno

Para `I` tokens de entrada y `O` de salida sumados sobre todas las rondas, el costo del LLM es `(0,40 × I + 1,60 × O) / 1 000 000`. La última columna asigna adicionalmente una réplica activa exclusiva durante el tiempo supuesto. Es una referencia marginal. En la proyección mensual se usan horas de réplica, sin volver a añadir ese cómputo por turno.

| Escenario | I / O | Segundos supuestos | Solo LLM (USD) | LLM + cómputo asignado (USD) |
| --- | ---: | ---: | ---: | ---: |
| Documento, tokens de Apple tras el ajuste, n=1 | 2 233 / 252 | 8 | 0,0012964 | 0,0015364 |
| Comparación de tres instrumentos, hipótesis | 11 500 / 750 | 18 | 0,0058000 | 0,0063400 |
| Propuesta pendiente, hipótesis | 3 200 / 250 | 9 | 0,0016800 | 0,0019500 |

Las dos últimas filas usan supuestos de planificación fijados de forma independiente de las mediciones locales. Para contrastarlas, usar los tokens observados en el benchmark de esta revisión. La comparación presupone más contenido por las consultas documentales y de mercado. La propuesta excluye la espera humana, envío y reconciliación. Una confirmación separada no invoca al LLM. La nueva búsqueda por facetas puede encarecer el primer caso. Antes de decidir, medir la mezcla real, cuotas y distribución de rondas por intención.

### Sensibilidad al volumen, no prueba de carga

Modelo hipotético de 5 consultas por asesor y día hábil, 20 días hábiles en un mes de 30 días y mezcla 60 % documento, 30 % comparación y 10 % propuesta. Promedio ponderado de 5 109,8 tokens de entrada, 401,2 de salida y 11,1 segundos asignados por consulta. Para `Q = asesores × 100` uso `R = techo(Q × 11,1 / 576 000)` réplicas equivalentes activas durante 160 h al mes cada una. Es un modelo de costo con un turno simultáneo por réplica, carga uniforme y sin margen de picos. El escenario mayor excede la réplica única configurada. Su demanda media de `100 000 × 5 511 / (160 × 60)` sería de 57 406 tokens/min, aproximadamente 2,87 veces el límite observado, incluso antes de los picos. El consumo real y la reserva de cuota por solicitud pueden diferir. Ninguna fila representa usuarios simultáneos admitidos.

`Costo mensual bruto = 4,998 + 17,28 × R + Q × (0,00268584 + 0,000000117)`. El último sumando unitario incluye ambas escrituras y almacenamiento. Se divide por 30 para la media diaria. Las cifras se redondean al final.

| Asesores | Turnos/mes | Horas-réplica | LLM/mes | Total bruto/mes | Bruto/día | Mes con franquicia disponible | Bruto por resolución si 80 % son correctas |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 1 000 | 160 | 2,69 | 24,96 | 0,83 | 19,56 | 0,03120 |
| 100 | 10 000 | 160 | 26,86 | 49,14 | 1,64 | 43,74 | 0,00614 |
| 1 000 | 100 000 | 320 | 268,58 | 308,15 | 10,27 | 302,75 | 0,00385 |

La tasa de resolución de 80 % es ilustrativa. El costo real por caso correcto requiere dividir el gasto total, incluidos errores y reintentos, entre las tareas aceptadas por expertos en el mismo período. En la primera fila pasa a USD 0,04993 si solo se resuelve el 50 %. El acierto en seis casos no estima esa tasa. A gran escala habría que sumar servicios de identidad, estado compartido, cuota de modelo suficiente, protección de red y operación. Las estimaciones excluyen impuestos, descuentos, licencias de datos o bróker, transferencia, logs de pago, copias, ingesta, evaluación y trabajo humano.

**Orden de optimización propuesto.** En bajo volumen, medir horas reales y arranques antes de mantener réplicas activas, y revisar imágenes retenidas. Al crecer, medir tokens por resolución, recortar evidencias redundantes sin perder cobertura y limitar rondas repetidas. Mantener los rechazos locales sin inferencia, comparar cada ahorro contra la suite congelada y fijar alertas de presupuesto y cuotas. Una alerta no bloquea por sí sola el gasto.
