"""Pruebas de las tools serverless: contrato, errores e idempotencia."""
import pytest
from handlers import common


def test_get_user_ok(handlers):
    out = handlers["get_user_info"]({"user_id": "U-1001"})
    assert out["ok"] and out["tool"] == "get_user_info"
    assert out["data"]["email"].endswith("@bancoandino.example")


def test_get_user_not_found_returns_envelope(handlers):
    out = handlers["get_user_info"]({"user_id": "U-9999"})
    assert out == {"ok": False, "tool": "get_user_info", "error": {
        "code": "USER_NOT_FOUND", "message": "no existe el usuario U-9999", "retryable": False}}


def test_validation_error(handlers):
    assert handlers["get_user_info"]({"user_id": "1001"})["error"]["code"] == "VALIDATION_ERROR"
    assert handlers["get_incident_status"]({})["error"]["code"] == "VALIDATION_ERROR"
    assert handlers["create_ticket"]({"user_id": "U-1001", "summary": "x", "priority": "P9"})["error"]["code"] == "VALIDATION_ERROR"
    assert handlers["send_notification"]({"channel": "email", "recipient": "sin-arroba", "body": "x"})["error"]["code"] == "VALIDATION_ERROR"


def test_incident_by_id_and_by_service(handlers):
    assert handlers["get_incident_status"]({"incident_id": "INC-2001"})["data"]["severity"] == "SEV1"
    listing = handlers["get_incident_status"]({"service": "pagos-abiertos"})["data"]
    assert listing["count"] == 1 and listing["open_incidents"][0]["incident_id"] == "INC-2003"
    assert handlers["get_incident_status"]({"incident_id": "INC-7777"})["error"]["code"] == "INCIDENT_NOT_FOUND"


def test_create_ticket_is_idempotent(handlers, api):
    event = {"user_id": "U-1002", "summary": "No puedo desplegar en QA", "priority": "P3"}
    first = handlers["create_ticket"](dict(event))
    second = handlers["create_ticket"](dict(event))
    assert first["data"]["created"] is True and second["data"]["created"] is False
    assert first["data"]["ticket_id"] == second["data"]["ticket_id"]
    assert len(api.get("/tickets").json()["tickets"]) == 1


def test_create_ticket_rejects_unknown_or_inactive_user(handlers):
    for user in ("U-9999", "U-1004"):
        out = handlers["create_ticket"]({"user_id": user, "summary": "x", "priority": "P4"})
        assert out["error"]["code"] == "VALIDATION_ERROR" and out["error"]["retryable"] is False


def test_send_notification_is_idempotent(handlers, api):
    event = {"channel": "teams", "recipient": "guardia", "body": "INC-2001 en curso"}
    assert handlers["send_notification"](dict(event))["data"]["notification_id"] == \
        handlers["send_notification"](dict(event))["data"]["notification_id"]
    assert len(api.get("/notifications").json()["notifications"]) == 1


def test_upstream_failure_is_retryable(handlers, api):
    api.post("/admin/faults", json={"target": "tickets", "fail_next": 1})
    event = {"user_id": "U-1002", "summary": "falla", "priority": "P3"}
    failed = handlers["create_ticket"](dict(event))
    assert failed["error"] == {"code": "UPSTREAM_UNAVAILABLE", "message": "servicio no disponible (falla simulada)", "retryable": True}
    assert handlers["create_ticket"](dict(event))["ok"]  # el reintento funciona y no duplica


def test_raise_on_error_for_step_functions(handlers):
    with pytest.raises(common.NotFound):
        handlers["get_user_info"]({"user_id": "U-9999", "raise_on_error": True})


def test_unexpected_error_does_not_leak_details(handlers, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("password=secreto en /etc/app")
    monkeypatch.setattr(common, "call_api", boom)
    out = handlers["get_user_info"]({"user_id": "U-1001"})
    assert out["error"] == {"code": "INTERNAL_ERROR", "message": "error interno de la tool", "retryable": False}


def test_failed_workflow_is_a_tool_error(monkeypatch):
    from handlers import start_escalation_workflow as wf
    event = {"incident_id": "INC-2001", "user_id": "U-1001", "summary": "x"}
    failed = {"status": "FAILED", "error": "EscalationFailed", "cause": "sin ticket"}
    monkeypatch.setattr(wf, "_start_local", lambda name, payload: {"name": name, **failed})
    out = wf.handler(dict(event))
    assert out["error"] == {"code": "WORKFLOW_FAILED", "message": "EscalationFailed: sin ticket", "retryable": False}
    monkeypatch.setattr(wf, "_start_local", lambda name, payload: {
        "name": name, "status": "SUCCEEDED", "history": [{"type": "Retry"}],
        "output": {"ticket": {"data": {"ticket_id": "TCK-3001", "priority": "P1"}}}})
    assert wf.handler(dict(event))["data"] == {
        "execution": wf.handler(dict(event))["data"]["execution"], "status": "SUCCEEDED",
        "ticket_id": "TCK-3001", "priority": "P1", "retries": 1}
