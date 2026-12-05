# Imagen base oficial de AWS Lambda: es el mismo runtime que corre en la nube e incluye el
# Runtime Interface Emulator, que expone la función por HTTP para invocarla en local.
# Las tools usan solo la librería estándar, así que no hay etapa de build ni dependencias.
FROM public.ecr.aws/lambda/python:3.12
COPY handlers ${LAMBDA_TASK_ROOT}/handlers
CMD ["handlers.get_user_info.handler"]
