"""Utilidades compartidas por todas las tools serverless (solo stdlib: sin dependencias).

Contrato de salida (envelope) de TODAS las tools:
    éxito : {"ok": true,  "tool": "<nombre>", "data": {...}}
    error : {"ok": false, "tool": "<nombre>", "error": {"code", "message", "retryable"}}

Si el evento trae "raise_on_error": true (así las invoca Step Functions), el error
se lanza como excepción para que el workflow aplique Retry/Catch por nombre de clase.
"""
import functools
import hashlib
import json
import os
import socket
import time
import urllib.error
import urllib.request


class ToolError(Exception):
    code = "INTERNAL_ERROR"
    retryable = False

    def __init__(self, message, code=None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class ValidationError(ToolError):
    code = "VALIDATION_ERROR"


class NotFound(ToolError):
    code = "NOT_FOUND"


class UpstreamUnavailable(ToolError):
    code = "UPSTREAM_UNAVAILABLE"
    retryable = True


class UpstreamTimeout(ToolError):
    code = "UPSTREAM_TIMEOUT"
    retryable = True


class WorkflowFailed(ToolError):
    code = "WORKFLOW_FAILED"


def raise_for_status(status, detail):
    """Traduce un código HTTP de la API interna a un error de tool."""
    if status == 404:
        raise NotFound(detail)
    if status >= 500:
        raise UpstreamUnavailable(detail)
    if status >= 400:
        raise ValidationError(detail)


_lambda_client = None


def _call_api_lambda(function_name, method, path, body, headers):
    """En AWS las APIs simuladas son otra Lambda: se invoca con IAM, sin endpoint público."""
    global _lambda_client
    if _lambda_client is None:
        import boto3  # incluido en el runtime de Lambda
        _lambda_client = boto3.client("lambda")
    try:
        resp = _lambda_client.invoke(FunctionName=function_name, Payload=json.dumps(
            {"method": method, "path": path, "body": body, "headers": headers or {}}).encode())
        out = json.loads(resp["Payload"].read())
    except Exception:
        raise UpstreamUnavailable("no se pudo invocar la API interna")
    if not isinstance(out, dict) or "status" not in out:
        raise UpstreamUnavailable("la API interna falló")
    if out["status"] >= 400:
        raise_for_status(out["status"], str((out.get("body") or {}).get("detail", "error de la API interna")))
    return out.get("body") or {}


def call_api(method, path, body=None, headers=None):
    """Llama a la API interna simulada. Timeout corto: la tool falla rápido y el reintento lo decide quien orquesta."""
    if os.environ.get("MOCK_API_FUNCTION"):
        return _call_api_lambda(os.environ["MOCK_API_FUNCTION"], method, path, body, headers)
    base = os.environ.get("MOCK_API_URL", "http://mock-apis:8000").rstrip("/")
    timeout = float(os.environ.get("TOOL_HTTP_TIMEOUT", "3"))
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        base + path, data=data, method=method,
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read()).get("detail", "error de la API interna")
        except Exception:
            detail = "error de la API interna"
        raise_for_status(exc.code, str(detail))
        raise UpstreamUnavailable(str(detail))
    except (socket.timeout, TimeoutError):
        raise UpstreamTimeout("la API interna no respondió a tiempo")
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (socket.timeout, TimeoutError)):
            raise UpstreamTimeout("la API interna no respondió a tiempo")
        raise UpstreamUnavailable("no se pudo conectar con la API interna")


def require(event, field, pattern_prefix=None, choices=None, max_len=None):
    """Valida un campo obligatorio de tipo texto."""
    value = event.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"el campo '{field}' es obligatorio y debe ser texto")
    value = value.strip()
    if pattern_prefix and not value.startswith(pattern_prefix):
        raise ValidationError(f"'{field}' debe empezar con '{pattern_prefix}' (recibido: {value})")
    if choices and value not in choices:
        raise ValidationError(f"'{field}' debe ser uno de {sorted(choices)}")
    if max_len and len(value) > max_len:
        raise ValidationError(f"'{field}' supera {max_len} caracteres")
    return value


def idempotency_key(event, *parts):
    """Usa la clave que envía el cliente o deriva una determinista del contenido."""
    key = event.get("idempotency_key")
    if isinstance(key, str) and key.strip():
        return key.strip()[:64]
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:32]


def tool(name):
    """Decorador: envelope uniforme, manejo de errores y un log JSON por invocación."""
    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(event, context=None):
            event = dict(event or {})
            raise_on_error = bool(event.pop("raise_on_error", False))
            started = time.perf_counter()
            error = None
            try:
                result = {"ok": True, "tool": name, "data": fn(event)}
            except ToolError as exc:
                error = exc
            except Exception as exc:  # error no previsto: nunca se filtra el detalle interno
                error = ToolError("error interno de la tool")
                error.__cause__ = exc
            if error is not None:
                result = {"ok": False, "tool": name,
                          "error": {"code": error.code, "message": error.message, "retryable": error.retryable}}
            print(json.dumps({
                "event": "tool_invocation", "tool": name, "ok": error is None,
                "error_code": error.code if error else None,
                "latency_ms": round((time.perf_counter() - started) * 1000, 1),
                "request_id": getattr(context, "aws_request_id", None),
            }, ensure_ascii=False), flush=True)
            if error is not None and raise_on_error:
                raise error
            return result
        return wrapper
    return decorator
