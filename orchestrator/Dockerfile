# syntax=docker/dockerfile:1
# Multi-stage: las dependencias se instalan en 'builder'; la imagen final solo lleva el venv y el código.
FROM python:3.12-slim AS builder
WORKDIR /build
COPY orchestrator/requirements.txt requirements.txt
RUN python -m venv /venv && /venv/bin/pip install --no-cache-dir -r requirements.txt

FROM python:3.12-slim
ENV PATH=/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
# Parches de seguridad del sistema operativo. El escaneo de Trivy en el pipeline detectó
# vulnerabilidades altas ya corregidas en Debian (openssl, zstd) que la imagen base aún no incluía.
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir -p /data/traces && chown -R 10001 /data
COPY --from=builder /venv /venv
WORKDIR /app
COPY orchestrator/orch ./orch
COPY tools/schemas ./schemas
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
CMD ["uvicorn", "orch.main:app", "--host", "0.0.0.0", "--port", "8000"]
