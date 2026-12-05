"""Orchestrator backend del agente (FastAPI)."""
import os
import pathlib

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .agent import MODES, run_task
from .config import Settings
from .llm import GroqClient
from .telemetry import Metrics, Trace
from .tools_client import ToolRegistry

settings = Settings()
app = FastAPI(title="Agente de soporte TI - Orchestrator", version="1.0.0")
metrics = Metrics()
_state = {}


def get_llm():
    if "llm" not in _state:
        _state["llm"] = GroqClient(settings)
    return _state["llm"]


def get_tools():
    if "tools" not in _state:
        _state["tools"] = ToolRegistry(settings)
    return _state["tools"]


def check_api_key(x_api_key: str = Header(default="")):
    if settings.orch_api_key and x_api_key != settings.orch_api_key:
        raise HTTPException(401, "API key inválida")


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    mode: str = Field(default="small-first")


UI_FILE = pathlib.Path(__file__).parent / "static" / "index.html"


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def web_ui():
    """Interfaz web de chat: una página estática que consume POST /chat."""
    return UI_FILE.read_text(encoding="utf-8")


@app.get("/health")
def health():
    return {"status": "ok", "llm_configured": bool(settings.groq_api_key),
            "models": {"small": settings.model_small, "large": settings.model_large}}


@app.get("/tools", dependencies=[Depends(check_api_key)])
def list_tools(tools: ToolRegistry = Depends(get_tools)):
    return {"tools": list(tools.specs.values())}


@app.post("/chat", dependencies=[Depends(check_api_key)])
def chat(req: ChatRequest, llm=Depends(get_llm), tools: ToolRegistry = Depends(get_tools)):
    if req.mode not in MODES:
        raise HTTPException(422, f"mode debe ser uno de {MODES}")
    if len(req.message) > settings.max_input_chars:
        raise HTTPException(422, f"el mensaje supera {settings.max_input_chars} caracteres")
    if not settings.groq_api_key and isinstance(llm, GroqClient):
        raise HTTPException(503, "falta configurar GROQ_API_KEY en el archivo .env")
    summary = run_task(req.message, req.mode, llm, tools, Trace(settings.trace_dir), settings)
    metrics.record_task(summary)
    return summary


@app.get("/metrics", dependencies=[Depends(check_api_key)])
def get_metrics():
    return metrics.snapshot()


@app.post("/metrics/reset", dependencies=[Depends(check_api_key)])
def reset_metrics():
    metrics.reset()
    return {"status": "reset"}


@app.get("/traces/{trace_id}", dependencies=[Depends(check_api_key)])
def get_trace(trace_id: str):
    if not trace_id.isalnum():
        raise HTTPException(422, "trace_id inválido")
    path = os.path.join(settings.trace_dir, f"{trace_id}.jsonl")
    if not os.path.exists(path):
        raise HTTPException(404, "traza no encontrada")
    with open(path, encoding="utf-8") as fh:
        return {"trace_id": trace_id, "events": [__import__("json").loads(line) for line in fh if line.strip()]}
