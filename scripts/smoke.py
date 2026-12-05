"""Prueba de humo del stack local SIN usar el LLM: invoca cada Lambda y el workflow por HTTP."""
import json
import sys
import urllib.request


def post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        return json.loads(resp.read())


def get(url):
    with urllib.request.urlopen(url, timeout=10) as resp:
        return json.loads(resp.read())


def main():
    checks = []
    checks.append(("orchestrator /health", get("http://127.0.0.1:8000/health")["status"] == "ok"))
    checks.append(("orchestrator /tools (5 tools)", len(get("http://127.0.0.1:8000/tools")["tools"]) == 5))
    post("http://127.0.0.1:8001/admin/reset", {})
    post("http://127.0.0.1:8002/admin/reset", {})
    post("http://127.0.0.1:8001/admin/faults", {"target": "tickets", "fail_next": 2})
    out = post("http://127.0.0.1:8002/executions", {
        "state_machine": "incident_escalation", "name": "esc-smoke-0001",
        "input": {"incident_id": "INC-2001", "user_id": "U-1001", "summary": "Prueba de humo"}})
    retries = sum(1 for h in out["history"] if h["type"] == "Retry")
    checks.append((f"workflow SUCCEEDED con {retries} reintentos", out["status"] == "SUCCEEDED" and retries == 2))
    checks.append(("ticket P1 creado una sola vez", len(get("http://127.0.0.1:8001/tickets")["tickets"]) == 1))
    try:  # verificación informativa: el buzón de demo es opcional y no hace fallar la prueba
        inbox = get("http://127.0.0.1:8025/api/v1/messages")
        print(f"INFO  buzón de demo: {len(inbox.get('messages', []))} correo(s) en http://127.0.0.1:8025")
    except Exception:
        print("INFO  buzón de demo no disponible (los avisos quedan solo registrados)")
    for name, ok in checks:
        print(("OK   " if ok else "FALLA") + " " + name)
    sys.exit(0 if all(ok for _, ok in checks) else 1)


if __name__ == "__main__":
    main()
