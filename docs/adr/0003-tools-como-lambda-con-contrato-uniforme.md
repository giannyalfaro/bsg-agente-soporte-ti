# ADR-0003: Tools como funciones AWS Lambda con contrato uniforme e idempotencia

- **Estado:** Aceptado
- **Fecha:** 2026-12-03
- **Autor:** Romie Alfaro

## Contexto
Cada tool debe ser una función serverless real, con contrato JSON, manejo de errores e idempotencia.
El agente puede repetir una llamada (reintento o error del modelo), así que una acción repetida no
debe crear duplicados.

## Decisión
- Una **función Lambda por tool** (Python 3.12, solo librería estándar).
- **Envelope único** de salida: `{ok, tool, data}` o `{ok, tool, error: {code, message, retryable}}`.
- **Idempotencia** en las tools con efecto (`create_ticket`, `send_notification`,
  `start_escalation_workflow`) mediante una clave: la envía el cliente o se deriva del contenido.
- El campo `retryable` indica al agente y al orchestrator si tiene sentido reintentar.
- Los errores no previstos devuelven `INTERNAL_ERROR` sin detalle interno.
- Con `raise_on_error`, la función lanza la excepción para que Step Functions aplique Retry y Catch.

## Alternativas consideradas
- **Una sola Lambda con enrutamiento interno:** menos despliegues, pero mezcla permisos y métricas.
- **Tools dentro del orchestrator:** más simple, pero no cumple el requisito serverless ni aísla fallas.
- **Azure Functions / Cloud Functions:** equivalentes; se eligió AWS por Step Functions y SAM.

## Consecuencias
- (+) Permisos, logs, métricas y escalado independientes por tool.
- (+) El LLM recibe errores estructurados y puede corregirse.
- (+) Sin dependencias: paquete mínimo y arranque en frío corto.
- (−) Cinco funciones que desplegar y versionar.
- (−) La idempotencia depende de que la API de destino respete la clave.
