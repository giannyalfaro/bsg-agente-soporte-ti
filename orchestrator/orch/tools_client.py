"""Registro de tools (schemas JSON) e invocación de las funciones serverless.

TOOL_INVOKE_MODE=local -> HTTP al contenedor Lambda local (Runtime Interface Emulator).
TOOL_INVOKE_MODE=aws   -> lambda:InvokeFunction con boto3.
"""
import json
import time

import httpx
import jsonschema


class ToolRegistry:
    def __init__(self, settings, transport=None):
        self.settings = settings
        with open(settings.tools_schema_path, encoding="utf-8") as fh:
            self.specs = {spec["name"]: spec for spec in json.load(fh)}
        self._transport = transport or self._invoke_remote
        self._cache = {}

    def openai_tools(self):
        """Formato que espera el LLM: solo nombre, descripción y parámetros."""
        return [{"type": "function", "function": {
            "name": s["name"], "description": s["description"], "parameters": s["parameters"]}}
            for s in self.specs.values()]

    def validate(self, name, args):
        """Devuelve None si es válido, o un mensaje de error para que el LLM se corrija."""
        if name not in self.specs:
            return f"la tool '{name}' no existe. Tools disponibles: {sorted(self.specs)}"
        try:
            jsonschema.validate(args, self.specs[name]["parameters"])
        except jsonschema.ValidationError as exc:
            return f"argumentos inválidos: {exc.message}"
        return None

    def invoke(self, name, args):
        """Invoca la tool. Devuelve (envelope, meta) con latencia, intentos y si salió de caché."""
        spec = self.specs[name]
        cache_key = (name, json.dumps(args, sort_keys=True))
        started = time.perf_counter()
        if not spec["side_effect"]:
            hit = self._cache.get(cache_key)
            if hit and time.time() - hit[0] < self.settings.tool_cache_ttl:
                return hit[1], {"latency_ms": 0.0, "attempts": 0, "cached": True}
        attempts = 0
        while True:
            attempts += 1
            try:
                result = self._transport(name, args)
            except Exception:
                result = {"ok": False, "tool": name, "error": {
                    "code": "TOOL_UNREACHABLE", "message": "no se pudo invocar la función", "retryable": True}}
            retryable = not result.get("ok") and result.get("error", {}).get("retryable")
            # Reintento seguro: todas las tools son idempotentes.
            if retryable and spec["idempotent"] and attempts < 2:
                time.sleep(0.3)
                continue
            break
        if result.get("ok") and not spec["side_effect"]:
            self._cache[cache_key] = (time.time(), result)
        return result, {"latency_ms": round((time.perf_counter() - started) * 1000, 1),
                        "attempts": attempts, "cached": False}

    def _invoke_remote(self, name, args):
        if self.settings.tool_invoke_mode == "aws":
            import boto3
            resp = boto3.client("lambda").invoke(
                FunctionName=self.settings.tool_function_prefix + name.replace("_", "-"),
                Payload=json.dumps(args).encode())
            return json.loads(resp["Payload"].read())
        url = self.settings.tool_url_template.format(name=name.replace("_", "-"))
        return httpx.post(url, json=args, timeout=self.settings.tool_timeout).json()
