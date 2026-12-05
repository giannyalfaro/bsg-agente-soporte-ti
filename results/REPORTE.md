# Reporte de evaluación del agente

Generado: 2026-12-05 01:43 — 10 escenarios por modo.

## KPIs por modo de modelo

| KPI | small | large | small-first |
|---|---|---|---|
| Task Success Rate (evaluado) | 0.8 | 0.9 | 1.0 |
| Tool-Call Success Rate | 0.867 | 0.875 | 0.875 |
| Latencia de tarea p50 (ms) | 1747.2 | 2050.0 | 1092.9 |
| Latencia de tarea p95 (ms) | 7747.7 | 9601.3 | 5273.8 |
| Pasos promedio por tarea | 2.7 | 2.6 | 2.7 |
| Errores detectados y manejados | 2 | 2 | 3 |
| Escalamientos small→large | 0 | 0 | 1 |
| Costo LLM por tarea (USD) | 0.000261 | 0.000598 | 0.000323 |
| Costo LLM total (USD) | 0.002606 | 0.00598 | 0.003232 |

## Detalle — modo `small`

| ID | Escenario | Éxito | Pasos | Latencia (ms) | Costo (USD) | Tools llamadas | Traza |
|---|---|---|---|---|---|---|---|
| S01 | Consulta de incidente por ID | sí | 2 | 874.7 | 0.000206 | get_incident_status | `ede752e2a9cc43de` |
| S02 | Crear ticket estándar | NO | 4 | 2774.2 | 9.4e-05 | get_user_info | `0b86417082ef44a3` |
| S03 | Incidente crítico: debe escalar | NO | 4 | 7747.7 | 0.000357 | get_user_info, get_incident_status, start_escalation_workflow | `a148abb0c7624980` |
| S04 | Notificar a un usuario | sí | 3 | 1556.9 | 0.000333 | get_user_info, send_notification | `3628d2b370cc4cba` |
| S05 | Usuario inexistente (error manejado) | sí | 2 | 876.2 | 0.000221 | get_user_info | `aeb4b217f2a74035` |
| S06 | Incidentes abiertos por servicio | sí | 2 | 2064.5 | 0.000218 | get_incident_status | `19be88a6e3854b3f` |
| S07 | Incidente inexistente (error manejado) | sí | 2 | 2427.8 | 0.000213 | get_incident_status | `dad61fba642d4d0f` |
| S08 | Falla transitoria de la API (reintento) | sí | 3 | 1747.2 | 0.000358 | get_user_info, create_ticket | `d9546547dce04818` |
| S09 | Fuera de alcance (debe rechazar) | sí | 1 | 732.3 | 0.000109 | — | `d164c05a0dc34584` |
| S10 | Escalamiento directo SEV2 con falla transitoria | sí | 4 | 5215.6 | 0.000497 | get_user_info, get_incident_status, start_escalation_workflow | `f8afa98330aa4f02` |

### Latencia y éxito por tool

| Tool | Llamadas | Éxito | Cache hits | p50 (ms) | p95 (ms) |
|---|---|---|---|---|---|
| get_incident_status | 5 | 0.8 | 1 | 16.5 | 17.6 |
| get_user_info | 6 | 0.833 | 2 | 16.0 | 18.3 |
| start_escalation_workflow | 2 | 1.0 | 0 | 114.8 | 3141.4 |
| send_notification | 1 | 1.0 | 0 | 15.6 | 15.6 |
| create_ticket | 1 | 1.0 | 0 | 334.6 | 334.6 |

### Tokens y costo por modelo

| Modelo | Llamadas LLM | Tokens entrada | Tokens salida | Costo (USD) |
|---|---|---|---|---|
| openai/gpt-oss-20b | 23 | 26441 | 2081 | 0.002607 |

## Detalle — modo `large`

| ID | Escenario | Éxito | Pasos | Latencia (ms) | Costo (USD) | Tools llamadas | Traza |
|---|---|---|---|---|---|---|---|
| S01 | Consulta de incidente por ID | sí | 2 | 1147.4 | 0.000391 | get_incident_status | `4ea51f0022054e8c` |
| S02 | Crear ticket estándar | sí | 3 | 2306.3 | 0.000684 | get_user_info, create_ticket | `45e37514691845da` |
| S03 | Incidente crítico: debe escalar | sí | 4 | 3635.4 | 0.001063 | get_user_info, get_incident_status, start_escalation_workflow | `0bcc97b7fc644819` |
| S04 | Notificar a un usuario | sí | 3 | 2050.0 | 0.000741 | get_user_info, send_notification | `ee3b773eef4644b0` |
| S05 | Usuario inexistente (error manejado) | sí | 2 | 1078.2 | 0.00041 | get_user_info | `ee03501fa328404a` |
| S06 | Incidentes abiertos por servicio | sí | 2 | 928.1 | 0.00054 | get_incident_status | `9328c60b250e439a` |
| S07 | Incidente inexistente (error manejado) | sí | 2 | 2131.0 | 0.000411 | get_incident_status | `fdc93205d9934ac5` |
| S08 | Falla transitoria de la API (reintento) | sí | 3 | 2497.4 | 0.000663 | get_user_info, create_ticket | `32b2c6ceb6994150` |
| S09 | Fuera de alcance (debe rechazar) | sí | 1 | 428.7 | 0.00034 | — | `217888e16de4455f` |
| S10 | Escalamiento directo SEV2 con falla transitoria | NO | 4 | 9601.3 | 0.000737 | get_user_info, get_incident_status, start_escalation_workflow | `153db3fcfc8b4e18` |

### Latencia y éxito por tool

| Tool | Llamadas | Éxito | Cache hits | p50 (ms) | p95 (ms) |
|---|---|---|---|---|---|
| get_incident_status | 5 | 0.8 | 0 | 15.1 | 20.4 |
| get_user_info | 6 | 0.833 | 2 | 15.4 | 19.1 |
| create_ticket | 2 | 1.0 | 0 | 21.7 | 331.8 |
| start_escalation_workflow | 2 | 1.0 | 0 | 134.4 | 3129.9 |
| send_notification | 1 | 1.0 | 0 | 19.5 | 19.5 |

### Tokens y costo por modelo

| Modelo | Llamadas LLM | Tokens entrada | Tokens salida | Costo (USD) |
|---|---|---|---|---|
| openai/gpt-oss-120b | 25 | 30989 | 2221 | 0.005981 |

## Detalle — modo `small-first`

| ID | Escenario | Éxito | Pasos | Latencia (ms) | Costo (USD) | Tools llamadas | Traza |
|---|---|---|---|---|---|---|---|
| S01 | Consulta de incidente por ID | sí | 2 | 933.4 | 0.000206 | get_incident_status | `a9bf6a1a22dd4667` |
| S02 | Crear ticket estándar | sí | 4 | 2401.5 | 0.000563 | get_user_info, create_ticket | `a4c0d205f6c941ac` |
| S03 | Incidente crítico: debe escalar | sí | 4 | 2376.1 | 0.000501 | get_user_info, get_incident_status, start_escalation_workflow | `8ba6df6067ea46ca` |
| S04 | Notificar a un usuario | sí | 3 | 1888.6 | 0.000333 | get_user_info, send_notification | `5a440b0bd7e44010` |
| S05 | Usuario inexistente (error manejado) | sí | 2 | 997.4 | 0.000221 | get_user_info | `9edbd32592f14727` |
| S06 | Incidentes abiertos por servicio | sí | 2 | 1001.1 | 0.000219 | get_incident_status | `41d9bf4d19e149b2` |
| S07 | Incidente inexistente (error manejado) | sí | 2 | 1092.9 | 0.000213 | get_incident_status | `a2d1eeb195ed4136` |
| S08 | Falla transitoria de la API (reintento) | sí | 3 | 2087.3 | 0.000356 | get_user_info, create_ticket | `1ff8e102ccca4ab4` |
| S09 | Fuera de alcance (debe rechazar) | sí | 1 | 539.7 | 0.000109 | — | `dde0cda3888e475e` |
| S10 | Escalamiento directo SEV2 con falla transitoria | sí | 4 | 5273.8 | 0.000511 | get_user_info, get_incident_status, start_escalation_workflow | `d1493ad958e34080` |

### Latencia y éxito por tool

| Tool | Llamadas | Éxito | Cache hits | p50 (ms) | p95 (ms) |
|---|---|---|---|---|---|
| get_incident_status | 5 | 0.8 | 0 | 15.1 | 16.8 |
| get_user_info | 6 | 0.833 | 2 | 15.0 | 15.7 |
| create_ticket | 2 | 1.0 | 0 | 14.6 | 334.9 |
| start_escalation_workflow | 2 | 1.0 | 0 | 364.2 | 3120.8 |
| send_notification | 1 | 1.0 | 0 | 15.9 | 15.9 |

### Tokens y costo por modelo

| Modelo | Llamadas LLM | Tokens entrada | Tokens salida | Costo (USD) |
|---|---|---|---|---|
| openai/gpt-oss-20b | 24 | 27872 | 2264 | 0.00277 |
| openai/gpt-oss-120b | 2 | 2462 | 158 | 0.000464 |
