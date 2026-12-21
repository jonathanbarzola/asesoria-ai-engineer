# AsesorIA · Dictamen técnico de entrega

**Decisión del 21 de diciembre de 2026.** Presentaría una demostración supervisada de investigación. Mantendría bloqueada la operación con clientes. Falta acreditar una compra ejecutada en Alpaca Paper mediante decisión personal y mostrarla junto con las dos consultas. Es el principal riesgo de evaluación.

**Cumplimiento estricto.** La [matriz](REQUIREMENTS_MATRIX.md) agrupa requisitos repetidos. Quedan completos 18 de 21 funcionales y 4 de 5 entregables, **22/26 (84,6 %)** con la rama accesible en GitHub. Quedan parciales la profundidad del análisis, la ejecución externa y la autonomía para proponer compras. Falta la demo completa.

**Evidencia de calidad.** El histórico aprobó 3 de 6 casos. La versión con corrección documental aprobó 4 y 5 de 6. La versión con contexto financiero aprobó **5/6 y 4/6**. Las dos preguntas con fuentes son una muestra insuficiente para inferir precisión. En las diez preguntas nuevas, se aprobaron 5 en ambas versiones y hubo 4 abstenciones excesivas entre 6 consultas respondibles. [Métricas y fallos por caso](EVALUATION_REPORT.md).

## Calificación propia de preparación

Los puntos reflejan mi juicio técnico sobre código y evidencia, sin ponderación oficial de Credicorp. Base local `71c8a1a`, con el antecedente de Azure. Cada fila explica qué recupera puntos y qué impide el máximo.

| Dimensión | Máximo | Inicial | Final | Sustento y descuento residual |
| --- | ---: | ---: | ---: | --- |
| Arquitectura y autonomía | 15 | 12 | 13 | Un agente con corrección acotada y trazas. Gramática de compra dirigida y sesiones locales |
| Base semántica | 15 | 12 | 13 | Índice reconstruido, experimentos y contexto por emisor. Tablas y secciones pierden estructura |
| Análisis de inversión | 10 | 6 | 7 | Evidencia de mercado y documentos por activo. Datos vencidos e inferencias sin sustento suficiente |
| Orden Paper | 20 | 8 | 12 | Decisión separada, límite y reconciliación. Falta una ejecución externa verificada |
| Evaluación | 15 | 9 | 13 | Fallos históricos, repeticiones y casos adicionales. Pocas etiquetas y comprobación léxica |
| Seguridad | 10 | 6 | 8 | Menos datos en logs y protecciones operativas. Sin identidad individual ni auditoría inmutable |
| Ingeniería | 10 | 7 | 9 | Pruebas, instalación limpia y CI. Sin verificación completa de tipos ni de descargas externas |
| Entrega | 5 | 2 | 4 | Rama, diagramas, instrucciones e informes. Falta video completo |
| **Total** | **100** | **62** | **79** | Los controles locales no sustituyen el entregable pendiente |

## Orden de actuación

1. **P0.** Confirmar los permisos y la configuración efectiva del entorno. Antes de cualquier decisión personal en Paper, verificar cuenta, propuesta, precio y vigencia. Ante timeout consultar por referencia sin repetir. Registrar estado y cantidades. [Procedimiento](docs/paper-trading.md).
2. **P1.** Revisar con especialistas las afirmaciones y las abstenciones. Medir tareas correctamente resueltas por hora humana, incluidas correcciones. Validar identidad, permisos y retención antes de ampliar el acceso.
3. **P2.** Externalizar estado y ensayar capacidad solo si el piloto lo justifica. [Rendimiento y costos](PERFORMANCE_REPORT.md) separa mediciones, cuotas e hipótesis. Un segundo agente o motor vectorial no resuelve la falta de validación financiera.
