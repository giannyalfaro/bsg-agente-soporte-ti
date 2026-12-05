"""Intérprete local de un subconjunto de Amazon States Language (ASL).

Permite ejecutar en la laptop la MISMA definición que se despliega en AWS Step Functions.
Soporta: Task (Parameters, ResultPath, Retry con backoff, Catch), Choice, Pass, Wait,
Succeed y Fail. No soporta Map, Parallel ni funciones intrínsecas.
"""
import copy
import time


class TaskFailed(Exception):
    def __init__(self, error, cause=""):
        super().__init__(f"{error}: {cause}")
        self.error = error
        self.cause = cause


def _get(path, data, context):
    if path.startswith("$$"):
        data, path = context, "$" + path[2:]
    if path == "$":
        return data
    current = data
    for part in path[2:].split("."):
        current = current[part]
    return current


def _set(data, path, value):
    if path == "$":
        return value
    out = copy.deepcopy(data) if isinstance(data, dict) else {}
    current = out
    parts = path[2:].split(".")
    for part in parts[:-1]:
        current = current.setdefault(part, {})
    current[parts[-1]] = value
    return out


def _resolve(template, data, context):
    if isinstance(template, dict):
        out = {}
        for key, value in template.items():
            if key.endswith(".$"):
                out[key[:-2]] = _get(value, data, context)
            else:
                out[key] = _resolve(value, data, context)
        return out
    if isinstance(template, list):
        return [_resolve(item, data, context) for item in template]
    return template


def _error_matches(names, error):
    return error in names or "States.ALL" in names or "States.TaskFailed" in names


def _choice_matches(rule, data, context):
    if "And" in rule:
        return all(_choice_matches(r, data, context) for r in rule["And"])
    if "Or" in rule:
        return any(_choice_matches(r, data, context) for r in rule["Or"])
    if "Not" in rule:
        return not _choice_matches(rule["Not"], data, context)
    try:
        value = _get(rule["Variable"], data, context)
    except (KeyError, TypeError):
        return False
    for op in ("StringEquals", "NumericEquals", "BooleanEquals"):
        if op in rule:
            return value == rule[op]
    raise ValueError(f"operador de Choice no soportado: {rule}")


def execute(definition, payload, invoke, name, sleep=time.sleep, sleep_scale=1.0, max_transitions=50):
    """Ejecuta la máquina de estados. `invoke(resource, payload)` llama a la función y lanza TaskFailed si falla."""
    started = time.perf_counter()
    context = {"Execution": {"Name": name, "Input": copy.deepcopy(payload)}}
    history = []

    def record(kind, state, **extra):
        history.append({"t_ms": round((time.perf_counter() - started) * 1000, 1), "type": kind, "state": state, **extra})

    def finish(status, output=None, error=None, cause=None):
        return {"name": name, "status": status, "output": output, "error": error, "cause": cause,
                "history": history, "duration_ms": round((time.perf_counter() - started) * 1000, 1)}

    data = copy.deepcopy(payload)
    state_name = definition["StartAt"]
    for _ in range(max_transitions):
        state = definition["States"][state_name]
        kind = state["Type"]
        record("StateEntered", state_name)

        if kind == "Succeed":
            return finish("SUCCEEDED", output=data)
        if kind == "Fail":
            return finish("FAILED", output=data, error=state.get("Error"), cause=state.get("Cause"))
        if kind == "Choice":
            state_name = next((r["Next"] for r in state["Choices"] if _choice_matches(r, data, context)),
                              state.get("Default"))
            if state_name is None:
                return finish("FAILED", output=data, error="States.NoChoiceMatched")
            continue
        if kind == "Wait":
            sleep(state.get("Seconds", 0) * sleep_scale)
        elif kind == "Pass":
            if "Result" in state:
                data = _set(data, state.get("ResultPath", "$"), state["Result"])
        elif kind == "Task":
            task_input = _resolve(state["Parameters"], data, context) if "Parameters" in state else data
            attempts = [0] * len(state.get("Retry", []))
            caught = False
            while True:
                try:
                    t0 = time.perf_counter()
                    result = invoke(state["Resource"], task_input)
                    record("TaskSucceeded", state_name, latency_ms=round((time.perf_counter() - t0) * 1000, 1))
                    if state.get("ResultPath", "$") is not None:
                        data = _set(data, state.get("ResultPath", "$"), result)
                    break
                except TaskFailed as exc:
                    record("TaskFailed", state_name, error=exc.error, cause=exc.cause)
                    retried = False
                    for i, retrier in enumerate(state.get("Retry", [])):
                        if _error_matches(retrier["ErrorEquals"], exc.error):
                            if attempts[i] < retrier.get("MaxAttempts", 3):
                                wait = retrier.get("IntervalSeconds", 1) * retrier.get("BackoffRate", 2.0) ** attempts[i]
                                attempts[i] += 1
                                record("Retry", state_name, attempt=attempts[i], wait_s=wait, error=exc.error)
                                sleep(wait * sleep_scale)
                                retried = True
                            break
                    if retried:
                        continue
                    catcher = next((c for c in state.get("Catch", []) if _error_matches(c["ErrorEquals"], exc.error)), None)
                    if catcher is None:
                        return finish("FAILED", output=data, error=exc.error, cause=exc.cause)
                    record("Caught", state_name, error=exc.error, next=catcher["Next"])
                    data = _set(data, catcher.get("ResultPath", "$"), {"Error": exc.error, "Cause": exc.cause})
                    state_name = catcher["Next"]
                    caught = True
                    break
            if caught:
                continue
        else:
            raise ValueError(f"tipo de estado no soportado: {kind}")

        if state.get("End"):
            return finish("SUCCEEDED", output=data)
        state_name = state["Next"]
    return finish("FAILED", output=data, error="States.MaxTransitions")
