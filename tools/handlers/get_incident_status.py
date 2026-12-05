"""Tool: get_incident_status — estado de un incidente por ID, o incidentes abiertos de un servicio (solo lectura)."""
from . import common

SERVICES = {"app-movil", "web", "pagos-abiertos", "pipeline-ci"}


@common.tool("get_incident_status")
def handler(event):
    if event.get("incident_id"):
        incident_id = common.require(event, "incident_id", pattern_prefix="INC-")
        try:
            return common.call_api("GET", f"/incidents/{incident_id}")
        except common.NotFound:
            raise common.NotFound(f"no existe el incidente {incident_id}", code="INCIDENT_NOT_FOUND")
    if event.get("service"):
        service = common.require(event, "service", choices=SERVICES)
        return common.call_api("GET", f"/incidents?service={service}")
    raise common.ValidationError("debes enviar 'incident_id' o 'service'")
