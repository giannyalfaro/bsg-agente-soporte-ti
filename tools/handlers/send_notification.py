"""Tool: send_notification — envía un aviso por email o Teams. Idempotente por 'idempotency_key'."""
from . import common

CHANNELS = {"email", "teams"}


@common.tool("send_notification")
def handler(event):
    channel = common.require(event, "channel", choices=CHANNELS)
    recipient = common.require(event, "recipient", max_len=120)
    body = common.require(event, "body", max_len=1000)
    if channel == "email" and "@" not in recipient:
        raise common.ValidationError("para el canal 'email' el destinatario debe ser un correo")
    key = common.idempotency_key(event, "notif", channel, recipient, body)
    return common.call_api(
        "POST", "/notifications",
        body={"channel": channel, "recipient": recipient, "body": body},
        headers={"Idempotency-Key": key},
    )
