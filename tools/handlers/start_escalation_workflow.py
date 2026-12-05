"""Tool: start_escalation_workflow — inicia el workflow multi-paso de escalamiento de un incidente.

WORKFLOW_MODE=local -> POST al emulador local de Step Functions (workflows/runner).
WORKFLOW_MODE=aws   -> StartExecution en AWS Step Functions (STATE_MACHINE_ARN).
Idempotente: el nombre de la ejecución se deriva de usuario + incidente.
"""
import json
import os
import time
import urllib.error
import urllib.request

from . import common


def _start_local(name, payload):
    url = os.environ.get("WORKFLOW_URL", "http://workflow-runner:8000").rstrip("/") + "/executions"
    req = urllib.request.Request(
        url, method="POST", headers={"Content-Type": "application/json"},
        data=json.dumps({"state_machine": "incident_escalation", "name": name, "input": payload}).encode(),
    )
    try:
        with urllib.request.urlopen(req, timeout=float(os.environ.get("WORKFLOW_TIMEOUT", "60"))) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        common.raise_for_status(exc.code, "el orquestador de workflows rechazó la solicitud")
        raise common.UpstreamUnavailable("orquestador de workflows no disponible")
    except Exception:
        raise common.UpstreamUnavailable("orquestador de workflows no disponible")


def _start_aws(name, payload):
    """Inicia la ejecución y espera su resultado (hasta WORKFLOW_WAIT_SECONDS) para devolver el ticket."""
    import boto3  # incluido en el runtime de Lambda
    client = boto3.client("stepfunctions")
    machine_arn = os.environ["STATE_MACHINE_ARN"]
    try:
        arn = client.start_execution(stateMachineArn=machine_arn, name=name, input=json.dumps(payload))["executionArn"]
    except client.exceptions.ExecutionAlreadyExists:  # idempotencia: se consulta la ejecución anterior
        arn = machine_arn.replace(":stateMachine:", ":execution:") + ":" + name
    deadline = time.time() + float(os.environ.get("WORKFLOW_WAIT_SECONDS", "20"))
    while True:
        info = client.describe_execution(executionArn=arn)
        if info["status"] != "RUNNING" or time.time() > deadline:
            break
        time.sleep(1)
    result = {"name": name, "status": info["status"], "error": info.get("error"), "cause": info.get("cause")}
    if info["status"] == "SUCCEEDED":
        result["output"] = json.loads(info.get("output") or "{}")
        events = client.get_execution_history(executionArn=arn, maxResults=200)["events"]
        # Cada reintento de un Task vuelve a programar la Lambda sin entrar a un estado nuevo.
        scheduled = sum(1 for e in events if e["type"] == "LambdaFunctionScheduled")
        entered = sum(1 for e in events if e["type"] == "TaskStateEntered")
        result["history"] = [{"type": "Retry"}] * max(0, scheduled - entered)
    return result


@common.tool("start_escalation_workflow")
def handler(event):
    incident_id = common.require(event, "incident_id", pattern_prefix="INC-")
    user_id = common.require(event, "user_id", pattern_prefix="U-")
    summary = common.require(event, "summary", max_len=300)
    name = "esc-" + common.idempotency_key(event, "wf", user_id, incident_id)
    payload = {"incident_id": incident_id, "user_id": user_id, "summary": summary}
    if os.environ.get("WORKFLOW_MODE", "local") == "aws":
        result = _start_aws(name, payload)
        if result["status"] == "RUNNING":
            return {"execution": name, "status": "RUNNING"}
    else:
        result = _start_local(name, payload)
    if result.get("status") != "SUCCEEDED":
        # Un workflow fallido es un error de la tool: el agente debe informarlo, no darlo por hecho.
        raise common.WorkflowFailed(f"{result.get('error')}: {result.get('cause') or 'el workflow no terminó'}")
    ticket = result.get("output", {}).get("ticket", {}).get("data", {})
    return {
        "execution": result.get("name", name), "status": "SUCCEEDED",
        "ticket_id": ticket.get("ticket_id"), "priority": ticket.get("priority"),
        "retries": sum(1 for h in result.get("history", []) if h.get("type") == "Retry"),
    }
