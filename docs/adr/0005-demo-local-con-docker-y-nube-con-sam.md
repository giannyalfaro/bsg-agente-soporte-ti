# ADR-0005: Demo local con Docker Compose y despliegue en AWS con SAM

- **Estado:** Aceptado
- **Fecha:** 2026-12-03
- **Autor:** Romie Alfaro

## Contexto
La entrega debe poder demostrarse sin cuenta de nube, pero el diseño debe ser desplegable.

## Decisión
- **Local:** Docker Compose con ocho contenedores. Las tools corren en la imagen base oficial de
  Lambda (con Runtime Interface Emulator), invocadas por HTTP.
- **Nube:** plantilla **AWS SAM** con las cinco funciones, la máquina de estados y sus permisos.
- El orchestrator cambia de modo con `TOOL_INVOKE_MODE` (`local` o `aws`), sin cambios de código.
- **CI/CD** en GitHub Actions: lint, pruebas, build, escaneo con Trivy, prueba de humo del stack y
  despliegue condicionado a una variable del repositorio.
- Imágenes propias multi-stage, sin usuario root, con secretos fuera de la imagen.

## Alternativas consideradas
- **Terraform:** más general, pero SAM es más corto para Lambda y Step Functions.
- **Solo nube:** bloquea la demo si falla el aprovisionamiento.
- **`sam local`:** útil, pero no orquesta el resto del stack.

## Consecuencias
- (+) La demo se levanta con un comando y no genera costo de nube.
- (+) El mismo código de tools y la misma definición de workflow sirven en ambos entornos.
- (+) El despliegue con SAM se ejecutó en una cuenta propia (us-east-2) para tools, workflow y APIs simuladas.
- (−) El orchestrator no se desplegó en la nube y el job `deploy` del pipeline no se ha ejecutado.
- (−) La imagen base de Lambda corre como root en local; en AWS el servicio aplica su propio aislamiento.
