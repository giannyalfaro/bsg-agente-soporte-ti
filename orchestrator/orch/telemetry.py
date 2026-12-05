"""Trazabilidad (prompts, acciones, respuestas) y métricas del agente."""
import json
import os
import re
import statistics
import threading
import time
import uuid

_SECRET = re.compile(r"(gsk_|sk-)[A-Za-z0-9_\-]{8,}")


def redact(value):
    """Enmascara claves de API si llegaran a aparecer en un texto antes de escribirlo al log."""
    return _SECRET.sub("***REDACTED***", value) if isinstance(value, str) else value


def _clean(obj):
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_clean(v) for v in obj]
    return redact(obj)


class Trace:
    """Una traza por tarea: cada evento se escribe en stdout (JSON) y en un archivo JSONL."""

    def __init__(self, trace_dir):
        self.trace_id = uuid.uuid4().hex[:16]
        self.events = []
        self._path = None
        try:
            os.makedirs(trace_dir, exist_ok=True)
            self._path = os.path.join(trace_dir, f"{self.trace_id}.jsonl")
        except OSError:
            pass

    def event(self, kind, **fields):
        record = _clean({"ts": round(time.time(), 3), "trace_id": self.trace_id, "event": kind, **fields})
        self.events.append(record)
        line = json.dumps(record, ensure_ascii=False)
        print(line, flush=True)
        if self._path:
            try:
                with open(self._path, "a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
            except OSError:
                pass


def _pct(values, q):
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))], 1)


class Metrics:
    def __init__(self):
        self._lock = threading.Lock()
        self.reset()

    def reset(self):
        with self._lock:
            self.tasks = []
            self.tool_calls = []

    def record_task(self, summary):
        with self._lock:
            self.tasks.append(summary)
            self.tool_calls.extend(summary["tool_calls"])

    def snapshot(self):
        with self._lock:
            tasks, calls = list(self.tasks), list(self.tool_calls)
        done = [t for t in tasks if t["status"] == "completed"]
        ok_calls = [c for c in calls if c["ok"]]
        per_tool = {}
        for call in calls:
            per_tool.setdefault(call["tool"], []).append(call)
        per_model = {}
        for task in tasks:
            for model, usage in task["usage_by_model"].items():
                agg = per_model.setdefault(model, {"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0})
                for key in agg:
                    agg[key] += usage[key]
        return {
            "tasks_total": len(tasks),
            "task_success_rate": round(len(done) / len(tasks), 3) if tasks else None,
            "tool_calls_total": len(calls),
            "tool_call_success_rate": round(len(ok_calls) / len(calls), 3) if calls else None,
            "handled_errors_total": sum(t["handled_errors"] for t in tasks),
            "avg_steps_per_task": round(statistics.mean(t["steps"] for t in tasks), 2) if tasks else None,
            "task_latency_ms": {"p50": _pct([t["latency_ms"] for t in tasks], 0.5),
                                "p95": _pct([t["latency_ms"] for t in tasks], 0.95)},
            "escalations_small_to_large": sum(1 for t in tasks if t["escalated"]),
            "cost_usd_total": round(sum(t["cost_usd"] for t in tasks), 6),
            "cost_usd_per_task": round(statistics.mean(t["cost_usd"] for t in tasks), 6) if tasks else None,
            "per_tool": {name: {
                "calls": len(items),
                "success_rate": round(sum(1 for c in items if c["ok"]) / len(items), 3),
                "cache_hits": sum(1 for c in items if c.get("cached")),
                "latency_ms_p50": _pct([c["latency_ms"] for c in items if not c.get("cached")], 0.5),
                "latency_ms_p95": _pct([c["latency_ms"] for c in items if not c.get("cached")], 0.95),
            } for name, items in per_tool.items()},
            "per_model": {m: {**v, "cost_usd": round(v["cost_usd"], 6)} for m, v in per_model.items()},
        }
