# Despliegue en AWS (incluye las APIs simuladas en la nube)

> **Estado:** desplegado y probado el 5 de diciembre de 2026 en una cuenta propia, región `us-east-2`,
> con `infra/template.yaml`. La variante para AWS Academy (`template-learnerlab.yaml`) no se ha ejecutado.
>
> **Región:** las cuentas nuevas de AWS pueden tener restringidas algunas regiones. Si `sam deploy`
> responde `AccessDenied ... explicit deny in a service control policy`, usa la región que muestra tu
> consola (en este proyecto, `us-east-2`) en lugar de `us-east-1`.

## Qué se despliega

| Recurso | Nombre | Para qué |
|---|---|---|
| 5 funciones Lambda | `agente-ti-get-user-info`, `...-get-incident-status`, `...-create-ticket`, `...-send-notification`, `...-start-escalation-workflow` | Las tools del agente |
| 1 función Lambda | `agente-ti-mock-apis` | **APIs internas simuladas** |
| 1 tabla DynamoDB | `agente-ti-mock` | Tickets, avisos, claves de idempotencia y fallas inyectadas |
| 1 máquina de estados | `agente-ti-incident-escalation` | Workflow de escalamiento (Step Functions) |

### Cómo funcionan las APIs simuladas en la nube

En local son un contenedor FastAPI con datos en memoria. Una Lambda no conserva memoria entre
invocaciones, así que en la nube:

- La lógica vive en `mock_apis/lambda_mock/app.py` (mismas rutas y reglas que la versión local).
- El estado se guarda en DynamoDB. La idempotencia usa escrituras condicionales, así dos
  invocaciones simultáneas con la misma clave nunca crean dos tickets.
- Las tools **no** la llaman por HTTP: usan `lambda:InvokeFunction`. No existe ningún endpoint público.
- El cambio se activa solo con la variable `MOCK_API_FUNCTION`, que la plantilla ya define.

No tienes que tocar código: basta con desplegar la plantilla.

## Paso 1. Herramientas en tu laptop (una sola vez)

1. Instala **AWS CLI v2** y **AWS SAM CLI** con sus instaladores para Windows.
2. Verifica en PowerShell: `aws --version` y `sam --version`.
3. Docker Desktop debe estar en ejecución (lo usa `sam build --use-container`).

## Paso 2. Credenciales

### Opción A: AWS Academy Learner Lab

1. En el laboratorio pulsa **Start Lab** y espera el círculo verde.
2. Abre **AWS Details** y, en *AWS CLI*, pulsa **Show**.
3. Copia el bloque completo en `C:\Users\<tu-usuario>\.aws\credentials` (reemplaza el contenido anterior).
4. Crea `C:\Users\<tu-usuario>\.aws\config` con:
   ```
   [default]
   region = us-east-1
   ```
5. Verifica: `aws sts get-caller-identity` y `aws iam get-role --role-name LabRole`.

Las credenciales caducan al terminar la sesión (unas 4 horas). Al iniciar otra, repite los pasos 2 y 3.
Usa la plantilla `infra/template-learnerlab.yaml`, que asigna el rol `LabRole` en lugar de crear roles.

### Opción B: cuenta propia

Crea un usuario IAM para el despliegue, genera sus claves y ejecuta `aws configure`.
Usa la plantilla `infra/template.yaml`, que crea roles con permisos mínimos por función.

## Paso 3. Desplegar

```powershell
# Learner Lab
sam build -t infra/template-learnerlab.yaml --use-container
sam deploy --stack-name agente-ti --resolve-s3 --capabilities CAPABILITY_IAM --region us-east-1

# Cuenta propia (la usada en este proyecto):
sam build -t infra/template.yaml --use-container
sam deploy --stack-name agente-ti --resolve-s3 --capabilities CAPABILITY_IAM --region us-east-2
```

Tarda unos 3 a 5 minutos. Al final debe decir `Successfully created/updated stack - agente-ti`.

## Paso 4. Probar en la nube

```powershell
# Una tool
Set-Content evento.json '{"user_id": "U-1001"}'
aws lambda invoke --function-name agente-ti-get-user-info --cli-binary-format raw-in-base64-out --payload file://evento.json salida.json
type salida.json

# El workflow: en la consola, Step Functions > agente-ti-incident-escalation > Start execution, con:
# {"incident_id": "INC-2001", "user_id": "U-1001", "summary": "Prueba desde la consola"}
```

Para ver los reintentos, inyecta dos fallas antes de iniciar el workflow:

```powershell
Set-Content falla.json '{"method": "POST", "path": "/admin/faults", "body": {"target": "tickets", "fail_next": 2}}'
aws lambda invoke --function-name agente-ti-mock-apis --cli-binary-format raw-in-base64-out --payload file://falla.json salida.json
```

## Paso 5. Conectar el agente a la nube

1. Agrega a tu `.env` (sin subirlo a Git):
   ```
   AWS_ACCESS_KEY_ID=...
   AWS_SECRET_ACCESS_KEY=...
   AWS_SESSION_TOKEN=...        # solo Learner Lab
   AWS_DEFAULT_REGION=us-east-1
   ```
2. Cambia al modo nube:
   ```powershell
   docker compose down
   docker compose -f docker-compose.aws.yml up -d --build --wait
   python scripts/chat.py
   ```
3. Evaluación contra la nube: `pip install boto3` y luego `python scripts/eval.py --aws`.

El orchestrator sigue en tu laptop; las tools, el workflow y las APIs simuladas corren en AWS.

## Paso 6. Pipeline con despliegue automático

En GitHub, en *Settings > Secrets and variables > Actions*:

| Tipo | Nombre | Valor |
|---|---|---|
| Secret | `AWS_ACCESS_KEY_ID` | de AWS Details |
| Secret | `AWS_SECRET_ACCESS_KEY` | de AWS Details |
| Secret | `AWS_SESSION_TOKEN` | de AWS Details (solo Learner Lab) |
| Variable | `AWS_REGION` | `us-east-1` |
| Variable | `SAM_TEMPLATE` | `infra/template-learnerlab.yaml` |
| Variable | `AWS_DEPLOY` | `true` |

Con eso, cada push a `main` ejecuta pruebas, build, escaneo y `sam deploy`. En Learner Lab los tres
secrets hay que actualizarlos en cada sesión.

## Paso 7. Evidencias para el informe y el video

- **CloudWatch > Log groups:** `/aws/lambda/agente-ti-*` (un log JSON por invocación de tool).
- **Step Functions:** el grafo de la ejecución con los reintentos en el historial de eventos.
- **DynamoDB > agente-ti-mock > Explore items:** tickets y avisos creados.
- **Lambda > Monitor:** invocaciones, duración y errores por función.

## Paso 8. Limpieza

```powershell
sam delete --stack-name agente-ti
```

En Learner Lab pulsa también **End Lab**.

## Limitaciones conocidas

- En Step Functions el nombre de una ejecución no se puede reutilizar: si un escalamiento del mismo
  usuario e incidente ya se ejecutó, la tool devuelve el resultado de esa ejecución en vez de crear otra.
  En la evaluación, los escenarios de escalamiento solo se ejecutan de verdad la primera vez.
- Si `LabRole` no permite que Step Functions lo asuma, el despliegue fallará en `EscalationStateMachine`.
  Copia el mensaje de error completo para corregir la plantilla.
- La tool `start_escalation_workflow` espera hasta 20 segundos el resultado del workflow.
- **Arranque en frío:** con 128 MB la primera invocación superó los 10 segundos de límite al cargar la
  librería de AWS en dos funciones encadenadas. Se resolvió con 512 MB y 30 segundos de límite.

## Si algo falla

| Síntoma | Causa probable | Qué hacer |
|---|---|---|
| `ExpiredToken` | La sesión del laboratorio terminó | Start Lab y vuelve a copiar las credenciales |
| `is not authorized to perform: iam:CreateRole` | Usaste `template.yaml` en Learner Lab | Usa `template-learnerlab.yaml` |
| `Binary validation failed for python` | Falta Python 3.12 local | Agrega `--use-container` a `sam build` |
| El agente responde `TOOL_UNREACHABLE` | El orchestrator no tiene credenciales o región | Revisa las variables `AWS_*` en `.env` y reinicia |
