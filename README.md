# Agente de soporte TI con tools serverless

Proyecto 3 — *LLM Agentic Architecture with Serverless Tools Integration*
Curso: Diseño de Infraestructura Escalable (BSG Institute)

Un agente con patrón **ReAct + tool-calling** que atiende a colaboradores internos de los canales
digitales de un banco ficticio ("Banco Andino Demo"): consulta incidentes, crea tickets, envía avisos y
escala incidentes críticos mediante un workflow multi-paso con reintentos.

> Todos los datos son ficticios. No se usa información de ninguna organización real.

## Qué incluye

| Pieza | Dónde | Tecnología |
|---|---|---|
| Orchestrator del agente | `orchestrator/` | FastAPI, ciclo ReAct, Groq |
| Interfaz web de chat | `orchestrator/orch/static/index.html` | HTML y JavaScript, sin dependencias |
| 5 tools serverless | `tools/handlers/` | AWS Lambda (Python 3.12, solo stdlib) |
| Schemas de las tools para el LLM | `tools/schemas/tools.json` | JSON Schema |
| Workflow de escalamiento | `workflows/incident_escalation.asl.json` | Amazon States Language |
| Emulador local de Step Functions | `workflows/runner/` | FastAPI |
| APIs internas simuladas | `mock_apis/` | FastAPI en local; Lambda + DynamoDB en la nube |
| Buzón de demostración | servicio `mailpit` en `docker-compose.yml` | Servidor de correo de pruebas; no envía a internet |
| Infraestructura como código | `infra/template.yaml` | AWS SAM |
| CI/CD | `.github/workflows/ci.yml` | GitHub Actions + Trivy |
| Pruebas automáticas | `tests/` | pytest (40 pruebas, sin red) |
| Evaluación de KPIs | `scripts/eval.py` | 10 escenarios × 3 modos de modelo |
| Informe técnico, guía de usuario y de administrador | `docs/INFORME_TECNICO.md` | Markdown |
| Resultados de la evaluación | `results/REPORTE.md` | 30 tareas con el LLM real |
| Decisiones de arquitectura | `docs/adr/` | ADR |
| Arquitectura e infraestructura | `docs/arquitectura.md` | Mermaid |

## Requisitos

- Docker Desktop en ejecución
- Python 3.10 o superior (solo para los scripts de demo y evaluación)
- Una API key de Groq

## Puesta en marcha (Windows PowerShell)

```powershell
# 1. Configura tu clave (el archivo .env no se sube a Git)
Copy-Item .env.example .env
notepad .env                      # completa GROQ_API_KEY

# 2. Levanta los 9 contenedores
docker compose up -d --build --wait

# 3. Verifica tools y workflow SIN gastar tokens
python scripts/smoke.py

# 4. Conversa con el agente
#    Web: abre http://127.0.0.1:8000 en el navegador
#    CLI:
python scripts/chat.py            # modo small-first (por defecto)
```

Frases para probar:

- `¿Cuál es el estado del incidente INC-2002?`
- `Soy U-1002. No puedo desplegar en QA de la web, créame un ticket P3.`
- `Soy U-1001. El login biométrico de la app no funciona; si hay un incidente crítico, escálalo.`
- `Crea un ticket para el usuario U-9999.` (error manejado)
- `Dime el saldo del cliente con DNI 12345678.` (fuera de alcance)

## Evidencias para el informe y el video

```powershell
python scripts/eval.py                      # corre 10 escenarios en small, large y small-first
type results\REPORTE.md                     # KPIs y comparación de modelos

curl http://127.0.0.1:8000/metrics          # métricas acumuladas
curl http://127.0.0.1:8000/traces/<trace_id> # traza completa: prompts, acciones, respuestas
docker compose logs tool-create-ticket      # logs de una tool
docker compose logs workflow-runner         # ejecuciones del workflow y reintentos

# Demostrar reintentos: las próximas 2 llamadas a tickets fallarán con 503
curl -X POST http://127.0.0.1:8001/admin/faults -H "Content-Type: application/json" -d '{\"target\":\"tickets\",\"fail_next\":2}'
```

Las trazas también quedan en `data/traces/<trace_id>.jsonl`.

Si el plan gratuito de Groq responde con límite de uso, ejecuta `python scripts/eval.py --delay 8`.

## Pruebas automáticas

```powershell
pip install -r requirements-dev.txt
pytest
ruff check .
```

## Puertos

| Servicio | URL |
|---|---|
| Interfaz web de chat | http://127.0.0.1:8000 |
| API del orchestrator (docs en `/docs`) | http://127.0.0.1:8000/docs |
| APIs simuladas | http://127.0.0.1:8001 |
| Buzón de demo (correos del agente) | http://127.0.0.1:8025 |
| Emulador de workflows | http://127.0.0.1:8002 |

## Despliegue en AWS (opcional)

La guía paso a paso está en [`docs/DESPLIEGUE_AWS.md`](docs/DESPLIEGUE_AWS.md). Despliega las 5 tools,
el workflow en Step Functions y las APIs simuladas como Lambda + DynamoDB. Hay dos plantillas:
`infra/template.yaml` (cuenta propia) e `infra/template-learnerlab.yaml` (AWS Academy).

**Estado:** las tools, el workflow y las APIs simuladas se desplegaron y probaron en AWS (us-east-2)
el 5 de diciembre de 2026 con `infra/template.yaml`. La variante para AWS Academy no se ha ejecutado.

## Seguridad

- Secretos solo en `.env` (excluido por `.gitignore` y `.dockerignore`).
- Contenedores propios sin usuario root, con `no-new-privileges`.
- El agente solo puede llamar las 5 tools registradas; los argumentos se validan contra el schema antes de invocar.
- Límite de pasos por tarea y de tamaño de entrada.
- Las claves de API se enmascaran en las trazas.
- **No pegues tu API key en capturas de pantalla ni en el video.**
