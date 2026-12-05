"""Configuración por variables de entorno. Ningún secreto vive en el código ni en la imagen."""
import json
import os
from dataclasses import dataclass, field

# USD por 1 millón de tokens (entrada, salida). Verifica en https://groq.com/pricing y ajusta con PRICES_JSON.
DEFAULT_PRICES = {
    "openai/gpt-oss-20b": [0.075, 0.30],
    "openai/gpt-oss-120b": [0.15, 0.60],
}


def _env(name, default):
    return os.environ.get(name, default)


@dataclass
class Settings:
    groq_api_key: str = field(default_factory=lambda: _env("GROQ_API_KEY", ""))
    groq_base_url: str = field(default_factory=lambda: _env("GROQ_BASE_URL", "https://api.groq.com/openai/v1"))
    model_small: str = field(default_factory=lambda: _env("MODEL_SMALL", "openai/gpt-oss-20b"))
    model_large: str = field(default_factory=lambda: _env("MODEL_LARGE", "openai/gpt-oss-120b"))
    max_tokens: int = field(default_factory=lambda: int(_env("MAX_TOKENS", "1024")))
    temperature: str = field(default_factory=lambda: _env("LLM_TEMPERATURE", "0"))
    llm_timeout: float = field(default_factory=lambda: float(_env("LLM_TIMEOUT", "30")))
    max_steps: int = field(default_factory=lambda: int(_env("MAX_STEPS", "8")))
    small_max_steps: int = field(default_factory=lambda: int(_env("SMALL_MAX_STEPS", "5")))
    max_input_chars: int = field(default_factory=lambda: int(_env("MAX_INPUT_CHARS", "2000")))
    max_tool_chars: int = field(default_factory=lambda: int(_env("MAX_TOOL_CHARS", "2000")))
    context_budget_chars: int = field(default_factory=lambda: int(_env("CONTEXT_BUDGET_CHARS", "12000")))
    tool_invoke_mode: str = field(default_factory=lambda: _env("TOOL_INVOKE_MODE", "local"))
    tool_url_template: str = field(default_factory=lambda: _env(
        "TOOL_URL_TEMPLATE", "http://tool-{name}:8080/2015-03-31/functions/function/invocations"))
    tool_function_prefix: str = field(default_factory=lambda: _env("TOOL_FUNCTION_PREFIX", "agente-ti-"))
    tool_timeout: float = field(default_factory=lambda: float(_env("TOOL_TIMEOUT", "70")))
    tool_cache_ttl: float = field(default_factory=lambda: float(_env("TOOL_CACHE_TTL", "60")))
    tools_schema_path: str = field(default_factory=lambda: _env("TOOLS_SCHEMA_PATH", "/app/schemas/tools.json"))
    trace_dir: str = field(default_factory=lambda: _env("TRACE_DIR", "/data/traces"))
    orch_api_key: str = field(default_factory=lambda: _env("ORCH_API_KEY", ""))
    prices: dict = field(default_factory=lambda: {**DEFAULT_PRICES, **json.loads(_env("PRICES_JSON", "{}"))})

    def cost_usd(self, model, prompt_tokens, completion_tokens):
        price_in, price_out = self.prices.get(model, [0.0, 0.0])
        return (prompt_tokens * price_in + completion_tokens * price_out) / 1_000_000
