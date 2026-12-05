"""Emulador local de Step Functions: ejecuta la definición ASL invocando las Lambdas locales."""
import json
import os
import pathlib
import threading

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import asl

app = FastAPI(title="Workflow runner local (ASL)", version="1.0.0")

WORKFLOWS_DIR = pathlib.Path(os.environ.get("WORKFLOWS_DIR", "/workflows"))
TOOL_URL_TEMPLATE = os.environ.get(
    "TOOL_URL_TEMPLATE", "http://tool-{name}:8080/2015-03-31/functions/function/invocations")
SLEEP_SCALE = float(os.environ.get("RETRY_SLEEP_SCALE", "1.0"))
# Mismos marcadores que sustituye SAM (DefinitionSubstitutions) al desplegar en AWS.
RESOURCES = {
    "${GetUserInfoFunctionArn}": "get_user_info",
    "${GetIncidentStatusFunctionArn}": "get_incident_status",
    "${CreateTicketFunctionArn}": "create_ticket",
    "${SendNotificationFunctionArn}": "send_notification",
}
_executions = {}
_lock = threading.Lock()


class ExecutionIn(BaseModel):
    state_machine: str = Field(pattern="^[a-z_]+$")
    name: str = Field(min_length=4, max_length=80)
    input: dict


def invoke_lambda(resource, payload):
    tool = RESOURCES.get(resource)
    if tool is None:
        raise asl.TaskFailed("States.Runtime", f"recurso desconocido: {resource}")
    url = TOOL_URL_TEMPLATE.format(name=tool.replace("_", "-"))
    try:
        body = httpx.post(url, json=payload, timeout=15).json()
    except Exception as exc:
        raise asl.TaskFailed("Lambda.ServiceException", type(exc).__name__)
    if isinstance(body, dict) and "errorType" in body:  # así reporta Lambda una excepción no capturada
        raise asl.TaskFailed(body["errorType"], body.get("errorMessage", ""))
    return body


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/executions")
def start_execution(body: ExecutionIn):
    with _lock:
        if body.name in _executions:  # idempotente por nombre, igual que Step Functions
            return _executions[body.name]
    path = WORKFLOWS_DIR / f"{body.state_machine}.asl.json"
    if not path.exists():
        raise HTTPException(404, "máquina de estados no encontrada")
    result = asl.execute(json.loads(path.read_text(encoding="utf-8")), body.input, invoke_lambda,
                         name=body.name, sleep_scale=SLEEP_SCALE)
    print(json.dumps({"event": "workflow_execution", "name": body.name, "status": result["status"],
                      "error": result["error"], "duration_ms": result["duration_ms"],
                      "retries": sum(1 for h in result["history"] if h["type"] == "Retry")},
                     ensure_ascii=False), flush=True)
    if result["status"] == "SUCCEEDED":  # una ejecución fallida se puede volver a intentar
        with _lock:
            _executions[body.name] = result
    return result


@app.post("/admin/reset")
def reset():
    """Olvida las ejecuciones guardadas (solo para pruebas y demos)."""
    with _lock:
        _executions.clear()
    return {"status": "reset"}


@app.get("/executions/{name}")
def get_execution(name: str):
    if name not in _executions:
        raise HTTPException(404, "ejecución no encontrada")
    return _executions[name]
