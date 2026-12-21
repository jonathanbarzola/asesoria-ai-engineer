# Arquitectura de AsesorIA

AsesorIA es un **monolito modular Python** con un asesor que usa herramientas y un evaluador que se ejecuta por separado. La aplicación controla el perfil, los datos que recibe el modelo, las citas y las decisiones Paper. La autonomía del modelo se limita a pedir herramientas y redactar un borrador. Los diagramas de secuencia describen rutas posibles del código. Para comprobar qué pasó en una ejecución concreta hay que leer su traza.

## 1. Vista lógica

```mermaid
flowchart TB
    U["Operador"] --> UI["Web en español o cliente HTTP"]
    UI --> API["FastAPI · bearer y sesión"]
    API --> P["Política local de entrada"]
    P -->|Respuesta local| OUT["Respuesta del servidor"]
    P -->|Turno admitido| AG["Advisor · Microsoft Agent Framework"]
    AG <-->|Mensajes y llamadas| MODEL["LLM seleccionado"]
    AG --> DOC["search_knowledge"]
    AG --> MK["market_data"]
    AG --> RULE["lookup_suitability y calculate"]
    AG --> PROP["propose_buy"]
    DOC --> RAG[("FastEmbed y SQLite de documentos")]
    MK --> MCP["AlpacaMCP · MCPStdioTool"]
    PROP -->|Proponer| PAPER["TradingService"]
    API -->|Decidir o consultar| PAPER
    PAPER --> ORD[("SQLite de propuestas")]
    PAPER -->|Lecturas o compra ya aprobada| MCP
    MCP --> BROKER["Servidor MCP oficial y API de Alpaca"]
    AG -->|Borrador y evidencia| CHECK["Validar texto, política, citas y propuesta"]
    CHECK --> OUT
    OUT --> API
    API -.-> MET[("Métricas y votos opcionales")]
    SET["Casos etiquetados"] --> EV["Evaluador CLI"]
    EV --> ISOLATED["Otra instancia de Advisor con mercado y bróker controlados"]
    ISOLATED -.->|Modo llm| RAG
    ISOLATED -.->|Modo llm| MODEL
    ISOLATED --> EV
    EV --> REPORT["JSON y CSV"]
```

| Responsabilidad | Dónde vive | Límite real |
| --- | --- | --- |
| Presentación y transporte | [`static/chat.js`](src/asesoria/static/chat.js), [`api.create_app`](src/asesoria/api.py) | El navegador muestra fuentes, trazas y acciones. FastAPI autentica y serializa por sesión. Un bearer común identifica al operador autorizado para el piloto, sin identidad individual por cliente |
| Aplicación | [`Advisor.chat`](src/asesoria/advisor.py), [`TradingService`](src/asesoria/trading.py), [`evaluation.evaluate`](src/asesoria/evaluation.py) | El asesor coordina modelo y herramientas. El servicio de órdenes controla las transiciones. El evaluador solo corre bajo petición del operador |
| Dominio | [`policy.classify_input`](src/asesoria/policy.py), `Profile`, `suitability`, `TradingService._verify` y `verified_fill` | Las reglas de lenguaje, idoneidad, caja y ejecución se aplican en Python. Parte del cálculo y validación de salida aún está en `advisor.py` |
| Infraestructura | [`RagIndex`](src/asesoria/rag.py), [`AlpacaMCP`](src/asesoria/alpaca.py), [`MetricsStore`](src/asesoria/telemetry.py), [`AzureTableTelemetry`](src/asesoria/azure_telemetry.py), `build_chat_client` | Hay interfaces para mercado, bróker, embeddings y métricas. `TradingService` también implementa persistencia SQL y `Advisor` depende del cliente de Chat Completions. La separación por capas es parcial |

## 2. Vista física de Azure según la plantilla

El [inventario de ARM](evidence/audit/azure-inventory.json) confirmó los servicios, con diferencias de ingreso y configuración operativa respecto al diagrama. Verificar la revisión activa antes de presentar o usar la demo.

```mermaid
flowchart LR
    BUILD["Build Linux con índice opcional"] --> REG["Azure Container Registry Basic"]
    subgraph ENV["Azure Container Apps · entorno del piloto"]
        CLIENT["Cliente interno autorizado"] -->|HTTPS interno| APP["App Consumption · 0 a 1 réplica"]
        APP --> API["Uvicorn · 1 trabajador · FastAPI"]
        API --> MEMORY["Sesiones en RAM"]
        API --> IDX[("SQLite de lectura y FastEmbed")]
        API -.->|Solo si hay claves| CHILD["Proceso uvx · MCP stdio"]
        APP --> ID["Identidad asignada por el usuario"]
        SEC["Secretos de la app"] --> API
    end
    ID -->|Extracción de imagen| REG
    REG -->|Imagen por digest| APP
    API -->|Identidad administrada| AOAI["Azure OpenAI"]
    API -.->|Identidad administrada opcional| TABLE[("Azure Tables · Standard LRS")]
    CHILD -.->|Lecturas| MARKET["Datos de Alpaca"]
```

La [plantilla ARM](deploy/containerapp.json) fija 1 vCPU, 2 GiB, HTTPS interno, modo `Single` y trading desactivado. La [imagen](Dockerfile) incluye el índice al construir con `INCLUDE_RAG_INDEX=1`. Las credenciales de Alpaca se vinculan aparte de la plantilla base. La [prueba con Tables](evidence/azure/experience-table.json) y la [lectura de mercado](docs/azure.md#enable-optional-alpaca-paper-market-reads) corresponden a comprobaciones distintas. El dibujo reúne opciones compatibles. No acredita que esta revisión esté desplegada ni una red privada para todos los servicios.

## 3. Informe anual de Apple

```mermaid
sequenceDiagram
    actor U as Operador
    participant API as FastAPI
    participant A as Advisor y Agent Framework
    participant L as LLM
    participant R as RagIndex
    U->>API: POST /sessions con perfil y presupuesto
    API-->>U: Identificador de sesión
    U->>API: POST chat con pregunta de riesgos
    API->>A: Mensaje, perfil e historial acotado
    A->>A: Clasificar entrada y definir herramientas
    A->>L: Instrucciones, contexto y esquemas
    loop Búsquedas que solicita el modelo
        L-->>A: search_knowledge con consulta y filtros
        A->>R: Reescritura, ticker, formulario y última fecha
        R-->>A: Fragmentos y metadatos
        A->>L: Extractos e identificadores sin URL
    end
    L-->>A: Borrador JSON
    A->>A: Resolver citas contra resultados de este turno
    A-->>API: Respuesta o abstención con traza
    API-->>U: Resultado, diagnóstico y aviso financiero
```

La ruta privada comprueba el bearer, carga la sesión, obtiene el bloqueo y asigna `interaction.id` antes de llamar al asesor. `classify_input` puede resolver saludos, intentos de anular reglas o confirmaciones escritas sin inferencia. El historial conserva hasta ocho **mensajes**, típicamente cuatro intercambios. Excluye turnos bloqueados en entrada. El perfil y presupuesto se fijan en el servidor al crear la sesión. El historial se etiqueta como contexto no confiable. No existe memoria persistente ni resumen automático.

La consulta anual usa el último 10-K **del índice** si el modelo envía los filtros correctos. En investigación de riesgos, el servidor puede ampliar una búsqueda anual una vez por turno. Evalúa la consulta y cuatro facetas con la misma matriz. Conserva dos resultados por vector y, cuando el corte parece incompleto, el fragmento previo de la misma sección con su cita independiente. El límite es de veinte resultados únicos. El modelo decide si consulta documentos y qué emisor busca. Los resultados dependen de las consultas emitidas y del presupuesto del turno. `_Draft` exige `answer`, `chunk_ids` e `insufficient`. El servidor comprueba formato, texto, enlaces, referencias del turno y afirmaciones reconocibles de ejecución. Para investigación exige citas válidas antes de publicar prosa. La comprobación de procedencia no demuestra que cada afirmación se desprenda del documento. Véanse [la respuesta histórica](evidence/azure/apple-json-mode.json) y [las pruebas de recuperación](docs/retrieval.md).

## 4. Comparación de tres instrumentos

```mermaid
sequenceDiagram
    actor U as Operador
    participant A as API y Advisor
    participant L as LLM
    participant R as RAG local
    participant P as Política local
    participant M as AlpacaMCP
    U->>A: Perfil moderado, presupuesto de USD 10 000
    U->>A: Comparar MSFT, NVDA y un ETF de bonos
    A->>L: Contexto y catálogo de funciones
    loop Por cada instrumento elegido
        L-->>A: Solicitudes de herramientas
        A->>R: Buscar documentos del instrumento
        R-->>A: Fuentes o ausencia de evidencia
        A->>P: Consultar idoneidad
        P-->>A: Elegibilidad y exposición máxima
        A->>M: Solicitar mercado si está configurado
        M-->>A: Cotización, tendencia y titulares disponibles
        A->>L: Datos proyectados y campos ausentes
    end
    L-->>A: Análisis con IDs de citas
    A->>A: Validar borrador y añadir política consultada
    A-->>U: Resultado con trazas o abstención
```

La secuencia ilustra la cobertura deseada. El orden y el agrupamiento dependen del modelo. BND es el único ETF de bonos en el catálogo, por lo que el prompt pide declarar ese supuesto y consultar el 497K. La rama documental aporta los fundamentales. `AlpacaMCP.market` consulta oferta IEX, calcula variación entre los extremos de la muestra de cierres y proyecta hasta tres titulares. Si una sección falla, las demás pueden seguir disponibles. La [sonda del adaptador](evidence/audit/market.json) registra tres lecturas, cotizaciones del 18 de diciembre y titulares ausentes para BND. No prueba una comparación generada por el LLM.

Si el modelo termina una comparación con lectura de mercado útil pero sin intentar buscar documentos, `Advisor.chat` le da una sola oportunidad de consultar las fuentes faltantes. Reutiliza únicamente las proyecciones de mercado e idoneidad como datos sin autoridad. Descarta el borrador inicial. No hay segunda oportunidad tras un intento documental o propuesta. Se mantienen el plazo, el contador de herramientas y el filtro de citas del turno. El modelo aún puede abstenerse.

Una comparación con tres búsquedas, tres lecturas de mercado y tres comprobaciones de perfil consume nueve de diez llamadas posibles. Queda una para cálculo o recuperación adicional. En comparaciones sin año explícito, el servidor aplica la última fecha de cada formulario y sugiere un 10-K para acciones o un 497K para BND cuando el modelo omite el tipo. Dentro de una búsqueda comparativa actual por emisor en 10-K, `RagIndex.search` conserva la mitad superior de los resultados y puede completar el resto con texto del mismo informe sobre resultados financieros fechados y con escala monetaria. Si falta una coincidencia principal, el anclaje financiero no rescata la consulta. El servidor adjunta la muestra de mercado validada, con la fecha observada. La aplicación no garantiza cobertura de cada instrumento ni resuelve contradicciones entre informes. Hay que revisar fechas, unidades, fuentes y datos ausentes antes de utilizar el análisis.

## 5. Propuesta y decisión Paper local

```mermaid
sequenceDiagram
    actor U as Persona autorizada
    participant API as FastAPI
    participant A as Advisor y LLM
    participant T as TradingService
    participant D as SQLite Paper
    participant M as Alpaca MCP
    U->>API: Compra 5 acciones de MSFT
    API->>A: Sesión, perfil y orden explícita
    A->>A: Exigir coincidencia de símbolo y cantidad
    A->>T: propose_buy si está habilitado
    T->>M: Verificar cuenta, exposición y precio
    M-->>T: Datos proyectados
    T->>D: Guardar propuesta si cumple
    T-->>A: Términos de la propuesta pendiente
    A-->>API: Resumen construido por el servidor
    API-->>U: Revisar términos y vencimiento
    alt Sin decisión afirmativa
        Note over U,D: No hay envío. Es posible cancelar o dejar vencer
    else Confirmación explícita en endpoint separado
        U->>API: POST de decisión sobre esta propuesta
        API->>T: decide con perfil de sesión y horario
        T->>D: Reclamar una sola vez
        T->>M: Volver a comprobar condiciones
        alt Autorización vigente y controles válidos
            T->>D: Registrar inicio de intento
            T->>M: place_stock_order de compra limitada DAY
            M-->>T: Referencia verificable o resultado incierto
            T->>D: Guardar estado
        else Control fallido o vencimiento
            T->>D: Rechazar o expirar sin enviar
        end
        T-->>API: Estado o error
        API-->>U: Resultado de la decisión
        U->>API: GET del estado
        API->>T: reconcile
        opt Hace falta consultar al proveedor
            T->>M: get_order_by_client_id
            M-->>T: Términos y ejecución acumulada
            T->>D: Actualizar solo si es verificable
        end
        T-->>API: Estado o error sin reenvío
        API-->>U: Estado y ejecución conocida
    end
```

El chat solo puede obtener una propuesta. La interfaz [`orderDecision`](src/asesoria/static/chat.js) muestra los términos y recoge una decisión separada. [`api.decide`](src/asesoria/api.py) valida el esquema y delega en el servicio. La persona puede cancelar una propuesta pendiente, pero el piloto no cancela órdenes ya transmitidas. Esta secuencia muestra el contrato implementado. Una prueba con dobles o un intento local registrado no demuestra que Alpaca haya aceptado o ejecutado una orden.

## 6. Evaluador independiente

```mermaid
flowchart TD
    C["JSON de casos"] --> RUN["CLI · _run_cli y evaluate"]
    RUN --> SESSION["Por caso · nuevo UUID, perfil y base temporal"]
    SESSION --> MODE{"Modo"}
    MODE -->|fixture| SCRIPT["HTTP guionado e índice sintético"]
    MODE -->|llm| REAL["Cliente configurado e índice real"]
    SCRIPT --> ADV["Advisor.chat en el proceso del evaluador"]
    REAL --> ADV
    FAKE["Mercado controlado y bróker que impide enviar"] --> ADV
    ADV --> OBS["_observe_advisor · traza, citas y propuesta"]
    OBS --> SCORE["_score · cinco métricas y motivos"]
    ADV -->|Excepción detectada| ERR["error · métricas nulas"]
    SCORE --> SUM["Conteos, medias aplicables y denominadores"]
    ERR --> SUM
    SUM --> EXPORT["evaluation.json y evaluation.csv"]
```

[`evaluation.py`](src/asesoria/evaluation.py) ejecuta directamente el asesor con dependencias inyectadas y sesión aislada por caso. No llama a la API HTTP ni interviene en conversaciones activas. La evaluación funcional es determinista una vez fijada la observación. No usa un segundo LLM como juez. Comparte contratos de aplicación y entiende la forma de la traza, por lo que su independencia operativa es mayor que su independencia metodológica. [El conjunto original](data/evaluation.json) y [el adicional](data/evaluation-holdout.json) se ejecutan por separado. El segundo necesita un modelo, pues los guiones solo cubren casos conocidos. La evaluación nunca valida que el proveedor de mercado o el envío estén operativos.

## 7. Estados de una orden

```mermaid
stateDiagram-v2
    [*] --> pending: controles iniciales y registro
    pending --> cancelled: decisión negativa vigente
    pending --> expired: vencimiento comprobado
    pending --> submitting: confirmación y reclamo atómico
    submitting --> expired: vence antes del envío
    submitting --> rejected: falla revalidación o rechazo explícito
    submitting --> unknown: envío con resultado incierto
    submitting --> submitted: referencia verificada
    unknown --> submitted: reconciliación positiva
    unknown --> rejected: rechazo verificado
    submitted --> submitted: refrescar estado y ejecución
    submitted --> rejected: rechazo verificado
    cancelled --> [*]
    expired --> [*]
    rejected --> [*]
```

El diagrama representa `Proposal.status` local. `provider_status` puede ser `accepted`, `pending_new`, `new`, `partially_filled`, `filled`, `canceled` o `expired` mientras el estado local sigue en `submitted`. La evidencia de ejecución total requiere una referencia coincidente, cantidad completada igual a la aprobada y precio medio positivo hasta el límite. Si el proceso cae puede quedar `submitting`. La reconciliación permite rescatarlo si existe evidencia del proveedor.

[`TradingService.decide`](src/asesoria/trading.py) ejecuta `BEGIN IMMEDIATE` y cambia el estado condicionalmente. El índice único limita a una propuesta en `submitting` o `unknown` por base. Se comprueban de nuevo perfil, presupuesto, sesión, vigencia, horario, límite, concentración y efectivo. La clave `asesoria-<id>` correlaciona intento y consulta. Dos solicitudes sobre la misma propuesta no crean dos envíos. Dos propuestas distintas, bases independientes o actividad externa no quedan cubiertas por esa garantía. Sin confirmación del proveedor se conserva la incertidumbre. Consultar [operación, límites y evidencia Paper](docs/paper-trading.md).

## Autonomía y contratos

[`Advisor.chat`](src/asesoria/advisor.py) crea un `Agent` de Microsoft Agent Framework para cada turno admitido. El cliente `OpenAIChatCompletionClient` se reutiliza. `Message` representa el contexto y el mensaje actual. El decorador [`@tool`](https://learn.microsoft.com/en-us/agent-framework/agents/tools/function-tools) expone funciones tipadas con descripciones y parámetros. El modelo recibe los esquemas, propone llamadas, el framework ejecuta las funciones y devuelve sus resultados al mismo modelo hasta recibir una respuesta o alcanzar un límite. El backend conserva el perfil y los recursos mediante funciones anidadas. El modelo no recibe credenciales ni un método de aprobación.

| Función visible | Entrada | Decisión determinista |
| --- | --- | --- |
| `search_knowledge` | Consulta obligatoria, símbolo y formulario opcionales, bandera `latest` | Reescribir vocabulario acotado, filtrar antes de ordenar por coseno y devolver hasta cuatro resultados ordinarios o veinte en una ampliación anual. Se rechazan consultas fuera del presupuesto |
| `market_data` | Símbolo | Universo cerrado, normalización y proyección de los campos disponibles. Se comprueba la correspondencia del símbolo |
| `lookup_suitability` | Símbolo | Aplica la política al perfil del servidor. En una consulta de idoneidad reconocida, la respuesta procede del resultado local cuando coincide con los símbolos requeridos. La política por sí sola no autoriza prosa sobre un emisor |
| `calculate` | Operación, dos operandos y períodos cuando correspondan | `_arithmetic` admite seis operaciones con `Decimal`, sin evaluar expresiones de texto |
| `propose_buy` | Símbolo y cantidad entera | Requiere una instrucción afirmativa del turno actual mediante `_BUY.fullmatch` y los mismos términos. Se permite un intento de propuesta tras las comprobaciones de entrada |

**Qué decide el modelo.** Puede seleccionar, agrupar y repetir búsquedas, decidir términos y filtros, consultar mercado e idoneidad y redactar una síntesis. Las instrucciones orientan el orden y sugieren BND. Ante una petición de compra que coincide con la gramática, el servidor indica explícitamente que llame a `propose_buy` una vez. La decisión de inicio es por tanto asistida por reglas. El modelo nunca decide que hay autorización humana. La [corrida histórica con Azure](evidence/azure/evaluation-paced.json) registró una búsqueda para Apple, tres consultas de perfil, tres de mercado y dos búsquedas para la comparación, y una secuencia de mercado, perfil, búsqueda, cálculo y propuesta para MSFT. Las rutas variaron con la consulta. El mercado y el bróker de esa corrida eran dobles y la comparación omitió BND.

**Cómo se acota el trabajo.** `build_chat_client` configura un máximo de once iteraciones y diez llamadas por ejecución del framework. El cliente del proyecto limita a once las peticiones al modelo por turno e `invoke` a diez las ejecuciones de herramientas, incluida la corrección. Se solicitan hasta 1 200 tokens de salida por inferencia y temperatura cero. El presupuesto compartido entre ejecuciones de `agent.run` es de 55 segundos, con 32 por herramienta y 30 configurados en el cliente del modelo. No hay límite monetario, conteo preventivo de todos los tokens de entrada ni compactación automática. El proveedor puede rechazar una ventana desbordada. Ante fallo se conserva una propuesta previamente creada o se devuelve una abstención con diagnóstico. Temperatura cero no garantiza repetibilidad.

**Cómo se comprueba una decisión.** La respuesta privada contiene la secuencia observable de herramientas, parámetros, resultados proyectados, estado, duración y citas. El UUID del turno une el diagnóstico a eventos de herramienta y métricas opcionales. El orden registrado corresponde a la finalización, que puede variar entre llamadas solapadas. Se guarda evidencia de lo ejecutado, sin razonamiento interno. Los campos inválidos se rechazan o se marcan como ausentes. Un resultado parcial de mercado puede aparecer como `ok`. Una cita válida y una herramienta exitosa no resuelven por sí mismas un desacuerdo entre fuentes. Las [pruebas del asesor](tests/test_advisor.py) cubren discrepancias, respuestas sin evidencia y llamadas concurrentes.

### Integración MCP

[`_PaperStdioTool`](src/asesoria/alpaca.py) hereda de `MCPStdioTool` y usa `stdio_client` para aislar el canal de errores del subproceso. `uvx` inicia el [servidor oficial de Alpaca](https://github.com/alpacahq/alpaca-mcp-server) fijado en `2.4.1` con `ALPACA_PAPER_TRADE=true`. El framework descubre las herramientas y `AlpacaMCP._call` usa `call_tool`. Se deshabilita la carga de prompts. El adaptador comprueba una lista permitida y los parámetros declarados antes de invocar. El modelo solo ve las cinco funciones locales.

- En investigación con Alpaca, las herramientas son `get_stock_latest_quote`, `get_stock_bars` y `get_news`.
- En modo Paper se añaden `get_clock`, `get_account_info`, `get_all_positions`, `get_orders`, `get_order_by_client_id` y `place_stock_order`. Solo se admite compra limitada DAY. El reloj de sesión regular se exige salvo elección explícita de horario extendido. La vigencia de la oferta se exige en ambos modos.
- Si cambia un parámetro o desaparece una herramienta, el adaptador rechaza llamadas no verificables. Ante cambios de tipos o semántica se depende además de las validaciones de respuesta. La prueba de descubrimiento en [`test_alpaca.py`](tests/test_alpaca.py) comprueba nombres y parámetros con el servidor almacenado en caché. No acredita la semántica futura de la API. Conviene fijar también las dependencias transitivas del subproceso y repetir esta prueba al actualizar.

## Decisiones de arquitectura

Estas notas reconstruyen las decisiones observables en el código. Las motivaciones de plazo son inferencias sobre el alcance del piloto, sin atribuir intenciones ni horas a sus autores.

| ADR | Decisión y motivo | Costo y condición para revisarla |
| --- | --- | --- |
| 01 | Un asesor y evaluación separada. El mismo agente puede recuperar documentos, calcular y pedir mercado sin traspasar contexto | El turno tiene un presupuesto común. Incorporar otro agente solo si una especialidad o autoridad independiente mejora resultados medidos |
| 02 | Reglas y aprobación en Python. El LLM interpreta las consultas sin recibir autoridad para enviar órdenes | Gramática estrecha y posibles rechazos excesivos. Ampliarla exige pruebas negativas, trazas y revisión financiera |
| 03 | MCP oficial mediante el framework para cumplir el reto y reutilizar descubrimiento y contratos | Frente a REST directo se añaden un proceso, arranque, serialización y dependencia del esquema. Se intercepta un método interno para impedir reenvíos ambiguos. Probar cada actualización con fallos de transporte |
| 04 | SQLite y similitud exacta con embeddings locales para un corpus pequeño y reproducible | El trabajo crece con las filas filtradas y se reconstruye la matriz por consulta. Migrar si el p95, permisos documentales o frecuencia de actualización lo justifican |
| 05 | API, interfaz y herramientas en un único despliegue. La sesión en memoria y el bearer compartido simplifican la demostración | Una réplica es punto único de fallo. Se pierde sesión al reiniciar. Antes de ampliar, introducir identidad por persona, almacenamiento compartido y exclusión transaccional por cuenta |
| 06 | Un adaptador de Chat Completions para Azure, OpenAI y Ollama. La selección se realiza por configuración | Cambiar entre proveedores soportados requiere probar herramientas, JSON, errores, cuotas y calidad. Un protocolo distinto exigiría otro cliente, extracción de uso y pruebas de integración |

**Extensibilidad y deuda.** Las implementaciones de `Market`, `PaperBroker`, `MetricsStore` y `Embedder` se pueden sustituir manteniendo su contrato. Cambiar de embeddings exige reconstruir el índice y calibrar la similitud. Otro instrumento requiere revisar el manifiesto, `UNIVERSE`, gramática y vocabulario, reglas de exposición, descripciones del agente y casos de prueba. Incorporar otra herramienta implica definir su esquema, validar sus argumentos y resultados, acotar permisos y revisar el presupuesto de llamadas.

Antes de añadir más componentes separaría la construcción de herramientas de `Advisor.chat` y aislaría el acceso SQL si se necesitara otro almacén. Eliminaría duplicación del catálogo entre reglas y prompt. Mantendría las validaciones independientes de ejecución aun cuando parezcan repetidas. Evitaría añadir microservicios o un segundo motor vectorial sin una medición que lo justifique. El [informe operativo](PERFORMANCE_REPORT.md) detalla los límites de concurrencia, riesgos de varias réplicas, costos y recuperación.
