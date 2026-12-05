"""APIs internas simuladas para la nube: una función Lambda con estado en DynamoDB.

Misma interfaz que el contenedor local (mock_apis/mockapi), pero las tools la invocan con
lambda:InvokeFunction en lugar de HTTP, así no hay ningún endpoint público.

Evento:    {"method": "POST", "path": "/tickets", "body": {...}, "headers": {"Idempotency-Key": "..."}}
Respuesta: {"status": 200, "body": {...}}
"""
import json
import os
from urllib.parse import parse_qs, urlsplit

from data import INCIDENTS, USERS

FAULT_TARGETS = {"users", "incidents", "tickets", "notifications"}


class MemoryStore:
    """Almacén en memoria (pruebas). Una Lambda real no conserva memoria entre invocaciones."""

    def __init__(self):
        self.items, self.counters = {}, {}

    def get(self, pk):
        return self.items.get(pk)

    def put(self, pk, item):
        self.items[pk] = item

    def put_new(self, pk, item):
        if pk in self.items:
            return False
        self.items[pk] = item
        return True

    def next_id(self, name):
        self.counters[name] = self.counters.get(name, 0) + 1
        return self.counters[name]

    def set_fault(self, target, count):
        self.counters["fault#" + target] = count

    def take_fault(self, target):
        if self.counters.get("fault#" + target, 0) > 0:
            self.counters["fault#" + target] -= 1
            return True
        return False

    def list(self, prefix):
        return [v for k, v in sorted(self.items.items()) if k.startswith(prefix)]

    def clear(self):
        self.items.clear()
        self.counters.clear()


class DynamoStore:
    """Tabla DynamoDB con clave 'pk'. Escrituras condicionales para idempotencia y contadores atómicos."""

    def __init__(self, table_name):
        import boto3
        self.table = boto3.resource("dynamodb").Table(table_name)
        self.conflict = boto3.client("dynamodb").exceptions.ConditionalCheckFailedException

    def get(self, pk):
        item = self.table.get_item(Key={"pk": pk}, ConsistentRead=True).get("Item")
        return json.loads(item["doc"]) if item else None

    def put(self, pk, item):
        self.table.put_item(Item={"pk": pk, "doc": json.dumps(item, ensure_ascii=False)})

    def put_new(self, pk, item):
        try:
            self.table.put_item(Item={"pk": pk, "doc": json.dumps(item, ensure_ascii=False)},
                                ConditionExpression="attribute_not_exists(pk)")
            return True
        except self.conflict:
            return False

    def next_id(self, name):
        out = self.table.update_item(
            Key={"pk": "seq#" + name}, UpdateExpression="ADD #c :one",
            ExpressionAttributeNames={"#c": "cnt"}, ExpressionAttributeValues={":one": 1}, ReturnValues="UPDATED_NEW")
        return int(out["Attributes"]["cnt"])

    def set_fault(self, target, count):
        self.table.put_item(Item={"pk": "fault#" + target, "cnt": count})

    def take_fault(self, target):
        try:
            self.table.update_item(
                Key={"pk": "fault#" + target}, UpdateExpression="SET #c = #c - :one", ConditionExpression="#c > :zero",
                ExpressionAttributeNames={"#c": "cnt"}, ExpressionAttributeValues={":one": 1, ":zero": 0})
            return True
        except self.conflict:
            return False

    def _scan(self):
        kwargs = {"ConsistentRead": True}
        while True:
            page = self.table.scan(**kwargs)
            yield from page.get("Items", [])
            if "LastEvaluatedKey" not in page:
                return
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def list(self, prefix):
        items = sorted((i for i in self._scan() if i["pk"].startswith(prefix)), key=lambda i: i["pk"])
        return [json.loads(i["doc"]) for i in items]

    def clear(self):
        with self.table.batch_writer() as batch:
            for item in list(self._scan()):
                batch.delete_item(Key={"pk": item["pk"]})


def _create(store, kind, prefix, first_id, key, record):
    """Creación idempotente: la misma Idempotency-Key devuelve siempre el mismo recurso."""
    if not isinstance(key, str) or len(key) < 8:
        return 422, {"detail": "falta el header Idempotency-Key"}
    id_field = f"{kind}_id"
    existing = store.get(f"{kind}key#{key}")
    if existing is None:
        new_id = f"{prefix}-{first_id + store.next_id(kind) - 1}"
        if store.put_new(f"{kind}key#{key}", {id_field: new_id}):
            item = {id_field: new_id, **record}
            store.put(f"{kind}#{new_id}", item)
            return 200, {**item, "created": True}
        existing = store.get(f"{kind}key#{key}")  # otra invocación ganó la carrera
    return 200, {**store.get(f"{kind}#{existing[id_field]}"), "created": False}


def route(method, path, body, headers, store):
    parts = urlsplit(path)
    segments = [s for s in parts.path.split("/") if s]
    query = {k: v[0] for k, v in parse_qs(parts.query).items()}
    body = body or {}
    key = {k.lower(): v for k, v in (headers or {}).items()}.get("idempotency-key")
    resource = segments[0] if segments else ""

    if resource in FAULT_TARGETS and store.take_fault(resource):
        return 503, {"detail": "servicio no disponible (falla simulada)"}

    if method == "GET" and segments == ["health"]:
        return 200, {"status": "ok"}
    if method == "GET" and resource == "users" and len(segments) == 2:
        user = USERS.get(segments[1])
        return (200, user) if user else (404, {"detail": "usuario no encontrado"})
    if method == "GET" and resource == "incidents" and len(segments) == 2:
        incident = INCIDENTS.get(segments[1])
        return (200, incident) if incident else (404, {"detail": "incidente no encontrado"})
    if method == "GET" and segments == ["incidents"]:
        service = query.get("service", "")
        items = [i for i in INCIDENTS.values() if i["service"] == service and i["status"] != "resuelto"]
        return 200, {"service": service, "open_incidents": items, "count": len(items)}
    if method == "POST" and segments == ["tickets"]:
        user = USERS.get(body.get("user_id"))
        if user is None:
            return 422, {"detail": f"el usuario {body.get('user_id')} no existe"}
        if not user["active"]:
            return 422, {"detail": f"el usuario {body.get('user_id')} está inactivo"}
        if body.get("incident_id") and body["incident_id"] not in INCIDENTS:
            return 422, {"detail": f"el incidente {body['incident_id']} no existe"}
        if body.get("priority") not in {"P1", "P2", "P3", "P4"} or not body.get("summary"):
            return 422, {"detail": "ticket inválido"}
        record = {"status": "abierto", "user_id": body["user_id"], "summary": body["summary"],
                  "priority": body["priority"], "incident_id": body.get("incident_id")}
        return _create(store, "ticket", "TCK", 3001, key, record)
    if method == "GET" and segments == ["tickets"]:
        return 200, {"tickets": store.list("ticket#")}
    if method == "POST" and segments == ["notifications"]:
        if body.get("channel") not in {"email", "teams"} or not body.get("recipient") or not body.get("body"):
            return 422, {"detail": "notificación inválida"}
        record = {"status": "enviado", "delivery": "simulado", "channel": body["channel"],
                  "recipient": body["recipient"], "body": body["body"]}
        return _create(store, "notification", "NTF", 5001, key, record)
    if method == "GET" and segments == ["notifications"]:
        return 200, {"notifications": store.list("notification#")}
    if method == "POST" and segments == ["admin", "faults"]:
        if body.get("target") not in FAULT_TARGETS or not isinstance(body.get("fail_next"), int):
            return 422, {"detail": "falla inválida"}
        store.set_fault(body["target"], body["fail_next"])
        return 200, {"faults": {body["target"]: body["fail_next"]}}
    if method == "POST" and segments == ["admin", "reset"]:
        store.clear()
        return 200, {"status": "reset"}
    return 404, {"detail": "ruta no encontrada"}


_store = None


def handler(event, context=None):
    global _store
    if _store is None:
        _store = DynamoStore(os.environ["TABLE_NAME"])
    status, body = route(event.get("method", "GET"), event.get("path", "/"), event.get("body"), event.get("headers"), _store)
    print(json.dumps({"event": "mock_api", "method": event.get("method"), "path": event.get("path"), "status": status}))
    return {"status": status, "body": body}
