"""La versión Lambda de las APIs simuladas debe comportarse igual que la versión local."""
import sys
import pathlib

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "mock_apis/lambda_mock"))
import app as lambda_mock  # noqa: E402
import data as lambda_data  # noqa: E402
from conftest import HANDLERS  # noqa: E402
from handlers import common  # noqa: E402
from mockapi import main as local_mock  # noqa: E402


@pytest.fixture()
def cloud(monkeypatch):
    """Las tools hablan con la Lambda simulada (almacén en memoria en lugar de DynamoDB)."""
    store = lambda_mock.MemoryStore()

    def call(method, path, body=None, headers=None):
        status, out = lambda_mock.route(method, path, body, headers, store)
        if status >= 400:
            common.raise_for_status(status, str(out.get("detail")))
        return out

    monkeypatch.setattr(common, "call_api", call)
    return call


@pytest.fixture()
def handlers():  # sin la fixture 'api': aquí las tools deben hablar con la versión Lambda
    return HANDLERS


def test_same_data_as_local_mock():
    assert lambda_data.USERS == local_mock.USERS and lambda_data.INCIDENTS == local_mock.INCIDENTS


def test_reads_and_not_found(cloud, handlers):
    assert handlers["get_user_info"]({"user_id": "U-1001"})["data"]["name"] == "Ana Quispe"
    assert handlers["get_user_info"]({"user_id": "U-9999"})["error"]["code"] == "USER_NOT_FOUND"
    assert handlers["get_incident_status"]({"service": "pagos-abiertos"})["data"]["count"] == 1
    assert handlers["get_incident_status"]({"incident_id": "INC-7777"})["error"]["code"] == "INCIDENT_NOT_FOUND"


def test_ticket_idempotency_and_ids(cloud, handlers):
    event = {"user_id": "U-1002", "summary": "No puedo desplegar", "priority": "P3"}
    first, second = handlers["create_ticket"](dict(event)), handlers["create_ticket"](dict(event))
    assert first["data"]["ticket_id"] == second["data"]["ticket_id"] == "TCK-3001"
    assert first["data"]["created"] is True and second["data"]["created"] is False
    other = handlers["create_ticket"]({**event, "summary": "Otro problema"})
    assert other["data"]["ticket_id"] == "TCK-3002"
    assert len(cloud("GET", "/tickets")["tickets"]) == 2


def test_business_rules(cloud, handlers):
    for user in ("U-9999", "U-1004"):
        assert handlers["create_ticket"]({"user_id": user, "summary": "x", "priority": "P4"})["error"]["code"] == "VALIDATION_ERROR"


def test_notifications_and_faults(cloud, handlers):
    event = {"channel": "teams", "recipient": "guardia", "body": "aviso"}
    cloud("POST", "/admin/faults", {"target": "notifications", "fail_next": 1})
    assert handlers["send_notification"](dict(event))["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    assert handlers["send_notification"](dict(event))["data"]["notification_id"] == "NTF-5001"
    assert handlers["send_notification"](dict(event))["data"]["created"] is False
    cloud("POST", "/admin/reset")
    assert cloud("GET", "/notifications")["notifications"] == []


def test_lambda_invoke_mode_translates_errors(monkeypatch):
    class FakePayload:
        def __init__(self, data):
            self.data = data

        def read(self):
            import json
            return json.dumps(self.data).encode()

    class FakeLambda:
        def invoke(self, FunctionName, Payload):
            import json
            event = json.loads(Payload)
            status, body = lambda_mock.route(event["method"], event["path"], event["body"], event["headers"], lambda_mock.MemoryStore())
            return {"Payload": FakePayload({"status": status, "body": body})}

    monkeypatch.setenv("MOCK_API_FUNCTION", "agente-ti-mock-apis")
    monkeypatch.setattr(common, "_lambda_client", FakeLambda())
    assert common.call_api("GET", "/users/U-1003")["squad"] == "Pagos Abiertos"
    with pytest.raises(common.NotFound):
        common.call_api("GET", "/users/U-9999")
