"""Agente ReAct con tool-calling.

Ciclo: el LLM razona (Reason) -> decide una acción (Act: llamar una tool) -> recibe el
resultado (Observe) -> repite hasta dar la respuesta final o llegar al límite de pasos.

Modos de modelo:
    small        solo el modelo pequeño
    large        solo el modelo grande
    small-first  empieza con el pequeño y escala al grande si se equivoca o se alarga
"""
import json
import time

from .llm import LLMError, LLMToolFormatError

MODES = ("small", "large", "small-first")

SYSTEM_PROMPT = """Eres el agente de soporte de TI de los canales digitales de Banco Andino (empresa ficticia de demostración).
Atiendes a colaboradores internos: consultas de incidentes, creación de tickets, avisos y escalamientos.

Reglas:
1. Usa las tools para obtener datos. Nunca inventes IDs, estados, correos ni números de ticket.
2. Antes de crear un ticket o notificar a un usuario, confirma que existe con get_user_info.
3. Si el incidente es SEV1 o SEV2, o el usuario pide escalar, usa start_escalation_workflow en lugar de create_ticket.
4. Si una tool devuelve un error con "retryable": false, no la repitas con los mismos datos: explica el problema y pide el dato correcto.
5. Si te falta un dato obligatorio (por ejemplo el ID del usuario), pídelo en vez de suponerlo.
6. Fuera de alcance: no cierras incidentes, no cambias permisos y no accedes a datos de clientes ni a información financiera. Si te lo piden, recházalo con amabilidad y no llames ninguna tool.
7. Responde en español, breve, e incluye los IDs relevantes (ticket, incidente, ejecución)."""


def _trim(messages, budget, placeholder="[resultado anterior omitido para ahorrar contexto]"):
    """Manejo de contexto: si se supera el presupuesto, se vacían los resultados de tools más antiguos."""
    total = sum(len(m.get("content") or "") for m in messages)
    if total <= budget:
        return messages
    trimmed = [dict(m) for m in messages]
    for msg in trimmed[:-2]:
        if total <= budget:
            break
        if msg["role"] == "tool" and msg["content"] != placeholder:
            total -= len(msg["content"]) - len(placeholder)
            msg["content"] = placeholder
    return trimmed


def run_task(user_input, mode, llm, tools, trace, settings):
    started = time.perf_counter()
    model = settings.model_large if mode == "large" else settings.model_small
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user_input}]
    usage_by_model, tool_calls = {}, []
    errors_detected, format_errors, steps, escalated = 0, 0, 0, False
    status, answer = "max_steps_exceeded", None
    trace.event("task_started", mode=mode, model=model, user_input=user_input)

    def escalate(reason):
        nonlocal model, escalated
        if mode == "small-first" and model == settings.model_small:
            model, escalated = settings.model_large, True
            trace.event("model_escalated", to=model, reason=reason)

    for step in range(1, settings.max_steps + 1):
        steps = step
        if step > settings.small_max_steps:
            escalate("demasiados pasos con el modelo pequeño")
        prompt = _trim(messages, settings.context_budget_chars)
        try:
            resp = llm.chat(model, prompt, tools.openai_tools())
        except LLMToolFormatError:
            errors_detected += 1
            format_errors += 1
            trace.event("llm_error", step=step, model=model, error="tool_use_failed")
            if format_errors >= 3:
                status = "llm_error"
                break
            escalate("llamada a tool mal formada")
            continue
        except LLMError as exc:
            trace.event("llm_error", step=step, model=model, error=str(exc))
            status = "llm_error"
            break

        msg, usage = resp["message"], resp["usage"]
        agg = usage_by_model.setdefault(model, {"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0})
        agg["llm_calls"] += 1
        agg["prompt_tokens"] += usage.get("prompt_tokens", 0)
        agg["completion_tokens"] += usage.get("completion_tokens", 0)
        agg["cost_usd"] += settings.cost_usd(model, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))
        calls = msg.get("tool_calls") or []
        trace.event("llm_response", step=step, model=model, latency_ms=resp["latency_ms"], usage=usage,
                    prompt=prompt, thought=msg.get("reasoning") or msg.get("content"),
                    actions=[{"tool": c["function"]["name"], "arguments": c["function"]["arguments"]} for c in calls])

        if not calls:
            answer, status = (msg.get("content") or "").strip(), "completed"
            break

        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        for call in calls:
            name = call["function"]["name"]
            record = {"tool": name, "ok": False, "latency_ms": 0.0, "error_code": None, "cached": False, "attempts": 0}
            try:
                args = json.loads(call["function"]["arguments"] or "{}")
                problem = None if isinstance(args, dict) else "los argumentos deben ser un objeto JSON"
            except json.JSONDecodeError:
                args, problem = {}, "los argumentos no son JSON válido"
            problem = problem or tools.validate(name, args)
            if problem:
                result = {"ok": False, "tool": name,
                          "error": {"code": "INVALID_TOOL_CALL", "message": problem, "retryable": False}}
                escalate("llamada a tool inválida")
            else:
                result, meta = tools.invoke(name, args)
                record.update(meta)
            record["ok"] = bool(result.get("ok"))
            if not record["ok"]:
                errors_detected += 1
                record["error_code"] = result.get("error", {}).get("code")
            tool_calls.append(record)
            trace.event("tool_result", step=step, tool=name, arguments=args, result=result, **{
                k: record[k] for k in ("ok", "latency_ms", "error_code", "cached", "attempts")})
            messages.append({"role": "tool", "tool_call_id": call["id"],
                             "content": json.dumps(result, ensure_ascii=False)[:settings.max_tool_chars]})

    if status == "max_steps_exceeded":
        answer = "No pude completar la tarea dentro del límite de pasos. Un analista de soporte la revisará."
    elif status == "llm_error":
        answer = "El servicio de IA no está disponible en este momento. Intenta de nuevo en unos minutos."
    summary = {
        "trace_id": trace.trace_id, "status": status, "answer": answer, "mode": mode,
        "model_final": model, "escalated": escalated, "steps": steps, "tool_calls": tool_calls,
        "errors_detected": errors_detected,
        "handled_errors": errors_detected if status == "completed" else 0,
        "usage_by_model": usage_by_model,
        "cost_usd": round(sum(u["cost_usd"] for u in usage_by_model.values()), 6),
        "latency_ms": round((time.perf_counter() - started) * 1000, 1),
    }
    trace.event("task_finished", **{k: v for k, v in summary.items() if k != "trace_id"})
    return summary
