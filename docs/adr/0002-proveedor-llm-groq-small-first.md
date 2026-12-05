# ADR-0002: Groq como proveedor LLM, con estrategia small-first

- **Estado:** Aceptado
- **Fecha:** 2026-12-03
- **Autor:** Romie Alfaro

## Contexto
Se necesita un LLM con tool-calling, baja latencia y costo bajo para un proyecto académico. El
enunciado sugiere Azure OpenAI, Bedrock o Vertex AI; no se dispone de cuenta en esas nubes.

## Decisión
Usar **Groq** con dos modelos abiertos: `openai/gpt-oss-20b` (pequeño) y `openai/gpt-oss-120b` (grande).
La tarea empieza en el pequeño y escala al grande si este genera una llamada inválida o se alarga.
El cliente usa la API compatible con OpenAI, así que cambiar de proveedor es cambiar la URL base, la
clave y los IDs de modelo.

## Alternativas consideradas
- **Azure OpenAI / Bedrock / Vertex AI:** más adecuados para producción en un banco (red privada, IAM,
  acuerdos de datos). Descartados para la demo por no tener cuenta ni tiempo de aprovisionamiento.
- **Modelo self-hosted:** el hardware disponible (GPU de 6 GB) no sirve un modelo con tool-calling fiable.
- **Solo el modelo grande:** más simple, pero paga el precio mayor en tareas triviales.

## Consecuencias
- (+) Latencia baja y costo por tarea de fracciones de centavo.
- (+) Portabilidad: sin dependencia del SDK de un proveedor.
- (−) Groq no ofrece las garantías de red privada y residencia de datos de una nube empresarial;
  por eso la demo usa solo datos ficticios.
- (−) Los IDs y precios de los modelos cambian; son configurables por variables de entorno.
- (−) El escalamiento small-first agrega una llamada extra cuando el modelo pequeño falla.

## Resultados que respaldan la decisión

Evaluación del 5 de diciembre de 2026 (10 escenarios por modo, una corrida; detalle en `results/REPORTE.md`):

| Modo | Tareas exitosas | Latencia p50 | Costo LLM por tarea |
|---|---|---|---|
| small | 8 de 10 | 1.75 s | USD 0.000261 |
| large | 9 de 10 | 2.05 s | USD 0.000598 |
| small-first | 10 de 10 | 1.09 s | USD 0.000323 |

Small-first costó 46 % menos que el modelo grande. En una tarea, el modelo pequeño generó una llamada
mal formada y el escalamiento al grande la resolvió. Dos de las tres fallas se debieron al límite de
uso del proveedor, por lo que la muestra respalda la decisión por costo, no una diferencia de confiabilidad.
