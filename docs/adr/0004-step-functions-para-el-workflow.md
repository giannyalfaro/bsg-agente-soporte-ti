# ADR-0004: Step Functions (ASL) para el workflow de escalamiento

- **Estado:** Aceptado
- **Fecha:** 2026-12-03
- **Autor:** Romie Alfaro

## Contexto
Escalar un incidente es un proceso de varios pasos con reglas fijas, reintentos y compensación. No
conviene que el LLM lo improvise paso a paso: debe ser determinista y auditable.

## Decisión
Modelar el escalamiento como una **máquina de estados en Amazon States Language**, ejecutada por
AWS Step Functions. El agente solo decide *cuándo* escalar e inicia el workflow con una tool.
Para la demo local se usa un intérprete propio de un subconjunto de ASL que ejecuta **el mismo
archivo** de definición.

## Alternativas consideradas
- **Que el agente encadene las tools:** más flexible, pero sin garantía de orden, reintentos ni
  compensación, y más costoso en tokens.
- **Azure Durable Functions / Google Workflows:** válidos; ASL es declarativo y se versiona como JSON.
- **Step Functions Local o LocalStack:** agregan dependencias pesadas para una demo de un solo workflow.

## Consecuencias
- (+) Reintentos con backoff y manejo de errores declarativos, fuera del código.
- (+) Historial de ejecución completo para auditoría.
- (+) Menos pasos ReAct: un escalamiento es una sola llamada a tool.
- (−) El intérprete local cubre solo Task, Choice, Pass, Wait, Succeed y Fail.
- (+) Paridad comprobada: la misma definición corrió en Step Functions real (us-east-2) con el mismo
  resultado que en local: ticket P1, 2 reintentos y un solo ticket creado.
