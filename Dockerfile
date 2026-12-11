# syntax=docker/dockerfile:1
# Backend image: one image for the extraction API, the accounts app, the worker. The default command runs migrations, then the API.
# Each compose service picks its command; health checks are set per service in docker-compose.yml.

# --- build: install dependencies into a virtualenv -------------------------------------------
FROM python:3.13-slim AS build

RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH

COPY requirements.txt .
# Downloaded wheels stay in a BuildKit cache between builds (never in the image), so even a
# full rebuild doesn't download every package again. pip itself isn't needed at runtime.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --disable-pip-version-check -r requirements.txt && pip uninstall -y -q pip

# --- runtime ---------------------------------------------------------------------------------
FROM python:3.13-slim

# Not a setting: lets python, uvicorn and alembic be found in the virtualenv.
ENV PATH=/opt/venv/bin:$PATH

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

EXPOSE 8001
# Run migrations first, then start the API. `exec` lets uvicorn receive stop signals.
CMD ["sh", "-c", "python -m src.app.core.ensure_databases && alembic -n extraction upgrade head && alembic -n accounts upgrade head && exec uvicorn src.app.main:app --host 0.0.0.0 --port 8001 --proxy-headers --no-server-header"]
