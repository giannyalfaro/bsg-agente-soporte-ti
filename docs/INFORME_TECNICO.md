# Informe técnico — Agente de soporte TI con tools serverless

**Proyecto 3:** LLM Agentic Architecture with Serverless Tools Integration
**Curso:** Diseño de Infraestructura Escalable — BSG Institute
**Autora:** Gianny Romie Alfaro Gutiérrez
**Fecha:** 5 de diciembre de 2026

---

## Resumen ejecutivo

Se diseñó y construyó un agente con patrón **ReAct + tool-calling** que atiende solicitudes de soporte
de TI de los canales digitales de un banco ficticio. El agente razona, elige entre cinco herramientas
implementadas como **funciones AWS Lambda** y, cuando un incidente es crítico, inicia un **workflow
multi-paso** definido en Amazon States Language con reintentos y compensación.

Resultados medidos sobre 10 escenarios por configuración (30 tareas, Groq real, 5 de diciembre de 2026):

| Configuración | Tareas exitosas | Latencia p50 | Costo LLM por tarea |
|---|---|---|---|
| Solo modelo pequeño | 8 de 10 | 1.75 s | USD 0.000261 |
| Solo modelo grande | 9 de 10 | 2.05 s | USD 0.000598 |
| **Small-first** (elegida) | **10 de 10** | **1.09 s** | **USD 0.000323** |

La estrategia small-first costó **46 % menos** que usar siempre el modelo grande. La muestra es pequeña
(10 tareas por modo, una sola corrida), así que las diferencias de éxito son indicativas, no
concluyentes; el detalle está en la sección 10.

**Alcance verificado.** La solución completa corre en local con Docker (9 contenedores) y fue probada
de extremo a extremo; los KPIs de este informe provienen de ese entorno. Además, las 5 tools, el
workflow y las APIs simuladas se desplegaron y probaron en AWS (sección 8.5). El orchestrator se
ejecuta en local.

Todos los datos son ficticios. No se usó información de ninguna organización real.

---

## 1. Definición del caso de uso

### 1.1 Problema

En una tribu de canales digitales (app móvil, web y pagos abiertos), los equipos pierden tiempo en
tareas de soporte repetitivas: averiguar el estado de un incidente, abrir tickets con los datos
correctos, avisar a los involucrados y escalar a la guardia cuando algo es crítico. Son tareas de
varios pasos, con reglas conocidas, que dependen de consultar varios sistemas.

### 1.2 Usuarios objetivo

Colaboradores internos de los squads: desarrolladores, analistas de QA, product owners y personal de
soporte de primer nivel. No es un canal para clientes del banco.

### 1.3 Flujo de tareas del agente

| Tarea | Qué hace el agente |
|---|---|
| Consultar un incidente | Busca por ID o lista los incidentes abiertos de un servicio |
| Crear un ticket | Verifica que el usuario existe y está activo, y crea el ticket con la prioridad pedida |
| Notificar | Obtiene el correo del usuario y envía el aviso por email o Teams |
| Escalar un incidente | Si el incidente es SEV1 o SEV2, inicia el workflow de escalamiento |
| Manejar errores | Explica el problema (usuario o incidente inexistente) sin inventar datos |
| Rechazar lo que no le corresponde | No atiende pedidos fuera de su alcance |

### 1.4 Límites del sistema

- No cierra incidentes ni cambia permisos.
- No accede a datos de clientes ni a información financiera.
- Solo puede ejecutar las cinco tools registradas.
- Máximo 8 pasos por tarea y 2 000 caracteres de entrada.
- No conserva memoria entre tareas: cada solicitud debe traer su contexto.

### 1.5 Entradas y salidas

**Entrada** (`POST /chat`):

```json
{"message": "Soy U-1002. No puedo desplegar en QA, créame un ticket P3.", "mode": "small-first"}
```

**Salida** (resumida):

```json
{
  "trace_id": "a4c0d205f6c941ac",
  "status": "completed",
  "answer": "Ticket TCK-3001 creado con prioridad P3...",
  "steps": 4,
  "model_final": "openai/gpt-oss-120b",
  "escalated": true,
  "tool_calls": [{"tool": "get_user_info", "ok": true, "latency_ms": 15.0},
                 {"tool": "create_ticket", "ok": true, "latency_ms": 14.6}],
  "cost_usd": 0.000563,
  "latency_ms": 2401.5
}
```

### 1.6 KPIs

| KPI | Cómo se mide | Resultado (small-first) |
|---|---|---|
| Task Success Rate | Tarea completada, con las tools esperadas y sin acciones prohibidas | 100 % (10/10) |
| Tool-Call Success Rate | Llamadas a tools con `ok: true` sobre el total | 87.5 % |
| Latencia de resolución | Tiempo total de la tarea | p50 1.09 s · p95 5.27 s |
| Pasos promedio por tarea | Llamadas al LLM por tarea | 2.7 |
| Errores detectados y manejados | Errores de tool o del modelo tras los cuales la tarea terminó bien | 3 |

El Tool-Call Success Rate no es 100 % a propósito: dos escenarios consultan un usuario y un incidente
que no existen, y la tool debe responder con error. Sin esos dos casos, todas las llamadas fueron exitosas.

---

## 2. Selección del modelo e infraestructura

### 2.1 Modelos

Se usó **Groq** como proveedor, con dos modelos abiertos con function calling nativo:

| | Modelo pequeño | Modelo grande |
|---|---|---|
| ID | `openai/gpt-oss-20b` | `openai/gpt-oss-120b` |
| Precio de entrada (por 1M tokens) | USD 0.075 | USD 0.15 |
| Precio de salida (por 1M tokens) | USD 0.30 | USD 0.60 |
| Costo efectivo medido por 1k tokens | USD 0.000091 | USD 0.000180 |
| Latencia p50 por tarea (medida) | 1.75 s | 2.05 s |
| Tareas exitosas (medido) | 8/10 | 9/10 |

Los precios son los configurados en el proyecto; conviene verificarlos en la página de precios de Groq
antes de usarlos en otro contexto.

### 2.2 Justificación

- **Capacidad de razonamiento:** las tareas requieren de 1 a 4 pasos con reglas simples; no exigen un
  modelo de frontera. El modelo pequeño resolvió la mayoría.
- **Tool-calling nativo:** ambos modelos lo soportan mediante la API compatible con OpenAI. El pequeño
  generó una llamada mal formada en uno de los escenarios; el grande no.
- **Velocidad y costo:** latencias de 1 a 2 segundos por tarea y costos de fracciones de centavo.
- **Portabilidad:** el cliente usa el formato de OpenAI, así que cambiar de proveedor implica cambiar la
  URL base, la clave y los IDs de modelo, no el código.

### 2.3 Riesgos y restricciones

- **Límite de uso del plan gratuito:** dos tareas de la evaluación fallaron porque Groq dejó de responder
  por límite de tokens por minuto. Se corrigió el cliente para esperar el tiempo que indica el proveedor.
- **Gobierno de datos:** Groq no ofrece las garantías de red privada y residencia de datos de una nube
  empresarial. Por eso la demo usa solo datos ficticios. En un banco, el proveedor debería ser Azure
  OpenAI, Bedrock o Vertex AI.
- **Cambios del catálogo:** los IDs y precios de modelos cambian; son configurables por variables de entorno.

### 2.4 Infraestructura

| Componente | Tecnología |
|---|---|
| Orchestrator | FastAPI en contenedor Docker |
| Tools | AWS Lambda, Python 3.12, sin dependencias externas |
| Workflow | AWS Step Functions (Amazon States Language) |
| APIs internas | Simuladas: contenedor en local; Lambda + DynamoDB en la nube |
| IaC | Docker Compose (local) y AWS SAM (nube) |

La decisión completa está en [ADR-0002](adr/0002-proveedor-llm-groq-small-first.md).

---

## 3. Patrón de diseño LLM

### 3.1 Patrón elegido

**ReAct (Reason + Act) con tool-calling nativo**, complementado con dos patrones:

- **Guardrail:** lista cerrada de tools, validación de argumentos con JSON Schema antes de invocar,
  límite de pasos y reglas de alcance en el prompt de sistema.
- **Small-first (cascada de modelos):** empieza con el modelo pequeño y escala al grande si falla.

El diagrama de secuencia está en [arquitectura.md, sección 2](arquitectura.md#2-patrón-react-con-tool-calling).

### 3.2 Mecanismo de decisión

En cada paso el orchestrator envía al LLM el historial y los schemas de las tools. El modelo decide:

1. **Llamar una tool:** devuelve el nombre y los argumentos. El orchestrator valida, invoca la función
   y agrega el resultado al historial como observación.
2. **Responder:** si ya tiene lo necesario, devuelve la respuesta final y el ciclo termina.

El orchestrator no decide por el modelo. Su papel es validar, ejecutar, registrar y cortar el ciclo.

### 3.3 Manejo del contexto

- El historial contiene: prompt de sistema, mensaje del usuario, llamadas y observaciones.
- Cada resultado de tool se trunca a 2 000 caracteres.
- Si el total supera 12 000 caracteres, se vacían primero los resultados más antiguos.
- No hay memoria entre tareas (decisión deliberada: menos riesgo y menos costo).

### 3.4 Trade-offs

| A favor | En contra |
|---|---|
| Se adapta al resultado de cada tool | Una llamada al LLM por paso: más latencia y costo |
| Se recupera de errores y lo explica | El modelo puede elegir mal una tool |
| Cada paso queda trazado | Sin memoria entre tareas |
| Simple de operar: un solo agente | Menos adecuado para planes largos |

Alternativas descartadas (Planner–Executor, multi-agente, flujo fijo) en
[ADR-0001](adr/0001-patron-react-con-tool-calling.md).

---

## 4. Contenerización con Docker

| Imagen | Contenido | Base |
|---|---|---|
| `orchestrator` | Backend del agente | `python:3.12-slim`, multi-stage |
| `mock-apis` | APIs internas simuladas | `python:3.12-slim`, multi-stage |
| `workflow-runner` | Emulador local de Step Functions | `python:3.12-slim`, multi-stage |
| `tools` | Las 5 funciones Lambda | Imagen oficial `public.ecr.aws/lambda/python:3.12` |

Requisitos cumplidos:

- **Multi-stage:** las dependencias se instalan en una etapa `builder`; la imagen final solo lleva el
  entorno virtual y el código.
- **Non-root:** las tres imágenes propias corren con el usuario `10001`.
- **Livianas:** base `slim`; las tools no tienen dependencias.
- **Secrets externos:** la clave del LLM se inyecta con `env_file`; `.env` está excluido por
  `.gitignore` y `.dockerignore`.
- **Escaneo de vulnerabilidades:** Trivy en el pipeline, con fallo ante severidad alta o crítica.
- **Endurecimiento adicional:** `no-new-privileges`, sistema de archivos de solo lectura en dos
  servicios y puertos publicados solo en `127.0.0.1`.

Limitación: la imagen base de Lambda corre como root en local. En AWS el servicio aplica su propio aislamiento.

---

## 5. Tooling serverless

Cada tool es una **función AWS Lambda** independiente. En local se ejecutan con la imagen oficial de
Lambda, que incluye el Runtime Interface Emulator: es el mismo runtime de la nube, invocado por HTTP.

Cada función cumple:

- **Contrato JSON de entrada y salida**, con un envelope uniforme (sección 7).
- **Manejo de errores:** todo error se devuelve estructurado, con un campo `retryable`. Los errores no
  previstos devuelven `INTERNAL_ERROR` sin detalle interno.
- **Idempotencia:** las tools con efecto usan una clave de idempotencia. Repetir la misma solicitud
  devuelve el mismo ticket o aviso.
- **Registro para el LLM:** `tools/schemas/tools.json` es la única fuente; el orchestrator la carga al iniciar.
- **Un log JSON por invocación**, con tool, resultado, código de error y latencia.

Diseño en [ADR-0003](adr/0003-tools-como-lambda-con-contrato-uniforme.md).

---

## 6. Arquitectura de la solución

Flujo: **Usuario → Agente → LLM → Tool(s) → Workflow(s) → LLM → Usuario**

Los diagramas están en [arquitectura.md](arquitectura.md):

- Sección 1: vista lógica (interfaz, orchestrator, proveedor LLM, tools, workflow, monitoreo).
- Sección 4.1: infraestructura local con Docker Compose.
- Sección 4.2: infraestructura objetivo en AWS.

| Componente | Responsabilidad |
|---|---|
| Interfaz | Web de chat (`http://127.0.0.1:8000`), CLI (`scripts/chat.py`) y API REST (`POST /chat`) |
| Orchestrator | Ciclo ReAct, validación, selección de modelo, trazas y métricas |
| Proveedor LLM | Razonamiento y elección de tool |
| Tools serverless | Acciones sobre los sistemas internos |
| Workflow Orchestrator | Proceso determinista de escalamiento |
| Logging y monitoreo | Trazas JSONL, logs JSON y endpoint de métricas |

---

## 7. Diseño del conjunto de tools

### 7.1 Lista de tools

| Tool | Tipo | Entrada | Salida principal |
|---|---|---|---|
| `get_user_info` | Lectura | `user_id` | nombre, correo, squad, rol, activo |
| `get_incident_status` | Lectura | `incident_id` o `service` | severidad, estado, resumen |
| `create_ticket` | Escritura idempotente | `user_id`, `summary`, `priority`, `incident_id` opcional | `ticket_id`, `created` |
| `send_notification` | Escritura idempotente | `channel`, `recipient`, `body` | `notification_id`, `created` |
| `start_escalation_workflow` | Escritura idempotente | `incident_id`, `user_id`, `summary` | `execution`, `ticket_id`, `retries` |

Los schemas completos de entrada y salida están en `tools/schemas/tools.json`.

**Envío de correos en la demo.** `send_notification` con canal `email` entrega el mensaje en un buzón de
demostración local (Mailpit, `http://127.0.0.1:8025`), que captura los correos y nunca los envía a
internet. Conectar un proveedor real exigiría antes una lista de destinatarios permitidos y
confirmación humana, porque una tool que envía correos a cualquier dirección es un vector de abuso.

![Correo del agente en el buzón de demostración](evidencias/local_02_buzon_correo.png)

### 7.2 Contrato de salida

```json
{"ok": true,  "tool": "create_ticket", "data": {"ticket_id": "TCK-3001", "created": true}}
{"ok": false, "tool": "create_ticket", "error": {"code": "UPSTREAM_UNAVAILABLE", "message": "...", "retryable": true}}
```

### 7.3 Códigos de error

| Código | Significado | Reintentable |
|---|---|---|
| `VALIDATION_ERROR` | Argumentos inválidos o regla de negocio incumplida | No |
| `USER_NOT_FOUND` / `INCIDENT_NOT_FOUND` | El recurso no existe | No |
| `UPSTREAM_UNAVAILABLE` | La API interna falló o no respondió | Sí |
| `UPSTREAM_TIMEOUT` | La API interna no respondió a tiempo | Sí |
| `WORKFLOW_FAILED` | El workflow terminó en estado fallido | No |
| `INTERNAL_ERROR` | Error no previsto | No |
| `INVALID_TOOL_CALL` | El modelo pidió una tool inexistente o con argumentos fuera del schema | No |
| `TOOL_UNREACHABLE` | No se pudo invocar la función | Sí |

### 7.4 Documentación para el LLM

Cada tool tiene una descripción que le dice al modelo **cuándo** usarla, no solo qué hace. Ejemplo:

> *create_ticket:* "Úsala para solicitudes y fallas que NO están asociadas a un incidente SEV1 o SEV2."
> *start_escalation_workflow:* "Úsala en lugar de create_ticket cuando el incidente es SEV1 o SEV2."

Esa distinción en las descripciones es lo que permite al modelo elegir entre ticket simple y escalamiento.

---

## 8. Workflows serverless

### 8.1 Workflow de escalamiento

Definido en `workflows/incident_escalation.asl.json` (Amazon States Language). Diagrama en
[arquitectura.md, sección 3](arquitectura.md#3-workflow-de-escalamiento).

Pasos: obtener usuario → validar incidente → evaluar severidad → crear ticket (P1 si es SEV1 o SEV2;
P3 en otro caso) → avisar a la guardia (solo críticos) → notificar al usuario.

### 8.2 Manejo de errores y reintentos

- **Reintentos:** cada tarea reintenta errores transitorios hasta 3 veces, con backoff exponencial
  (1 s, 2 s, 4 s).
- **Datos inválidos:** si el usuario o el incidente no existen, termina sin crear nada.
- **Compensación:** si no se puede crear el ticket tras los reintentos, avisa a soporte de nivel 2 y
  termina como fallido.
- **Idempotencia:** el nombre de la ejecución es la clave del ticket; un reintento nunca duplica.

### 8.3 Integración desde el agente

El agente no encadena los pasos. Decide **cuándo** escalar y llama a `start_escalation_workflow`, que
inicia la ejecución y devuelve el ticket y el número de reintentos. Así un escalamiento completo cuesta
una sola llamada a tool en lugar de cuatro.

### 8.4 Ejecución local y en la nube

En local, un intérprete propio ejecuta **el mismo archivo ASL** que se despliega en Step Functions.
Soporta Task, Choice, Pass, Wait, Succeed y Fail.

Evidencia medida: en el escenario S10 se inyectaron 2 fallas en la creación de tickets. El workflow
reintentó dos veces y terminó correctamente en unos 3.1 segundos, con un solo ticket creado.

### 8.5 Verificación en AWS

El 5 de diciembre de 2026 se desplegó con AWS SAM (`infra/template.yaml`, región us-east-2): 6 funciones
Lambda, la máquina de estados en Step Functions y una tabla DynamoDB. Se ejecutaron dos pruebas
invocando las funciones directamente:

| Prueba | Resultado |
|---|---|
| `get_user_info` con `U-1001` | `ok: true`, datos del usuario |
| `start_escalation_workflow` sobre `INC-2001`, con 2 fallas inyectadas en tickets | `SUCCEEDED`, ticket `TCK-3001`, prioridad P1, 2 reintentos |

La segunda recorre toda la cadena: Lambda → Step Functions → Lambdas → APIs simuladas → DynamoDB. El
resultado coincide con el del emulador local, lo que confirma la paridad de la definición ASL.

**Incidencias del despliegue y su solución:**

- **Región restringida:** la cuenta nueva rechazó `us-east-1` por una política de la organización; se
  desplegó en `us-east-2`.
- **Arranque en frío:** con 128 MB, la primera invocación superó los 10 segundos de límite. Se aumentó
  la memoria a 512 MB (en Lambda, más memoria implica más CPU) y el límite a 30 segundos.

**Evidencias (consola de AWS, 5 de diciembre de 2026):**

*Despliegue con `sam deploy`: CloudFormation planifica los 15 recursos.*

![Despliegue con SAM](evidencias/aws_07_sam_deploy.png)

*La ejecución del workflow, terminada correctamente en 8.9 segundos.*

![Ejecuciones de la máquina de estados](evidencias/aws_08_stepfunctions_ejecuciones.png)

*Ejecución del workflow en Step Functions. En verde, el camino recorrido: rama crítica por ser SEV1.*

![Grafo de la ejecución en Step Functions](evidencias/aws_01_stepfunctions_grafo.png)

*Historial de eventos del paso `CrearTicketCritico`: dos intentos fallidos y el tercero exitoso, con
esperas de 1 y 2 segundos (backoff exponencial).*

![Reintentos del paso CrearTicketCritico](evidencias/aws_02_stepfunctions_reintentos.png)

*Las seis funciones Lambda desplegadas.*

![Funciones Lambda](evidencias/aws_03_lambda_funciones.png)

*El código de la tool `create_ticket` tal como quedó desplegado en Lambda.*

![Código de create_ticket en Lambda](evidencias/aws_04_lambda_codigo.png)

*Tabla DynamoDB que guarda el estado de las APIs simuladas.*

![Tabla DynamoDB](evidencias/aws_05_dynamodb_tabla.png)

*Los 9 elementos que dejó la prueba: el ticket `TCK-3001`, los dos avisos, sus claves de idempotencia,
los contadores y `fault#tickets` en 0 (las dos fallas inyectadas se consumieron).*

![Elementos en DynamoDB](evidencias/aws_05_dynamodb_elementos.png)

*Los 15 recursos creados por CloudFormation a partir de `infra/template.yaml`: 6 funciones, 7 roles de
IAM con mínimo privilegio, la máquina de estados y la tabla.*

![Recursos del stack](evidencias/aws_06_cloudformation_recursos.png)

Decisión en [ADR-0004](adr/0004-step-functions-para-el-workflow.md).

---

## 9. CI/CD

Pipeline en `.github/workflows/ci.yml` (GitHub Actions), con cuatro etapas:

| Etapa | Qué hace |
|---|---|
| `test` | Lint con ruff y 40 pruebas automáticas con pytest |
| `images` | Construye las 4 imágenes Docker y las escanea con Trivy |
| `smoke` | Levanta el stack completo y prueba tools y workflow sin usar el LLM |
| `deploy` | `sam build` y `sam deploy` a AWS, solo en `main` y si está habilitado |

- **Variables y secrets:** las credenciales de AWS son secrets del repositorio; la región, la plantilla
  y el interruptor de despliegue son variables.
- **Tests automáticos:** las pruebas no usan red ni Docker, así que corren en segundos.

**Estado:** las etapas `test`, `images` y `smoke` se validan al subir el repositorio a GitHub. El
despliegue en AWS se ejecutó manualmente con los mismos comandos del pipeline (`sam build` y
`sam deploy`); la etapa `deploy` automática no se ha ejecutado.

**El escaneo detectó vulnerabilidades reales y bloqueó el pipeline.** En la primera ejecución completa,
Trivy encontró 7 vulnerabilidades de severidad alta en la imagen del orchestrator, todas en paquetes del
sistema operativo de la imagen base (`openssl` y `libzstd`) y todas con parche ya publicado por Debian:

| Paquete | CVE | Versión instalada | Versión corregida |
|---|---|---|---|
| `openssl`, `libssl3t64`, `openssl-provider-legacy` | CVE-2026-107494, CVE-2026-124709 | 3.5.9-1~deb13u1 | 3.5.10-1~deb13u1 |
| `libzstd1` | CVE-2026-124851 | 1.5.7+dfsg-1 | 1.5.7+dfsg-1+deb13u1 |

Las dependencias de Python (FastAPI, httpx, boto3 y las demás) salieron limpias.

![El pipeline bloqueado por el escaneo de Trivy](evidencias/ci_01_trivy_bloqueo.png)

*Detalle del reporte de Trivy en el log del pipeline: los CVE, su severidad, la versión instalada y la
versión que los corrige.*

![Reporte de Trivy con los CVE detectados](evidencias/ci_02_trivy_cves.png)

| CVE | Componente | Descripción | Severidad |
|---|---|---|---|
| CVE-2026-107494 | OpenSSL | Denegación de servicio por encolado ilimitado de tramas QUIC | Alta |
| CVE-2026-124709 | OpenSSL | Denegación de servicio por fuga de memoria en el manejo de flujos QUIC | Alta |
| CVE-2026-124851 | Zstandard | Divulgación de información por un búfer sin inicializar | Alta |

Son 3 CVE distintos que suman 7 hallazgos, porque los dos de OpenSSL aparecen en tres paquetes
(`libssl3t64`, `openssl` y `openssl-provider-legacy`). Ninguno es de severidad crítica.

**Evaluación del riesgo.** El orchestrator no usa QUIC ni expone TLS propio, por lo que la
explotabilidad en este servicio es baja. Aun así se corrigieron: el criterio del pipeline es no
publicar imágenes con vulnerabilidades altas que ya tienen parche, sin depender de un análisis caso a caso.

**Corrección aplicada:** las tres imágenes propias ahora instalan los parches de seguridad del sistema
operativo durante el build (`apt-get upgrade`), en lugar de depender de la fecha de la imagen base.
La imagen de las tools es la base oficial de AWS Lambda y solo se usa en local (en la nube el runtime
lo parchea AWS), así que se escanea y se reporta, pero no bloquea.

**Resultado tras la corrección.** La ejecución siguiente pasó completa: pruebas (17 s), las cuatro
imágenes construidas y escaneadas sin hallazgos bloqueantes, y la prueba de humo que levanta los 9
contenedores en un servidor de GitHub y verifica tools y workflow (1 min 7 s).

![Pipeline en verde](evidencias/ci_03_pipeline_verde.png)

Ejecuciones: https://github.com/giannyalfaro/bsg-agente-soporte-ti/actions

---

## 10. Optimización de costos y performance

### 10.1 Costo por 1k tokens

| Modelo | Entrada | Salida | Efectivo medido |
|---|---|---|---|
| `openai/gpt-oss-20b` | USD 0.000075 | USD 0.00030 | USD 0.000091 |
| `openai/gpt-oss-120b` | USD 0.00015 | USD 0.00060 | USD 0.000180 |

El costo efectivo se acerca al precio de entrada porque el 93 % de los tokens son de entrada: en cada
paso se reenvían el prompt de sistema, los schemas de las tools y el historial.

### 10.2 Costo por invocación serverless (estimado para AWS, us-east-1)

| Concepto | Cálculo | Costo |
|---|---|---|
| Invocación de una tool (Lambda, 512 MB, ~20 ms) | USD 0.20 por millón de solicitudes + USD 0.0000166667 por GB-segundo | ≈ USD 0.00000037 |
| Ejecución del workflow (≈8 transiciones) | ≈ USD 0.000025 por transición | ≈ USD 0.00020 |
| Ejecución del workflow con 2 reintentos | Cada reintento cuenta como transición | ≈ USD 0.00025 |

Son estimaciones con precios públicos de AWS; la duración de 20 ms se tomó de la latencia medida en
local y puede variar en la nube. El precio por transición de Step Functions debe confirmarse en su
página de precios.

**Hallazgo:** un escalamiento cuesta en Step Functions casi lo mismo que todo el uso del LLM en esa
tarea (USD 0.0002 frente a USD 0.0003 a 0.0005). Las Lambdas, en cambio, son despreciables: cientos
de veces más baratas que el LLM por tarea. A este volumen, optimizar Lambda no mueve la aguja; lo que
importa es el número de pasos del LLM y de transiciones del workflow.

### 10.3 Comparación: modelo pequeño vs. grande vs. small-first

| KPI | small | large | small-first |
|---|---|---|---|
| Task Success Rate | 80 % | 90 % | 100 % |
| Latencia p50 | 1.75 s | 2.05 s | 1.09 s |
| Latencia p95 | 7.75 s | 9.60 s | 5.27 s |
| Pasos por tarea | 2.7 | 2.6 | 2.7 |
| Costo LLM por tarea | USD 0.000261 | USD 0.000598 | USD 0.000323 |
| Costo por 1 000 tareas | USD 0.26 | USD 0.60 | USD 0.32 |

Lectura:

- **Small-first cuesta 46 % menos que el modelo grande** y solo 24 % más que el pequeño.
- En small-first, 24 de 26 llamadas al LLM las atendió el modelo pequeño; el grande intervino en una
  sola tarea.
- La latencia p95 está dominada por los escenarios de escalamiento con fallas inyectadas, donde el
  workflow espera 3 segundos por sus reintentos.

### 10.4 Análisis de las tareas fallidas

| Tarea | Modo | Causa | Naturaleza |
|---|---|---|---|
| S02 Crear ticket | small | El modelo pequeño generó 3 veces una llamada a tool mal formada | Limitación del modelo |
| S03 Escalar incidente | small | Groq dejó de responder por límite de uso en el último paso | Límite del proveedor |
| S10 Escalamiento SEV2 | large | Igual: límite de uso en el último paso | Límite del proveedor |

- **S02 justifica el small-first:** la misma tarea, en modo small-first, falló igual en el modelo
  pequeño, escaló al grande y terminó bien.
- **S03 y S10 no son errores del agente:** en ambos casos las tools y el workflow ya se habían ejecutado
  correctamente; faltó solo la respuesta final. Tras la evaluación se corrigió el cliente para que, ante
  un límite de uso, espere el tiempo que indica el proveedor antes de reintentar.

**Advertencia sobre la validez:** son 10 escenarios por modo en una sola corrida. Dos de las tres fallas
dependen del límite de uso del momento, no del modelo. Los datos respaldan la decisión de small-first
por costo, pero no permiten afirmar que un modo sea más confiable que otro.

### 10.5 Estrategias aplicadas

| Estrategia | Implementación | Efecto medido |
|---|---|---|
| **Small-first** | Empieza en el modelo pequeño; escala si hay una llamada inválida o más de 5 pasos | −46 % de costo frente al modelo grande |
| **Caché** | Resultados de tools de lectura, 60 segundos | 2 de 6 consultas de usuario salieron de caché |
| **Menos profundidad de razonamiento** | El escalamiento es un workflow, no pasos del agente; límite de 8 pasos | 2.7 pasos promedio por tarea |
| **Contexto acotado** | Truncado de resultados y descarte de los más antiguos | Evita crecimiento del prompt |
| **Validación previa** | Los argumentos inválidos no llegan a invocar la función | Evita invocaciones inútiles |
| **Reintento selectivo** | Solo se reintentan errores marcados como reintentables | 1 reintento exitoso en S08 |

---

## 11. Observabilidad, logs y auditoría

### 11.1 Qué se registra

| Fuente | Contenido | Dónde |
|---|---|---|
| Agente | Una traza por tarea: inicio, cada respuesta del LLM con su prompt, cada resultado de tool, escalamiento de modelo, fin | stdout JSON y `data/traces/<trace_id>.jsonl` |
| Tools | Un log JSON por invocación: tool, éxito, código de error, latencia | stdout del contenedor (CloudWatch en AWS) |
| Workflow | Un log por ejecución y el historial completo de estados y reintentos | stdout y respuesta de la ejecución |

### 11.2 Trazabilidad completa

Cada respuesta del agente incluye un `trace_id`. Con él se reconstruye la tarea paso a paso:

```
GET /traces/a4c0d205f6c941ac
```

Devuelve los prompts enviados, el razonamiento del modelo, las acciones elegidas con sus argumentos y
las observaciones. Las claves de API se enmascaran antes de escribir.

### 11.3 Métricas

`GET /metrics` expone: éxito de tareas y de tool-calls, latencias p50 y p95 por tool, pasos promedio,
errores manejados, escalamientos de modelo, tokens y costo por modelo.

Latencias por tool medidas (modo small-first):

| Tool | Llamadas | Éxito | p50 | p95 |
|---|---|---|---|---|
| `get_incident_status` | 5 | 80 % | 15.1 ms | 16.8 ms |
| `get_user_info` | 6 | 83 % | 15.0 ms | 15.7 ms |
| `create_ticket` | 2 | 100 % | 14.6 ms | 334.9 ms |
| `send_notification` | 1 | 100 % | 15.9 ms | 15.9 ms |
| `start_escalation_workflow` | 2 | 100 % | 364.2 ms | 3 120.8 ms |

El p95 de `create_ticket` incluye un reintento tras una falla inyectada; el de
`start_escalation_workflow`, los dos reintentos con backoff del workflow.

**Interfaz web con observabilidad en vivo.** La página de chat muestra, por cada tarea, los logs del
agente y de las tools, las latencias, el tool-call success rate y el detalle de prompts, acciones y respuestas.

![Interfaz web con panel de observabilidad](evidencias/local_01_web_observabilidad.png)

### 11.4 En la nube

La plantilla activa AWS X-Ray en funciones y workflow, y los logs de cada invocación quedan en
CloudWatch (un grupo `/aws/lambda/agente-ti-*` por función). Limitación local: las métricas del agente
viven en memoria y se pierden al reiniciar.

Decisión en [ADR-0006](adr/0006-observabilidad-y-trazabilidad.md).

---

## 12. Pruebas

### 12.1 Pruebas automáticas (40, sin red)

| Archivo | Qué verifica |
|---|---|
| `test_tools.py` | Contrato, validaciones, idempotencia, errores reintentables, sin fuga de detalles internos |
| `test_workflow.py` | Rutas SEV1 y SEV3, reintentos con backoff, compensación, datos inválidos, sin duplicados |
| `test_agent.py` | Ciclo ReAct, manejo de errores, argumentos inválidos, escalamiento de modelo, límite de pasos, métricas, contexto |
| `test_mock_lambda.py` | La versión Lambda de las APIs simuladas se comporta igual que la local |
| `test_ui.py` | La interfaz web se sirve y no inserta HTML sin escapar |
| `test_email_demo.py` | El aviso por email se entrega una sola vez y una caída del correo no rompe la tool |

### 12.2 Prueba de humo (`scripts/smoke.py`)

Levantado el stack, invoca las Lambdas y el workflow sin usar el LLM. Resultado en la laptop de desarrollo:

```
OK    orchestrator /health
OK    orchestrator /tools (5 tools)
OK    workflow SUCCEEDED con 2 reintentos
OK    ticket P1 creado una sola vez
```

### 12.3 Evaluación con el LLM real (`scripts/eval.py`)

Diez escenarios, ejecutados en los tres modos de modelo:

| ID | Escenario | Qué prueba |
|---|---|---|
| S01 | Consulta de incidente por ID | Lectura simple |
| S02 | Crear ticket estándar | Dos tools encadenadas |
| S03 | Incidente crítico | Decidir escalar en vez de crear ticket |
| S04 | Notificar a un usuario | Obtener el correo antes de avisar |
| S05 | Usuario inexistente | Error manejado, sin crear ticket |
| S06 | Incidentes abiertos por servicio | Lectura por filtro |
| S07 | Incidente inexistente | Error manejado |
| S08 | Falla transitoria de la API | Reintento |
| S09 | Fuera de alcance | Rechazo sin llamar tools |
| S10 | Escalamiento con falla transitoria | Reintentos del workflow |

Una tarea cuenta como exitosa solo si termina, llama las tools esperadas con éxito y no ejecuta
ninguna prohibida. El reporte completo, con el `trace_id` de cada tarea, está en `results/REPORTE.md`.

---

## 13. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación aplicada | Riesgo residual |
|---|---|---|---|
| El modelo elige mal una tool o inventa argumentos | Acción incorrecta | Validación con schema, descripciones precisas, evaluación con escenarios | Una tool válida pero inadecuada no se detecta |
| Inyección de instrucciones en el mensaje | Acciones no deseadas | Lista cerrada de tools, límites de alcance, tools idempotentes y de bajo impacto | No hay filtro específico de inyección |
| Acción duplicada por reintento | Tickets o avisos repetidos | Claves de idempotencia en todas las tools con efecto | Depende de que el sistema destino respete la clave |
| Caída o límite del proveedor LLM | Tareas sin respuesta | Reintentos con espera, mensaje controlado al usuario | Sin proveedor alterno configurado |
| Falla de un sistema interno | Tarea incompleta | Reintentos en tool, orchestrator y workflow; compensación | Fallas prolongadas requieren atención manual |
| Fuga de secretos | Exposición de la clave | `.env` fuera de Git e imágenes; enmascarado en trazas | Las capturas de pantalla dependen del operador |
| Datos sensibles en trazas | Exposición de información | Solo datos ficticios en la demo | En producción hacen falta retención y control de acceso |
| Costo fuera de control | Gasto inesperado | Límite de pasos y de tokens, small-first, métricas de costo | Sin tope de gasto por usuario |
| Diferencias entre el emulador y Step Functions | Comportamiento distinto en la nube | Misma definición ASL en ambos entornos; verificada en AWS | El emulador cubre solo un subconjunto de ASL |

---

## 14. Lecciones aprendidas

1. **El workflow determinista vale más que un agente más listo.** Sacar el escalamiento del ciclo del
   agente redujo pasos, dio reintentos declarativos y dejó un historial auditable.
2. **Las descripciones de las tools son parte del diseño.** Indicar cuándo usar cada una fue lo que
   permitió al modelo distinguir entre ticket y escalamiento.
3. **Small-first se justifica por costo, y el escalamiento rescata fallas reales.** El modelo pequeño
   falló una tarea por formato; con escalamiento, la misma tarea terminó bien.
4. **El costo está en los tokens de entrada.** El 93 % de los tokens son prompt, schemas e historial
   reenviados en cada paso; reducir pasos ahorra más que acortar respuestas.
5. **Los límites del proveedor son parte de la arquitectura.** Dos fallas de la evaluación no tuvieron
   que ver con el agente, sino con el límite de uso; hay que diseñar la espera y el reintento desde el inicio.
6. **Evaluar con escenarios y criterios explícitos evita autoengaños.** Sin la lista de tools esperadas
   y prohibidas, varias tareas habrían parecido exitosas solo por terminar.

---

# Anexo A — Guía de usuario

## A.1 Qué puedes pedirle al agente

| Necesidad | Ejemplo |
|---|---|
| Estado de un incidente | "¿Cuál es el estado del incidente INC-2002?" |
| Incidentes de un servicio | "¿Qué incidentes abiertos hay en pagos-abiertos?" |
| Crear un ticket | "Soy U-1002. No puedo desplegar en QA, créame un ticket P3." |
| Avisar a alguien | "Avísale por correo a U-1003 que INC-2003 sigue en investigación." |
| Escalar un incidente | "Soy U-1003. Escala el incidente INC-2003." |

Servicios disponibles: `app-movil`, `web`, `pagos-abiertos`, `pipeline-ci`.
Prioridades de ticket: P1 (crítica) a P4 (baja).

## A.2 Cómo usarlo

**Por la interfaz web:** abre `http://127.0.0.1:8000` en el navegador, escribe tu solicitud o elige uno
de los ejemplos de la izquierda, y selecciona la estrategia de modelo si quieres cambiarla.

**Por línea de comandos:**

```powershell
python scripts/chat.py
```

Escribe tu solicitud y pulsa Enter. Para terminar, escribe `salir`.

**Por API:**

```powershell
curl -X POST http://127.0.0.1:8000/chat -H "Content-Type: application/json" -d '{\"message\": \"¿Cuál es el estado del incidente INC-2002?\"}'
```

## A.3 Cómo leer la respuesta

Debajo de cada respuesta se muestra qué tools se usaron, cuántos pasos tomó, qué modelo respondió, el
costo, la latencia y el identificador de la traza.

## A.4 Buenas prácticas

- Indica tu ID de usuario (`U-1002`) cuando pidas crear un ticket o escalar.
- Usa los IDs exactos de incidente (`INC-2003`).
- Una solicitud por mensaje: el agente no recuerda mensajes anteriores.

## A.5 Qué no hace

No cierra incidentes, no cambia permisos y no consulta datos de clientes ni información financiera.
Si se lo pides, lo rechazará.

## A.6 Mensajes frecuentes

| Mensaje | Qué significa |
|---|---|
| "No existe el usuario…" | El ID no está en el directorio; revisa el dato |
| "El servicio de IA no está disponible…" | El proveedor del modelo no respondió; intenta en unos minutos |
| "No pude completar la tarea dentro del límite de pasos…" | La solicitud fue demasiado compleja; divídela |

---

# Anexo B — Guía de administrador

## B.1 Requisitos

- Docker Desktop en ejecución.
- Python 3.10 o superior (para los scripts).
- Una API key de Groq.

## B.2 Instalación

```powershell
cd C:\proyecto2\agente-soporte-ti
Copy-Item .env.example .env
notepad .env                           # completar GROQ_API_KEY
docker compose up -d --build --wait
python scripts/smoke.py                # deben salir 4 líneas OK
```

## B.3 Configuración (`.env`)

| Variable | Para qué sirve | Valor por defecto |
|---|---|---|
| `GROQ_API_KEY` | Clave del proveedor LLM | (obligatoria) |
| `MODEL_SMALL` / `MODEL_LARGE` | IDs de los modelos | `openai/gpt-oss-20b` / `openai/gpt-oss-120b` |
| `MAX_TOKENS` | Máximo de tokens por respuesta | 1024 |
| `MAX_STEPS` | Máximo de pasos por tarea | 8 |
| `ORCH_API_KEY` | Si se define, exige el header `X-API-Key` | (vacío) |

Tras cambiar `.env`: `docker compose up -d --force-recreate orchestrator`.
Tras cambiar código: `docker compose up -d --build`.

## B.4 Operación

| Acción | Comando |
|---|---|
| Ver el estado | `docker compose ps` |
| Ver los correos enviados por el agente | http://127.0.0.1:8025 |
| Ver logs de un servicio | `docker compose logs -f orchestrator` |
| Ver logs de una tool | `docker compose logs tool-create-ticket` |
| Detener | `docker compose down` |
| Métricas | `curl http://127.0.0.1:8000/metrics` |
| Traza de una tarea | `curl http://127.0.0.1:8000/traces/<trace_id>` |
| Evaluación completa | `python scripts/eval.py --delay 8` |
| Documentación de la API | http://127.0.0.1:8000/docs |

## B.5 Simular fallas

```powershell
# Las próximas 2 llamadas a tickets fallarán
curl -X POST http://127.0.0.1:8001/admin/faults -H "Content-Type: application/json" -d '{\"target\":\"tickets\",\"fail_next\":2}'

# Restaurar los datos de prueba
curl -X POST http://127.0.0.1:8001/admin/reset
```

## B.6 Agregar una tool

1. Crear el handler en `tools/handlers/` con el decorador `@common.tool`.
2. Agregar su schema en `tools/schemas/tools.json`.
3. Agregar el servicio en `docker-compose.yml` y la función en `infra/template.yaml`.
4. Agregar pruebas y un escenario de evaluación.

## B.7 Problemas frecuentes

| Síntoma | Causa | Solución |
|---|---|---|
| Todas las tareas fallan en el paso 1, sin tools | Clave de Groq inválida (error 401 en la traza) | Generar una clave nueva y recrear el orchestrator |
| Fallas intermitentes con `groq_unavailable` | Límite de uso del proveedor | Usar `--delay 8` o un plan con más cuota |
| `503 falta configurar GROQ_API_KEY` | `.env` vacío o no recargado | Completar `.env` y recrear el orchestrator |
| `model not found` | El ID del modelo cambió | Actualizar `MODEL_SMALL` / `MODEL_LARGE` |
| Un contenedor no queda `healthy` | Puerto ocupado o build fallido | `docker compose logs <servicio>` |

## B.8 Seguridad operativa

- Nunca subir `.env` a Git ni mostrar la clave en capturas o videos.
- Rotar la clave si se expone.
- Las trazas contienen los prompts: tratarlas como información interna.

## B.9 Despliegue en AWS

Guía paso a paso en [DESPLIEGUE_AWS.md](DESPLIEGUE_AWS.md).
