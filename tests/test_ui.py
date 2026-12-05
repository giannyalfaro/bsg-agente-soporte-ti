"""La interfaz web se sirve desde el orchestrator y usa el mismo endpoint /chat que la CLI."""
from fastapi.testclient import TestClient
from orch import main


def test_web_ui_is_served():
    resp = TestClient(main.app).get("/")
    assert resp.status_code == 200 and resp.headers["content-type"].startswith("text/html")
    assert "Agente de soporte TI" in resp.text and 'fetch("/chat"' in resp.text


def test_web_ui_never_injects_html():
    assert "innerHTML" not in main.UI_FILE.read_text(encoding="utf-8")
