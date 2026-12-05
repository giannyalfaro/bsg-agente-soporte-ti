"""Fixtures: las tools hablan con la API simulada en memoria (sin red ni Docker)."""
import os
import pathlib
import sys

import pytest
from fastapi.testclient import TestClient

ROOT = pathlib.Path(__file__).resolve().parents[1]
for sub in ("tools", "mock_apis", "orchestrator", "workflows/runner"):
    sys.path.insert(0, str(ROOT / sub))
os.environ["TOOLS_SCHEMA_PATH"] = str(ROOT / "tools/schemas/tools.json")

from handlers import (common, create_ticket, get_incident_status, get_user_info,  # noqa: E402
                      send_notification)
from mockapi import main as mockapi  # noqa: E402

HANDLERS = {
    "get_user_info": get_user_info.handler,
    "get_incident_status": get_incident_status.handler,
    "create_ticket": create_ticket.handler,
    "send_notification": send_notification.handler,
}


@pytest.fixture()
def api(monkeypatch):
    """API simulada limpia + call_api redirigido a ella."""
    client = TestClient(mockapi.app)
    client.post("/admin/reset")

    def fake_call_api(method, path, body=None, headers=None):
        resp = client.request(method, path, json=body, headers=headers or {})
        if resp.status_code >= 400:
            common.raise_for_status(resp.status_code, str(resp.json().get("detail")))
        return resp.json()

    monkeypatch.setattr(common, "call_api", fake_call_api)
    return client


@pytest.fixture()
def handlers(api):
    return HANDLERS
