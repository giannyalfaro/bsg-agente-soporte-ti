"""Tool: get_user_info — consulta un colaborador en el directorio interno (solo lectura)."""
from . import common


@common.tool("get_user_info")
def handler(event):
    user_id = common.require(event, "user_id", pattern_prefix="U-")
    try:
        return common.call_api("GET", f"/users/{user_id}")
    except common.NotFound:
        raise common.NotFound(f"no existe el usuario {user_id}", code="USER_NOT_FOUND")
