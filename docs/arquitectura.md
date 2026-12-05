# Arquitectura de solución e infraestructura

## 1. Vista lógica

Flujo: **Usuario → Agente → LLM → Tool(s) → Workflow(s) → LLM → Usuario**

```mermaid
flowchart LR
    U["Usuario<br/>Web · CLI · API REST"] --> O
    subgraph AG["Agente"]
        O["Orchestrator<br/>FastAPI · ciclo ReAct"]
        R["Registro de tools<br/>JSON Schema"]
        T["Trazas y métricas"]
        O --- R
        O --- T
    end
    O <-->|"chat + tools"| L["Proveedor LLM<br/>Groq · gpt-oss-20b / 120b"]
    O -->|"invoke"| F1["get_user_info"]
    O -->|"invoke"| F2["get_incident_status"]
    O -->|"invoke"| F3["create_ticket"]
    O -->|"invoke"| F4["send_notification"]
    O -->|"invoke"| F5["start_escalation_workflow"]
    subgraph SL["Tools serverless · AWS Lambda"]
        F1
        F2
        F3
        F4
        F5
    end
    F5 -->|"StartExecution"| W["Workflow Orchestrator<br/>Step Functions"]
    W -->|"Task"| F1
    W -->|"Task"| F2
    W -->|"Task"| F3
    W -->|"Task"| F4
    F1 --> A["APIs internas simuladas<br/>directorio · incidentes · tickets · avisos"]
    F2 --> A
    F3 --> A
    F4 --> A
    T --> M["Logging y monitoreo<br/>JSONL local · CloudWatch / X-Ray"]
    SL -.->|"logs"| M
    W -.->|"historial"| M
```

## 2. Patrón ReAct con tool-calling

```mermaid
sequenceDiagram
    autonumber
    participant U as Usuario
    participant O as Orchestrator
    participant L as LLM
    participant T as Tool (Lambda)
    U->>O: POST /chat (mensaje, modo)
    loop hasta respuesta final o MAX_STEPS
        O->>L: historial + schemas de tools
        L-->>O: razonamiento + tool_call, o respuesta final
        alt el LLM pide una tool
            O->>O: validar nombre y argumentos (JSON Schema)
            O->>T: invocar con argumentos
            T-->>O: envelope ok / error
            O->>O: registrar en traza, agregar observación
        else respuesta final
            O-->>U: respuesta + métricas + trace_id
        end
    end
```

**Mecanismo de decisión.** El LLM decide en cada paso si necesita una tool y cuál, a partir de las
descripciones del schema y de las reglas del prompt de sistema. El orchestrator no decide por él:
solo valida, ejecuta y devuelve la observación.

**Manejo del contexto.** El historial incluye sistema, usuario, llamadas y observaciones. Cada resultado
de tool se trunca a `MAX_TOOL_CHARS`; si el total supera `CONTEXT_BUDGET_CHARS`, se vacían primero los
resultados más antiguos. El agente no guarda memoria entre tareas.

**Small-first.** La tarea empieza en el modelo pequeño y escala al grande si el modelo genera una
llamada inválida o supera `SMALL_MAX_STEPS` pasos.

## 3. Workflow de escalamiento

```mermaid
stateDiagram-v2
    [*] --> ObtenerUsuario
    ObtenerUsuario --> ValidarIncidente
    ObtenerUsuario --> DatosInvalidos: NotFound
    ValidarIncidente --> EvaluarSeveridad
    ValidarIncidente --> DatosInvalidos: NotFound
    EvaluarSeveridad --> CrearTicketCritico: SEV1 o SEV2
    EvaluarSeveridad --> CrearTicketEstandar: otro
    CrearTicketCritico --> NotificarGuardia
    CrearTicketCritico --> NotificarFallo: reintentos agotados
    CrearTicketEstandar --> NotificarUsuario
    CrearTicketEstandar --> NotificarFallo: reintentos agotados
    NotificarGuardia --> NotificarUsuario
    NotificarGuardia --> NotificarFallo: reintentos agotados
    NotificarUsuario --> Completado
    NotificarFallo --> EscalamientoFallido
    Completado --> [*]
    EscalamientoFallido --> [*]
    DatosInvalidos --> [*]
```

- **Reintentos:** cada Task reintenta `UpstreamUnavailable` y `UpstreamTimeout` hasta 3 veces con
  backoff exponencial (1 s, 2 s, 4 s).
- **Manejo de errores:** datos inválidos terminan sin efectos; si no se puede crear el ticket, se
  avisa a soporte de nivel 2 (compensación) y la ejecución termina como fallida.
- **Idempotencia:** el nombre de la ejecución se usa como clave del ticket, así un reintento nunca
  duplica.
- **Integración:** el agente inicia el workflow con la tool `start_escalation_workflow`.

## 4. Infraestructura

### 4.1 Entorno local (demo)

```mermaid
flowchart TB
    subgraph DC["Docker Compose · red interna"]
        ORC["orchestrator :8000"]
        MOCK["mock-apis :8001"]
        MAIL["mailpit :8025<br/>buzón de demo"]
        WF["workflow-runner :8002<br/>intérprete ASL"]
        L1["tool-get-user-info"]
        L2["tool-get-incident-status"]
        L3["tool-create-ticket"]
        L4["tool-send-notification"]
        L5["tool-start-escalation-workflow"]
    end
    CLI["Navegador · scripts/chat.py · eval.py"] --> ORC
    ORC --> L1 & L2 & L3 & L4 & L5
    L5 --> WF
    WF --> L1 & L2 & L3 & L4
    L1 & L2 & L3 & L4 --> MOCK
    MOCK -->|SMTP| MAIL
    ORC -->|HTTPS| GROQ["api.groq.com"]
    ORC --> VOL[("data/traces")]
```

Los avisos por email se entregan en un buzón de demostración (Mailpit), un servidor de correo de
pruebas que captura los mensajes y no los envía a internet.

Las tools corren en la imagen base oficial de AWS Lambda, que incluye el Runtime Interface Emulator.
El workflow usa la misma definición ASL que se despliega en la nube.

### 4.2 Entorno objetivo en AWS

```mermaid
flowchart TB
    USR["Usuario"] --> APIGW["API Gateway"]
    APIGW --> ORC["Orchestrator<br/>contenedor en App Runner o ECS Fargate"]
    ORC -->|"lambda:InvokeFunction"| LAM["5 funciones Lambda"]
    LAM -->|"StartExecution"| SFN["Step Functions<br/>incident-escalation"]
    SFN --> LAM
    LAM -->|"lambda:InvokeFunction"| INT["APIs simuladas<br/>Lambda + DynamoDB"]
    ORC -->|HTTPS| LLM["Proveedor LLM"]
    SM["Secrets Manager<br/>API key del LLM"] -.-> ORC
    ORC -.-> CW["CloudWatch Logs y métricas"]
    LAM -.-> CW
    SFN -.-> CW
    LAM -.-> XR["X-Ray"]
    SFN -.-> XR
    GH["GitHub Actions"] -->|"sam deploy"| LAM
    GH -->|"imagen"| ORC
```

| Componente | Local | AWS |
|---|---|---|
| Tools | Contenedor Lambda + RIE | AWS Lambda |
| APIs simuladas | Contenedor FastAPI en memoria | Lambda + DynamoDB |
| Workflow | Intérprete ASL propio | Step Functions |
| Invocación | HTTP | `lambda:InvokeFunction` (IAM) |
| Secretos | `.env` | Secrets Manager |
| Logs y trazas | stdout JSON + JSONL | CloudWatch + X-Ray |
| IaC | `docker-compose.yml` | `infra/template.yaml` o `template-learnerlab.yaml` (SAM) |

**Estado:** el entorno local está construido y probado. En AWS se desplegaron y probaron (5 de
diciembre de 2026, región us-east-2) las 5 tools, el workflow en Step Functions y las APIs simuladas con
DynamoDB. El orchestrator sigue ejecutándose en local; API Gateway, Secrets Manager y el orchestrator
en la nube quedan como evolución futura.

## 5. Contrato de las tools

Todas responden con el mismo envelope:

```json
{"ok": true,  "tool": "create_ticket", "data": {"ticket_id": "TCK-3001", "created": true}}
{"ok": false, "tool": "create_ticket", "error": {"code": "UPSTREAM_UNAVAILABLE", "message": "...", "retryable": true}}
```

| Código | Significado | ¿Reintentable? |
|---|---|---|
| `VALIDATION_ERROR` | Argumentos inválidos o regla de negocio incumplida | No |
| `USER_NOT_FOUND` / `INCIDENT_NOT_FOUND` | El recurso no existe | No |
| `UPSTREAM_UNAVAILABLE` | La API interna respondió 5xx o no se pudo conectar | Sí |
| `UPSTREAM_TIMEOUT` | La API interna no respondió a tiempo | Sí |
| `WORKFLOW_FAILED` | El workflow terminó en estado fallido | No |
| `INTERNAL_ERROR` | Error no previsto (sin detalle interno) | No |
| `INVALID_TOOL_CALL` | Lo genera el orchestrator: tool inexistente o argumentos fuera del schema | No |
| `TOOL_UNREACHABLE` | Lo genera el orchestrator: no se pudo invocar la función | Sí |

Los schemas de entrada y salida de cada tool están en `tools/schemas/tools.json`.
