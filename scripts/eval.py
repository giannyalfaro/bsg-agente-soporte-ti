"""Evaluación del agente: corre los escenarios en cada modo de modelo y genera el reporte de KPIs.

Uso:  python scripts/eval.py                  (los 3 modos)
      python scripts/eval.py small-first      (un modo)
      python scripts/eval.py --delay 5        (pausa entre tareas, útil con el plan gratuito de Groq)
      python scripts/eval.py --aws            (cuando las tools están desplegadas en AWS)
Salida: results/eval_<modo>.json y results/REPORTE.md
"""
import json
import pathlib
import sys
import time
import urllib.error
import urllib.request

ORCH = "http://127.0.0.1:8000"
MOCK = "http://127.0.0.1:8001"
WORKFLOW = "http://127.0.0.1:8002"
ROOT = pathlib.Path(__file__).resolve().parents[1]
AWS = {"enabled": False, "client": None}


def admin(path, body):
    """Reinicia datos o inyecta fallas: por HTTP en local, o invocando la Lambda de APIs simuladas en AWS."""
    if not AWS["enabled"]:
        call("POST", f"{MOCK}{path}", body)
        if path == "/admin/reset":
            call("POST", f"{WORKFLOW}/admin/reset", {})
        return
    if AWS["client"] is None:
        import boto3  # pip install boto3 (usa las credenciales AWS_* del entorno)
        AWS["client"] = boto3.client("lambda")
    AWS["client"].invoke(FunctionName="agente-ti-mock-apis",
                         Payload=json.dumps({"method": "POST", "path": path, "body": body, "headers": {}}).encode())


def call(method, url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=240) as resp:
        return json.loads(resp.read())


def run_mode(mode, scenarios, delay):
    call("POST", f"{ORCH}/metrics/reset", {})
    rows = []
    for sc in scenarios:
        admin("/admin/reset", {})  # cada escenario parte de un estado limpio
        if sc.get("fault"):
            admin("/admin/faults", sc["fault"])
        try:
            out = call("POST", f"{ORCH}/chat", {"message": sc["message"], "mode": mode})
        except urllib.error.HTTPError as exc:
            out = {"status": f"http_{exc.code}", "tool_calls": [], "steps": 0, "latency_ms": 0, "cost_usd": 0,
                   "escalated": False, "errors_detected": 0, "trace_id": "-", "answer": ""}
        ok_tools = {c["tool"] for c in out["tool_calls"] if c["ok"]}
        called = {c["tool"] for c in out["tool_calls"]}
        missing = [t for t in sc["expect"] if t not in called] + [t for t in sc.get("expect_ok", []) if t not in ok_tools]
        forbidden = [t for t in sc["forbid"] if t in ok_tools]
        success = out["status"] == "completed" and not missing and not forbidden
        rows.append({"id": sc["id"], "name": sc["name"], "success": success, "status": out["status"],
                     "tools": [c["tool"] for c in out["tool_calls"]], "missing": missing, "forbidden": forbidden,
                     "steps": out["steps"], "latency_ms": out["latency_ms"], "cost_usd": out["cost_usd"],
                     "escalated": out["escalated"], "errors_detected": out["errors_detected"],
                     "trace_id": out["trace_id"], "answer": out["answer"]})
        print(f"[{mode}] {sc['id']} {'OK   ' if success else 'FALLA'} pasos={out['steps']} "
              f"lat={out['latency_ms']}ms tools={rows[-1]['tools']}")
        time.sleep(delay)
    metrics = call("GET", f"{ORCH}/metrics")
    metrics["eval_task_success_rate"] = round(sum(r["success"] for r in rows) / len(rows), 3)
    return {"mode": mode, "scenarios": rows, "metrics": metrics}


def report(results):
    lines = ["# Reporte de evaluación del agente", "",
             f"Generado: {time.strftime('%Y-%m-%d %H:%M')} — {len(results[0]['scenarios'])} escenarios por modo.", "",
             "## KPIs por modo de modelo", "",
             "| KPI | " + " | ".join(r["mode"] for r in results) + " |",
             "|---|" + "---|" * len(results)]
    kpis = [("Task Success Rate (evaluado)", lambda m: m["eval_task_success_rate"]),
            ("Tool-Call Success Rate", lambda m: m["tool_call_success_rate"]),
            ("Latencia de tarea p50 (ms)", lambda m: m["task_latency_ms"]["p50"]),
            ("Latencia de tarea p95 (ms)", lambda m: m["task_latency_ms"]["p95"]),
            ("Pasos promedio por tarea", lambda m: m["avg_steps_per_task"]),
            ("Errores detectados y manejados", lambda m: m["handled_errors_total"]),
            ("Escalamientos small→large", lambda m: m["escalations_small_to_large"]),
            ("Costo LLM por tarea (USD)", lambda m: m["cost_usd_per_task"]),
            ("Costo LLM total (USD)", lambda m: m["cost_usd_total"])]
    for label, fn in kpis:
        lines.append(f"| {label} | " + " | ".join(str(fn(r["metrics"])) for r in results) + " |")
    for r in results:
        lines += ["", f"## Detalle — modo `{r['mode']}`", "",
                  "| ID | Escenario | Éxito | Pasos | Latencia (ms) | Costo (USD) | Tools llamadas | Traza |",
                  "|---|---|---|---|---|---|---|---|"]
        for s in r["scenarios"]:
            lines.append(f"| {s['id']} | {s['name']} | {'sí' if s['success'] else 'NO'} | {s['steps']} | {s['latency_ms']} | "
                         f"{s['cost_usd']} | {', '.join(s['tools']) or '—'} | `{s['trace_id']}` |")
        lines += ["", "### Latencia y éxito por tool", "", "| Tool | Llamadas | Éxito | Cache hits | p50 (ms) | p95 (ms) |",
                  "|---|---|---|---|---|---|"]
        for name, t in r["metrics"]["per_tool"].items():
            lines.append(f"| {name} | {t['calls']} | {t['success_rate']} | {t['cache_hits']} | "
                         f"{t['latency_ms_p50']} | {t['latency_ms_p95']} |")
        lines += ["", "### Tokens y costo por modelo", "", "| Modelo | Llamadas LLM | Tokens entrada | Tokens salida | Costo (USD) |",
                  "|---|---|---|---|---|"]
        for model, u in r["metrics"]["per_model"].items():
            lines.append(f"| {model} | {u['llm_calls']} | {u['prompt_tokens']} | {u['completion_tokens']} | {u['cost_usd']} |")
    return "\n".join(lines) + "\n"


def main():
    args = sys.argv[1:]
    delay = 2.0
    if "--delay" in args:
        i = args.index("--delay")
        delay = float(args[i + 1])
        del args[i:i + 2]
    if "--aws" in args:
        args.remove("--aws")
        AWS["enabled"] = True
    modes = args or ["small", "large", "small-first"]
    scenarios = json.loads((ROOT / "scripts/scenarios.json").read_text(encoding="utf-8"))
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    results = []
    for mode in modes:
        result = run_mode(mode, scenarios, delay)
        (out_dir / f"eval_{mode}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        results.append(result)
    (out_dir / "REPORTE.md").write_text(report(results), encoding="utf-8")
    print(f"\nReporte: {out_dir / 'REPORTE.md'}")


if __name__ == "__main__":
    main()
