"""Tool: create_ticket — crea un ticket de soporte. Idempotente por 'idempotency_key'."""
from . import common

PRIORITIES = {"P1", "P2", "P3", "P4"}


@common.tool("create_ticket")
def handler(event):
    user_id = common.require(event, "user_id", pattern_prefix="U-")
    summary = common.require(event, "summary", max_len=300)
    priority = common.require(event, "priority", choices=PRIORITIES)
    incident_id = event.get("incident_id") or None
    if incident_id is not None:
        incident_id = common.require(event, "incident_id", pattern_prefix="INC-")
    key = common.idempotency_key(event, "ticket", user_id, incident_id, summary, priority)
    return common.call_api(
        "POST", "/tickets",
        body={"user_id": user_id, "summary": summary, "priority": priority, "incident_id": incident_id},
        headers={"Idempotency-Key": key},
    )
