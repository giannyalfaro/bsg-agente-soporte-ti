"""Buzón de demostración: el aviso por email se entrega por SMTP una sola vez y nunca rompe la tool."""
import smtplib

from mockapi import main as mockapi


class FakeSMTP:
    sent = []

    def __init__(self, host, port, timeout=None):
        self.address = (host, port)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def send_message(self, msg):
        FakeSMTP.sent.append((self.address, msg))


EVENT = {"channel": "email", "recipient": "carla.rojas@bancoandino.example", "body": "INC-2003 sigue en investigación"}


def test_email_goes_to_demo_mailbox_once(handlers, monkeypatch):
    FakeSMTP.sent = []
    monkeypatch.setenv("SMTP_HOST", "mailpit")
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    first = handlers["send_notification"](dict(EVENT))
    second = handlers["send_notification"](dict(EVENT))  # reintento idempotente
    assert first["data"]["delivery"] == "buzon-demo" and second["data"]["created"] is False
    assert len(FakeSMTP.sent) == 1
    address, msg = FakeSMTP.sent[0]
    assert address == ("mailpit", 1025) and msg["To"] == EVENT["recipient"]
    assert msg["Subject"] == "[Soporte TI] Aviso NTF-5001" and "INC-2003" in msg.get_content()


def test_teams_channel_is_not_emailed(handlers, monkeypatch):
    FakeSMTP.sent = []
    monkeypatch.setenv("SMTP_HOST", "mailpit")
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    out = handlers["send_notification"]({"channel": "teams", "recipient": "guardia", "body": "aviso"})
    assert out["data"]["delivery"] == "simulado" and FakeSMTP.sent == []


def test_without_smtp_it_stays_simulated(handlers, monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    assert handlers["send_notification"](dict(EVENT))["data"]["delivery"] == "simulado"


def test_mail_server_down_does_not_break_the_tool(handlers, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("SMTP_PORT", "9")  # puerto sin servicio
    out = handlers["send_notification"](dict(EVENT))
    assert out["ok"] and out["data"]["delivery"] == "no-entregado"
    assert mockapi.STATE["notifs"]
