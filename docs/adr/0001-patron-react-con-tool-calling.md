# ADR-0001: Patrón ReAct con tool-calling nativo

- **Estado:** Aceptado
- **Fecha:** 2026-12-03
- **Autor:** Romie Alfaro

## Contexto
El agente debe resolver solicitudes de soporte de varios pasos (verificar usuario, consultar incidente,
crear ticket, notificar), cuyo orden depende de lo que devuelven los sistemas.

## Decisión
Usar **ReAct (Reason + Act)** con el *function calling* nativo del modelo, en un único agente.
El orchestrator ejecuta un ciclo acotado: el LLM propone una acción, el orchestrator la valida y
ejecuta, y devuelve la observación. Se complementa con un **Guardrail Pattern** ligero: lista cerrada
de tools, validación de argumentos con JSON Schema, límite de pasos y reglas de alcance en el prompt.

## Alternativas consideradas
- **Planner–Executor:** planifica todo al inicio. Descartado porque el plan depende de datos que solo
  se conocen tras la primera consulta (por ejemplo, la severidad del incidente).
- **Multi-agente:** más latencia, costo y complejidad sin beneficio para cinco tools de un mismo dominio.
- **Flujo fijo sin LLM:** no cubre solicitudes en lenguaje natural ni casos no previstos.

## Consecuencias
- (+) Se adapta al resultado de cada tool y se recupera de errores.
- (+) Cada paso queda trazado: razonamiento, acción y observación.
- (−) Una llamada al LLM por paso: latencia y costo crecen con el número de pasos.
- (−) El modelo puede elegir mal la tool; se mitiga con descripciones precisas, validación y evaluación.
- (−) Sin memoria entre tareas: cada solicitud debe traer su contexto.
