# DataStage Data Definition Generator · imagen para IBM Code Engine / cualquier runtime de contenedores.
# Autor: Julio César García Hernández · https://www.linkedin.com/in/jcgarciahdz/
#
# Construcción (arquitectura linux/amd64; cpdctl no publica binario linux/arm64):
#   docker build --platform linux/amd64 -t datadef-generator .
# Ejecución (el token es OBLIGATORIO: sin él la app se niega a arrancar):
#   docker run --rm -p 8080:8080 -e APP_ACCESS_TOKEN="$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')" datadef-generator

# ---- 1) Interfaz Carbon ------------------------------------------------------------------------------
FROM node:22-bookworm-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- 2) Aplicación -----------------------------------------------------------------------------------
FROM python:3.12-slim-bookworm

ARG CPDCTL_VERSION=1.10.45
ARG CPDCTL_SHA256=efadc98ac000877098d7fb0970e7d3146727969d645bebebdee10c40e6775b32

# Java (JPype) y herramientas mínimas para descargar cpdctl
RUN apt-get update \
 && apt-get install -y --no-install-recommends default-jre-headless ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*

# cpdctl con versión y SHA-256 fijados (solo existe linux/amd64, ppc64le y s390x)
RUN [ "$(uname -m)" = "x86_64" ] || { echo "Esta imagen requiere linux/amd64 (cpdctl no publica linux/arm64)"; exit 1; } \
 && curl -fsSL -o /tmp/cpdctl.tgz "https://github.com/IBM/cpdctl/releases/download/v${CPDCTL_VERSION}/cpdctl_linux_amd64.tar.gz" \
 && echo "${CPDCTL_SHA256}  /tmp/cpdctl.tgz" | sha256sum -c - \
 && tar -xzf /tmp/cpdctl.tgz -C /usr/local/bin cpdctl \
 && chmod 0755 /usr/local/bin/cpdctl \
 && rm -f /tmp/cpdctl.tgz \
 && apt-get purge -y --auto-remove curl

RUN useradd --create-home --uid 10001 app
WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY run.py ./
COPY drivers/README.md ./drivers/README.md
COPY --from=frontend /build/frontend/dist ./frontend/dist

# Drivers incluidos: se descargan en la construcción (con SHA-256 verificado) para no depender de internet al arrancar
RUN python -m app.core.drivers && chown -R app:app /app

USER app

ENV JAVA_HOME=/usr/lib/jvm/default-java \
    CPDCTL_PATH=/usr/local/bin/cpdctl \
    APP_HOST=0.0.0.0 \
    PORT=8080 \
    PYTHONUNBUFFERED=1
# APP_ACCESS_TOKEN no se define aquí: debe llegar como secreto en tiempo de ejecución.

EXPOSE 8080
CMD ["python", "run.py"]
