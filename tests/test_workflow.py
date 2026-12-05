"""Pruebas del workflow de escalamiento (definición ASL real + intérprete local)."""
import json
import pathlib

import pytest
from handlers import common
from wfrunner import asl
from wfrunner.main import RESOURCES

DEFINITION = json.loads((pathlib.Path(__file__).resolve().parents[1] / "workflows/incident_escalation.asl.json").read_text(encoding="utf-8"))
INPUT = {"incident_id": "INC-2001", "user_id": "U-1001", "summary": "El login biométrico no funciona"}


@pytest.fixture()
def run(handlers):
    def invoke(resource, payload):
        try:
            return handlers[RESOURCES[resource]](payload)
        except common.ToolError as exc:
            raise asl.TaskFailed(type(exc).__name__, exc.message)

    def _run(payload, name="esc-test-0001"):
        return asl.execute(DEFINITION, payload, invoke, name=name, sleep=lambda s: None)
    return _run


def states(result):
    return [h["state"] for h in result["history"] if h["type"] == "StateEntered"]


def test_sev1_creates_p1_ticket_and_notifies_oncall(run, api):
    result = run(INPUT)
    assert result["status"] == "SUCCEEDED"
    assert states(result) == ["ObtenerUsuario", "ValidarIncidente", "EvaluarSeveridad", "CrearTicketCritico",
                              "NotificarGuardia", "NotificarUsuario", "Completado"]
    assert result["output"]["ticket"]["data"]["priority"] == "P1"
    recipients = {n["recipient"] for n in api.get("/notifications").json()["notifications"]}
    assert recipients == {"guardia-canales-digitales", "ana.quispe@bancoandino.example"}


def test_sev3_takes_standard_path(run):
    result = run({**INPUT, "incident_id": "INC-2002"})
    assert result["status"] == "SUCCEEDED" and "NotificarGuardia" not in states(result)
    assert result["output"]["ticket"]["data"]["priority"] == "P3"


def test_transient_failures_are_retried(run, api):
    api.post("/admin/faults", json={"target": "tickets", "fail_next": 2})
    result = run(INPUT)
    assert result["status"] == "SUCCEEDED"
    retries = [h for h in result["history"] if h["type"] == "Retry"]
    assert [r["wait_s"] for r in retries] == [1, 2.0]  # backoff exponencial
    assert len(api.get("/tickets").json()["tickets"]) == 1


def test_exhausted_retries_trigger_compensation(run, api):
    api.post("/admin/faults", json={"target": "tickets", "fail_next": 10})
    result = run(INPUT)
    assert result["status"] == "FAILED" and result["error"] == "EscalationFailed"
    assert states(result)[-2:] == ["NotificarFallo", "EscalamientoFallido"]
    assert api.get("/tickets").json()["tickets"] == []
    assert api.get("/notifications").json()["notifications"][0]["recipient"] == "soporte-ti-nivel-2"


def test_unknown_incident_fails_without_side_effects(run, api):
    result = run({**INPUT, "incident_id": "INC-7777"})
    assert result["status"] == "FAILED" and result["error"] == "InvalidInput"
    assert api.get("/tickets").json()["tickets"] == []


def test_rerun_with_same_name_does_not_duplicate_ticket(run, api):
    run(INPUT, name="esc-same")
    run(INPUT, name="esc-same")
    assert len(api.get("/tickets").json()["tickets"]) == 1
