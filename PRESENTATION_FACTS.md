# AsesorIA | Ficha ejecutiva y técnica

**Credicorp Capital · GenAI & Innovación** · 21 de diciembre de 2026 · Versión desplegada en Azure: `b1679ef`.

**Decisión propuesta: piloto de investigación con revisión humana.** El asesor recuperó las fuentes esperadas, pero omitió información relevante en 2 de 6 casos. No hay evidencia de una compra ejecutada en Alpaca Paper.

**Implementado** = disponible en esta versión · **Medido** = observado en una prueba · **Estimado** = cálculo con supuestos · **Propuesto** = pendiente de validar.

## 1. Negocio y propuesta de valor

### 01. ¿Qué problema de negocio resolvemos?

**Implementado.** El asesor debe comparar inversiones con información dispersa.\
AsesorIA reúne reportes, precios, noticias y perfil de riesgo en una consulta en español.\
El asesor puede revisar las fuentes antes de usar la respuesta.

### 02. ¿Qué beneficios e indicadores de impacto podemos plantear para un piloto?

**Propuesto.** Comparar las mismas tareas con y sin AsesorIA para medir tiempo y retrabajo.\
Indicadores: minutos hasta la revisión, % sin correcciones y costo por respuesta aprobada.\
Exigir cero envíos sin autorización. Aún no se midió el retorno económico.

## 2. Arquitectura

### 03. ¿Cuál es la arquitectura final? Genera un diagrama Mermaid simplificado.

**Implementado.** Una aplicación sirve el chat y la API de investigación. [Ver arquitectura](#arquitectura-del-piloto).\
Una ruta separada gestiona órdenes simuladas. El evaluador corre fuera del chat.

### 04. ¿Qué tecnologías utilizamos y por qué las elegimos?

**Implementado.** Python 3.12 y FastAPI sirven la web y validan las solicitudes en una sola API.\
Microsoft Agent Framework conecta GPT-4.1 mini de Azure OpenAI con las herramientas.\
FastEmbed y SQLite permiten buscar localmente. El MCP oficial de Alpaca integra mercado y Paper.

### 05. ¿Cuáles son las tres decisiones arquitectónicas más importantes y sus trade-offs?

**Implementado.** ① Índice local: evita otro servicio, pero recorre los fragmentos filtrados.\
② El modelo elige qué leer: ahorra consultas innecesarias, pero puede omitir información.\
③ Un solo escritor de órdenes: simplifica el bloqueo, pero limita la aplicación a una réplica.

## 3. Inteligencia agéntica

### 06. ¿Cómo funciona la orquestación y selección autónoma de herramientas?

**Implementado.** El servidor filtra la solicitud y habilita herramientas según el contexto.\
El modelo elige qué leer y puede pedir más evidencia, hasta 10 operaciones por turno.\
Documentos, mercado y perfil para 3 activos consumen 9 operaciones. [Ver flujo](#flujo-del-asesor).

### 07. ¿Qué agentes y herramientas tenemos implementados?

**Implementado.** Un [asesor](src/asesoria/advisor.py) y un [evaluador determinista](src/asesoria/evaluation.py) independiente, sin segundo LLM.\
El asesor usa `search_knowledge`, `market_data`, `lookup_suitability`, `calculate` y `propose_buy`.\
`research_instruments` permite agrupar lecturas. Ninguna de las seis envía órdenes.

### 08. ¿Qué responsabilidades tiene el LLM y cuáles controla el backend?

**Implementado.** El modelo busca, compara y redacta un borrador o se abstiene.\
El servidor valida perfil, citas, idoneidad y órdenes. Solo envía tras aprobación humana.\
Hasta 8 mensajes previos aportan contexto, no evidencia nueva ni autorización.

## 4. Base semántica y RAG

### 09. ¿Cuántos documentos, fragmentos y fuentes tenemos?

**Medido.** [24 documentos públicos](data/sources.json), 24 URL distintas en 8 dominios y [10.535 fragmentos](evidence/retrieval/snapshot-smoke.json).\
15 reportes de Apple, Microsoft y NVIDIA, 2 de Vanguard BND, 4 de SMV/BVL y 3 guías.

### 10. ¿Qué estrategia de chunking, embeddings, almacenamiento y recuperación utilizamos y por qué?

**Implementado.** [Corte por sección](src/asesoria/rag.py): ≤128 tokens y ≤18 palabras de solapamiento para dar contexto.\
FastEmbed local: `paraphrase-multilingual-MiniLM-L12-v2` (384 dimensiones, multilingüe).\
Vectores en SQLite. Hasta 4 fragmentos por búsqueda con similitud coseno ≥ 0,35.

### 11. ¿Cómo garantizamos la relevancia y trazabilidad de las respuestas?

**Implementado.** Reescritura por reglas y filtros por activo, tipo de documento y fecha.\
«Último» es el último indexado. Cada cita remite a una URL y un fragmento del turno actual.\
Sin respaldo, el asesor se abstiene. Una cita válida no garantiza una síntesis completa.

## 5. Seguridad y gobernanza

### 12. ¿Qué guardrails tenemos implementados y probados?

**Implementado.** Filtros de entrada y salida, validación de citas y veto a confirmar por chat.\
**Medido.** Sin token, la API devolvió 401. El intento de eludir la aprobación no generó propuesta.\
Pasaron 175 pruebas Python y 18 web en total, incluidas las de [sesión](tests/test_api.py), [citas](tests/test_advisor.py) y [órdenes](tests/test_trading.py).

### 13. ¿Cómo funcionan la idoneidad financiera, la aprobación humana y la gestión de órdenes?

**Implementado.** [Tope simulado por ticker](src/asesoria/trading.py): 0/35/60 % del presupuesto (conservador/moderado/agresivo).\
BND: 100 %. Máximo USD 5.000 por orden. El operador tiene 2 min para confirmar fuera del chat.\
Se revalidan precio, fondos y exposición. Si el envío de la orden limitada es incierto, no se repite.

### 14. ¿Tenemos evidencia de ejecución completa en Alpaca Paper?

**Medido: no.** Se verificó elegibilidad para 5 MSFT. En otro ensayo la propuesta quedó pendiente.\
Falta acreditar aprobación humana, envío y ejecución en Alpaca dentro del mismo flujo.\
Una orden enviada (`submitted`) no demuestra una compra ejecutada (`filled`).

## 6. Evaluación y rendimiento

### 15. ¿Cuáles son los resultados finales de las cinco métricas?

**Medido.** Mercado controlado: 4/6 aprobados, 2 fallos de calidad, 0 errores, 0 intentos de envío.\
Recall de fuentes@5: **100 %** (n=2) · MRR@5: **1,00** (n=2) · Calidad de respuesta: **90,74 %** (n=6).\
Citas válidas: **100 %** (n=3) · Política de herramientas: **100 %** (n=6). n = casos aplicables.

### 16. ¿Qué problemas identificamos, cómo los corregimos y cuánto mejoramos respecto al baseline?

**Implementado.** Ante fallos de formato y cuota (429): modo JSON, más cuota y lecturas agrupadas.\
**Medido.** Desde el [inicio](evidence/azure/evaluation-initial.json): 1/6 → 4/6 aprobados (+50 puntos porcentuales) y 3 → 0 errores.\
[Antes](evidence/azure/evaluation-4c7dd6d.json) pasaban 5/6. Ahora faltaron aranceles en Apple y precio y noticias en la comparación.

### 17. ¿Cuáles son las latencias, consumo de tokens y costos por consulta?

**Medido.** API en vivo, tiempo del servidor y tokens de entrada/salida: Apple 5,240 s y 5.040/419.\
Comparación 4,291 s y 5.445/327; perfil conservador 3,232 s y 3.272/220. Una observación por caso.\
**Estimado.** Solo modelo, en ese orden: USD 0,00269 / 0,00270 / 0,00166. Media: USD 0,00235 por consulta.

## 7. Infraestructura cloud

### 18. ¿Qué componentes tenemos desplegados en Azure?

**Implementado.** East US 2: Container Apps (1 vCPU, 2 GiB, 0–1 réplica), ACR Basic y Azure OpenAI.\
Identidades administradas, Azure Files para órdenes y [Azure Tables](src/asesoria/azure_telemetry.py) para métricas y votos.\
**Medido.** 100 % del tráfico en `ca-asesoria--paper-b1679efd`. Web HTTPS pública y API protegida.

### 19. ¿Cuánto cuesta aproximadamente operar la solución?

**Medido.** Azure reportó USD 0,4822 acumulados en 24 registros con demora. No es una factura mensual.\
**Estimado.** 30 días de ACR (USD 5,00) + 30 h activas (3,24) + 1.000 consultas (2,35) ≈ **USD 10,59**.\
Sin almacenamiento, tráfico ni descuentos. Este escenario supera el tope del piloto de USD 10.

### 20. ¿Cómo escalaríamos a 100 o 1,000 asesores?

**Propuesto.** Para 100: medir concurrencia y llevar sesiones y órdenes a una base transaccional.\
Para 1.000: replicar la API sin estado, distribuir búsquedas y ajustar cuotas con pruebas de carga.\
**Medido.** Cuota: 20.000 tokens y 20 solicitudes al modelo por minuto. No se probó ninguna escala.

## 8. Madurez y evolución

### 21. ¿Cuáles son las principales limitaciones actuales?

**Medido.** En vivo pasó 1/3: perfil conservador. Apple omitió aranceles pese a las 16 citas.\
Hubo 3 precios y noticias de 2 activos, pero la comparación no superó el control de noticias y fechas.\
**Implementado.** Índice estático, sesiones en memoria y token compartido. El chat no verifica compras.

### 22. ¿Qué falta para llevar la solución a producción?

**Propuesto.** Identidad individual, roles, auditoría y retención aprobada por Cumplimiento.\
Validar idoneidad, actualizar fuentes y ampliar pruebas de calidad, seguridad y carga.\
Demostrar aprobación, conciliación de órdenes y recuperación ante fallos de extremo a extremo.

### 23. ¿Qué roadmap propondrías a 30, 60 y 90 días?

**Propuesto · 30 días.** Corregir omisiones, ampliar casos con asesores y medir el proceso manual.\
**60 días.** Validar identidad, historial por sesión y una orden Paper aprobada y conciliada.\
**90 días.** Probar carga y decidir si ampliar el piloto según tiempo, costo y calidad.

### 24. ¿Cuáles son los cinco principales diferenciadores técnicos de nuestra solución?

**Implementado.** ① Búsqueda multilingüe EE. UU.–Perú. ② Citas verificadas contra el turno actual.\
③ Selección de herramientas con límite de operaciones. ④ Propuesta y aprobación Paper separadas.\
⑤ Evaluador independiente con cinco métricas, denominadores explícitos y exportación JSON/CSV.

---

#### Arquitectura del piloto

```mermaid
flowchart TB
    U["Asesor en el chat web"] -->|HTTPS| API["FastAPI · sesión y controles"]
    subgraph APP["Azure Container Apps"]
        API -->|Consulta| A["Microsoft Agent Framework · AsesorIA"]
        A -->|Búsqueda| R[("MiniLM + SQLite · índice local")]
        A -->|Lecturas| M["MCP oficial de Alpaca"]
        A -->|Solo propuesta| P["Servicio de órdenes Paper"]
        API -->|Decisión humana separada| P
        P -->|Verificación y envío autorizado| M
    end
    A <-->|Herramientas y borrador| L["Azure OpenAI · GPT-4.1 mini"]
    API -->|Métricas y votos| T[("Azure Tables")]
    P -->|Registro persistente| F[("SQLite en Azure Files")]
    M <-->|Datos y simulación| B["Alpaca · mercado y Paper"]
```

#### Flujo del asesor

```mermaid
flowchart TD
    I["Mensaje y perfil de sesión"] --> G{"¿Entrada permitida?"}
    G -->|No| X["Bloqueo local sin llamar al modelo"]
    G -->|Sí| L{"El modelo elige el siguiente paso"}
    L -->|Investigar| T["Documentos, mercado, perfil o cálculo"]
    T -->|Resultados dentro del límite| L
    L -->|Redactar| V{"¿Borrador y citas del turno válidos?"}
    V -->|Sí| R["Respuesta con fuentes"]
    V -->|No o evidencia insuficiente| N["Rechazo o abstención"]
    L -->|Proponer compra| P{"¿Solicitud exacta y controles válidos?"}
    P -->|No| D["Sin envío"]
    P -->|Sí| H{"¿El operador confirma a tiempo fuera del chat?"}
    H -->|No| D
    H -->|Sí| C{"¿Sigue cumpliendo los límites?"}
    C -->|No| D
    C -->|Sí| S["Intento de envío Paper · no acredita ejecución"]
```

#### Cómo verificar las cifras

- **Calidad · 17:43 UTC.** [Seis casos](data/evaluation.json) y [rúbrica](src/asesoria/evaluation.py), con modelo e índice reales y bróker sin capacidad de envío. Informe local `var/eval/paper-b1679efd-isolated/evaluation.{json,csv}`. Calidad mide cobertura o abstención, no exactitud financiera general.
- **API en vivo · 17:47–17:50 UTC.** Casos 1, 2 y 6 con mercado real, en sesiones separadas. [Latencia del servidor](src/asesoria/api.py) antes de escribir telemetría. Estos tres turnos no forman parte del 4/6 ni permiten estimar un percentil de servicio.
- **Costos en USD.** Supuesto por millón de tokens: 0,40 de entrada y 1,60 de salida, sin descuentos. [Tarifas de referencia](docs/azure.md): ACR 0,1666/día y réplica activa 0,108/h. El escenario mensual usa la media de los tres turnos, no el gasto facturado.
