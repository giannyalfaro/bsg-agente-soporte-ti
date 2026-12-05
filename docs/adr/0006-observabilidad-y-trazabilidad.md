# ADR-0006: Trazas estructuradas y métricas propias del agente

- **Estado:** Aceptado
- **Fecha:** 2026-12-03
- **Autor:** Romie Alfaro

## Contexto
Se exige trazabilidad completa (prompts, acciones, respuestas), logs por tool, latencias y tasas de
éxito. En un banco, además, cada acción del agente debe poder auditarse.

## Decisión
- **Una traza por tarea** con `trace_id`: cada evento (inicio, respuesta del LLM con su prompt,
  resultado de tool, escalamiento de modelo, fin) se escribe como JSON en stdout y en un archivo JSONL.
- **Un log JSON por invocación** en cada tool y por ejecución en el workflow.
- **Métricas** en `/metrics`: éxito de tareas y de tool-calls, latencias p50 y p95 por tool, pasos,
  errores manejados, tokens y costo por modelo.
- Las claves de API se enmascaran antes de escribir.
- En AWS, stdout va a **CloudWatch Logs** y las funciones y el workflow activan **X-Ray**.

## Alternativas consideradas
- **Plataforma de observabilidad LLM (LangSmith, Langfuse):** más funciones, pero agrega un servicio
  externo que recibe los prompts.
- **OpenTelemetry:** el estándar adecuado a futuro; excede el alcance de la demo.

## Consecuencias
- (+) Cualquier respuesta se puede reconstruir paso a paso desde su `trace_id`.
- (+) Los KPIs del proyecto salen de los mismos datos, sin instrumentación adicional.
- (−) Las métricas viven en memoria y se pierden al reiniciar el orchestrator.
- (−) Las trazas guardan el contenido de los prompts: en producción requieren retención y control de acceso.
