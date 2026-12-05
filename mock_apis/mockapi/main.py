"""APIs internas simuladas (directorio, incidentes, tickets, notificaciones).

Todos los datos son FICTICIOS ("Banco Andino Demo"). Incluye inyección de fallas
(/admin/faults) para demostrar reintentos y manejo de errores.
"""
import itertools
import os
import smtplib
import threading
from email.message import EmailMessage

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="APIs internas simuladas", version="1.0.0")
_lock = threading.Lock()

USERS = {
    "U-1001": {"user_id": "U-1001", "name": "Ana Quispe", "email": "ana.quispe@bancoandino.example",
               "squad": "App Móvil", "role": "Analista QA", "active": True},
    "U-1002": {"user_id": "U-1002", "name": "Luis Paredes", "email": "luis.paredes@bancoandino.example",
               "squad": "Web", "role": "Desarrollador backend", "active": True},
    "U-1003": {"user_id": "U-1003", "name": "Carla Rojas", "email": "carla.rojas@bancoandino.example",
               "squad": "Pagos Abiertos", "role": "Product Owner", "active": True},
    "U-1004": {"user_id": "U-1004", "name": "Jorge Huamán", "email": "jorge.huaman@bancoandino.example",
               "squad": "Web", "role": "Practicante", "active": False},
}
INCIDENTS = {
    "INC-2001": {"incident_id": "INC-2001", "service": "app-movil", "severity": "SEV1", "status": "investigando",
                 "summary": "El login biométrico falla en Android 14"},
    "INC-2002": {"incident_id": "INC-2002", "service": "web", "severity": "SEV3", "status": "mitigado",
                 "summary": "Lentitud en la descarga de estados de cuenta"},
    "INC-2003": {"incident_id": "INC-2003", "service": "pagos-abiertos", "severity": "SEV2", "status": "investigando",
                 "summary": "Timeouts intermitentes en la API de pagos con QR"},
    "INC-2004": {"incident_id": "INC-2004", "service": "pipeline-ci", "severity": "SEV4", "status": "resuelto",
                 "summary": "Cola de builds saturada"},
}
STATE = {}


def _reset():
    STATE.update(tickets={}, ticket_keys={}, notifs={}, notif_keys={},
                 faults={}, tseq=itertools.count(3001), nseq=itertools.count(5001))


_reset()


def _fault(target):
    with _lock:
        if STATE["faults"].get(target, 0) > 0:
            STATE["faults"][target] -= 1
            raise HTTPException(503, "servicio no disponible (falla simulada)")


def _deliver_email(notif):
    """Entrega el correo en el buzón de demostración (Mailpit) si SMTP_HOST está definido.

    Es un servidor de correo de pruebas dentro de Docker: captura los mensajes y nunca los envía a internet.
    """
    host = os.environ.get("SMTP_HOST")
    if not host:
        return "simulado"
    msg = EmailMessage()
    msg["From"] = "Soporte TI <soporte-ti@bancoandino.example>"
    msg["To"] = notif["recipient"]
    msg["Subject"] = f"[Soporte TI] Aviso {notif['notification_id']}"
    msg.set_content(notif["body"])
    try:
        with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", "1025")), timeout=3) as smtp:
            smtp.send_message(msg)
        return "buzon-demo"
    except (OSError, smtplib.SMTPException):
        return "no-entregado"


class TicketIn(BaseModel):
    user_id: str
    summary: str = Field(min_length=1, max_length=300)
    priority: str = Field(pattern="^P[1-4]$")
    incident_id: str | None = None


class NotificationIn(BaseModel):
    channel: str = Field(pattern="^(email|teams)$")
    recipient: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=1000)


class FaultIn(BaseModel):
    target: str = Field(pattern="^(users|incidents|tickets|notifications)$")
    fail_next: int = Field(ge=0, le=50)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/users/{user_id}")
def get_user(user_id: str):
    _fault("users")
    if user_id not in USERS:
        raise HTTPException(404, "usuario no encontrado")
    return USERS[user_id]


@app.get("/incidents/{incident_id}")
def get_incident(incident_id: str):
    _fault("incidents")
    if incident_id not in INCIDENTS:
        raise HTTPException(404, "incidente no encontrado")
    return INCIDENTS[incident_id]


@app.get("/incidents")
def list_incidents(service: str):
    _fault("incidents")
    items = [i for i in INCIDENTS.values() if i["service"] == service and i["status"] != "resuelto"]
    return {"service": service, "open_incidents": items, "count": len(items)}


@app.post("/tickets")
def create_ticket(body: TicketIn, idempotency_key: str = Header(min_length=8)):
    _fault("tickets")
    if body.user_id not in USERS:
        raise HTTPException(422, f"el usuario {body.user_id} no existe")
    if not USERS[body.user_id]["active"]:
        raise HTTPException(422, f"el usuario {body.user_id} está inactivo")
    if body.incident_id and body.incident_id not in INCIDENTS:
        raise HTTPException(422, f"el incidente {body.incident_id} no existe")
    with _lock:
        if idempotency_key in STATE["ticket_keys"]:
            return {**STATE["tickets"][STATE["ticket_keys"][idempotency_key]], "created": False}
        ticket_id = f"TCK-{next(STATE['tseq'])}"
        STATE["tickets"][ticket_id] = {"ticket_id": ticket_id, "status": "abierto", **body.model_dump()}
        STATE["ticket_keys"][idempotency_key] = ticket_id
        return {**STATE["tickets"][ticket_id], "created": True}


@app.get("/tickets")
def list_tickets():
    return {"tickets": list(STATE["tickets"].values())}


@app.post("/notifications")
def send_notification(body: NotificationIn, idempotency_key: str = Header(min_length=8)):
    _fault("notifications")
    with _lock:
        if idempotency_key in STATE["notif_keys"]:
            return {**STATE["notifs"][STATE["notif_keys"][idempotency_key]], "created": False}
        notif_id = f"NTF-{next(STATE['nseq'])}"
        record = {"notification_id": notif_id, "status": "enviado", "delivery": "simulado", **body.model_dump()}
        STATE["notifs"][notif_id] = record
        STATE["notif_keys"][idempotency_key] = notif_id
    if body.channel == "email":  # solo la primera vez: un reintento idempotente no reenvía el correo
        record["delivery"] = _deliver_email(record)
    return {**record, "created": True}


@app.get("/notifications")
def list_notifications():
    return {"notifications": list(STATE["notifs"].values())}


@app.post("/admin/faults")
def set_fault(body: FaultIn):
    """Hace fallar con 503 las próximas N llamadas a un recurso (para demos de reintentos)."""
    with _lock:
        STATE["faults"][body.target] = body.fail_next
    return {"faults": STATE["faults"]}


@app.post("/admin/reset")
def reset():
    with _lock:
        _reset()
    return {"status": "reset"}
