# Backend image: one image for the extraction API, the accounts app, the worker and migrations.
# Each compose service picks its command; health checks are set per service in docker-compose.yml.

# --- build: install dependencies into a virtualenv -------------------------------------------
FROM python:3.13-slim AS build

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH

COPY requirements.txt .
# pip itself is only needed here, not in the image that runs.
RUN pip install -r requirements.txt && pip uninstall -y -q pip

# --- runtime ---------------------------------------------------------------------------------
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH

# libzbar0: QR decoding (pyzbar). PDF rendering is PyMuPDF's own, and the
# headless OpenCV wheel needs no GUI libraries, so nothing else is required.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libzbar0 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 app

WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY --chown=app alembic.ini ./
COPY --chown=app migrations ./migrations
COPY --chown=app src ./src
# Compile once at build time, so every container starts without compiling src/.
RUN python -m compileall -q src migrations && mkdir -p /app/var && chown app /app/var

USER app

EXPOSE 8000
CMD ["uvicorn", "src.app.documents.api:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-server-header"]
