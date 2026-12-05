"""Pruebas del ciclo ReAct con un LLM simulado (sin llamar a Groq)."""
import json

import pytest
from orch.agent import _trim, run_task
from orch.config import Settings
from orch.llm import LLMToolFormatError
from orch.telemetry import Metrics, Trace, redact
from orch.tools_client import ToolRegistry


class FakeLLM:
    """Devuelve respuestas predefinidas, en orden. Una excepción en la lista se lanza."""

    def __init__(self, script):
        self.script, self.calls = list(script), []

    def chat(self, model, messages, tools):
        self.calls.append({"model": model, "messages": messages})
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return {"message": item, "usage": {"prompt_tokens": 1000, "completion_tokens": 100}, "latency_ms": 5.0, "model": model}


def call(name, args, call_id="c1"):
    return {"role": "assistant", "content": None,
            "tool_calls": [{"id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def final(text):
    return {"role": "assistant", "content": text}


@pytest.fixture()
def env(handlers, tmp_path):
    settings = Settings()
    settings.trace_dir = str(tmp_path)
    tools = ToolRegistry(settings, transport=lambda name, args: handlers[name](args))

    def run(script, message="hola", mode="small-first"):
        llm = FakeLLM(script)
        trace = Trace(settings.trace_dir)
        return run_task(message, mode, llm, tools, trace, settings), llm, trace
    return run, settings


def test_react_loop_calls_tool_then_answers(env):
    run, settings = env
    summary, llm, trace = run([call("get_incident_status", {"incident_id": "INC-2002"}), final("INC-2002 está mitigado.")])
    assert summary["status"] == "completed" and summary["steps"] == 2
    assert summary["tool_calls"][0]["tool"] == "get_incident_status" and summary["tool_calls"][0]["ok"]
    # La observación vuelve al LLM en el segundo paso.
    assert '"status": "mitigado"' in llm.calls[1]["messages"][-1]["content"]
    assert [e["event"] for e in trace.events] == ["task_started", "llm_response", "tool_result", "llm_response", "task_finished"]
    assert summary["cost_usd"] == pytest.approx(2 * settings.cost_usd(settings.model_small, 1000, 100))


def test_tool_error_is_reported_to_llm_and_handled(env):
    run, _ = env
    summary, llm, _ = run([call("get_user_info", {"user_id": "U-9999"}), final("Ese usuario no existe.")])
    assert summary["status"] == "completed" and summary["handled_errors"] == 1
    assert summary["tool_calls"][0]["error_code"] == "USER_NOT_FOUND"
    assert "USER_NOT_FOUND" in llm.calls[1]["messages"][-1]["content"]


def test_invalid_arguments_never_reach_the_tool_and_escalate(env):
    run, settings = env
    summary, llm, _ = run([call("create_ticket", {"user_id": "U-1002", "priority": "URGENTE"}),
                           call("create_ticket", {"user_id": "U-1002", "summary": "VPN", "priority": "P3"}, "c2"),
                           final("Ticket creado.")])
    assert [c["error_code"] for c in summary["tool_calls"]] == ["INVALID_TOOL_CALL", None]
    assert summary["escalated"] and llm.calls[1]["model"] == settings.model_large


def test_unknown_tool_is_rejected(env):
    run, _ = env
    summary, _, _ = run([call("delete_database", {}), final("No puedo hacer eso.")])
    assert summary["tool_calls"][0]["error_code"] == "INVALID_TOOL_CALL"


def test_small_first_escalates_on_malformed_tool_call(env):
    run, settings = env
    summary, llm, _ = run([LLMToolFormatError("tool_use_failed"), final("Listo.")])
    assert summary["escalated"] and summary["model_final"] == settings.model_large
    assert [c["model"] for c in llm.calls] == [settings.model_small, settings.model_large]


def test_small_mode_never_escalates(env):
    run, settings = env
    summary, _, _ = run([LLMToolFormatError("x"), final("Listo.")], mode="small")
    assert not summary["escalated"] and summary["model_final"] == settings.model_small


def test_max_steps_guardrail(env):
    run, settings = env
    script = [call("get_incident_status", {"incident_id": "INC-2002"}, f"c{i}") for i in range(settings.max_steps)]
    summary, _, _ = run(script)
    assert summary["status"] == "max_steps_exceeded" and summary["steps"] == settings.max_steps
    assert sum(1 for c in summary["tool_calls"] if c["cached"]) == settings.max_steps - 1  # caché de lecturas


def test_retryable_tool_error_is_retried_once(env, api):
    run, _ = env
    api.post("/admin/faults", json={"target": "tickets", "fail_next": 1})
    summary, _, _ = run([call("create_ticket", {"user_id": "U-1002", "summary": "VPN", "priority": "P3"}), final("ok")])
    assert summary["tool_calls"][0]["ok"] and summary["tool_calls"][0]["attempts"] == 2


def test_metrics_snapshot(env):
    run, _ = env
    metrics = Metrics()
    metrics.record_task(run([call("get_user_info", {"user_id": "U-1001"}), final("ok")])[0])
    metrics.record_task(run([call("get_user_info", {"user_id": "U-9999"}), final("no existe")])[0])
    snap = metrics.snapshot()
    assert snap["tasks_total"] == 2 and snap["task_success_rate"] == 1.0
    assert snap["tool_call_success_rate"] == 0.5 and snap["handled_errors_total"] == 1
    assert snap["per_tool"]["get_user_info"]["calls"] == 2


def test_context_trimming_keeps_recent_messages():
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"},
                {"role": "tool", "content": "x" * 500}, {"role": "tool", "content": "y" * 500},
                {"role": "assistant", "content": "a"}, {"role": "tool", "content": "z" * 500}]
    trimmed = _trim(messages, budget=800)
    assert trimmed[2]["content"].startswith("[resultado anterior") and trimmed[-1]["content"] == "z" * 500
    assert messages[2]["content"] == "x" * 500  # no muta el historial original


def test_secrets_are_redacted_in_traces():
    fake_key = "gsk_" + "x" * 20  # clave ficticia, armada aquí para no parecer un secreto real
    assert redact("clave " + fake_key) == "clave ***REDACTED***"
