# Imagen de la API (producción). Multi-arquitectura: la VM es arm64 (Oracle A1); CI construye amd64.
# Construir desde apps/api: docker compose -f infra/docker-compose.prod.yml build
FROM python:3.12-slim-bookworm AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
COPY requirements.txt /tmp/requirements.txt
RUN python -m venv /venv && /venv/bin/pip install -r /tmp/requirements.txt

FROM python:3.12-slim-bookworm
ENV PATH=/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ENV=production \
    STORAGE_DIR=/data/storage
# Usuario sin privilegios ni shell de entrada; dueño del almacenamiento (la app aplica chmod 0700 en cada acceso)
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app \
    && mkdir -p /data/storage && chown app:app /data/storage && chmod 0700 /data/storage
COPY --from=build /venv /venv
WORKDIR /app
COPY --chown=root:root alembic.ini ./
COPY --chown=root:root migrations ./migrations
COPY --chown=root:root app ./app
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4).status == 200 else 1)"]
# Sin reload. La IP del cliente la decide app/client_ip.py con TRUSTED_PROXIES (no uvicorn) y el log de acceso es el
# de Caddy, filtrado (uvicorn registraría la query string: el enlace de invitación lleva el token).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--no-proxy-headers", "--no-access-log"]
