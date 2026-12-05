"""Cliente del proveedor LLM (Groq, API compatible con OpenAI) con function calling."""
import time

import httpx


class LLMError(Exception):
    """Falla del proveedor. El mensaje es genérico a propósito: nunca incluye la respuesta cruda ni la clave."""


class LLMToolFormatError(LLMError):
    """El modelo generó una llamada a tool mal formada (Groq responde 400 'tool_use_failed')."""


def _retry_after(resp, default):
    try:
        return min(max(float(resp.headers.get("retry-after", default)), 0.5), 30.0)
    except ValueError:
        return min(default, 30.0)


class GroqClient:
    def __init__(self, settings):
        self.settings = settings
        self.http = httpx.Client(base_url=settings.groq_base_url, timeout=settings.llm_timeout)

    def chat(self, model, messages, tools):
        payload = {"model": model, "messages": messages, "tools": tools, "tool_choice": "auto",
                   "max_tokens": self.settings.max_tokens}
        if self.settings.temperature != "":
            payload["temperature"] = float(self.settings.temperature)
        headers = {"Authorization": f"Bearer {self.settings.groq_api_key}"}
        for attempt in range(5):
            started = time.perf_counter()
            try:
                resp = self.http.post("/chat/completions", json=payload, headers=headers)
            except httpx.HTTPError:
                time.sleep(0.5 * 2 ** attempt)
                continue
            latency_ms = round((time.perf_counter() - started) * 1000, 1)
            if resp.status_code == 200:
                body = resp.json()
                return {"message": body["choices"][0]["message"], "usage": body.get("usage", {}),
                        "latency_ms": latency_ms, "model": model}
            if resp.status_code == 400 and "tool_use_failed" in resp.text:
                raise LLMToolFormatError("tool_use_failed")
            if resp.status_code == 429:  # límite de uso: se espera lo que indica el proveedor (máx. 30 s)
                time.sleep(_retry_after(resp, default=2.0 * 2 ** attempt))
                continue
            if resp.status_code in (500, 502, 503):
                time.sleep(0.5 * 2 ** attempt)
                continue
            raise LLMError(f"groq_status_{resp.status_code}")
        raise LLMError("groq_unavailable")
