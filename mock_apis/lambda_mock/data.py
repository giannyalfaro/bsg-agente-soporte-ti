"""Datos ficticios (los mismos que mock_apis/mockapi/main.py; un test verifica que no diverjan)."""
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
