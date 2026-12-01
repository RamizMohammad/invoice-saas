# Bear Docs

Document extraction for CAs, startups and small finance teams that don't run much infrastructure. Upload an invoice from the **web panel**, or send it from your own software with an **API key**, and get back structured fields with a confidence score for each. The whole stack idles under 1 GB of RAM (see [Memory](#memory)).

A worker does the extraction: our model (served by `services/lightocr`) gets each prompt and the file and answers with the fields, and Gemini takes over when the model is down (see [Extraction](#extraction)). The API stores the file, queues the job and serves the result.

The extraction service is the same for every caller: there are no users, accounts or tenants in it. People live in a separate **accounts app** (`src/accounts/`, its own process and database) that handles signup, login and roles, and will later own documents, customer API keys, usage limits and billing by calling the extraction service over HTTP (see [Accounts app](#accounts-app)). The earlier multi-tenant version is kept on the `saas-full` branch.

## API

| Route | What it does |
| --- | --- |
| `POST /v1/extractions` | upload a file (`file`, `doc_type`, optional `dedupe`, optional `Idempotency-Key` header) and start extracting it; 202, or 200 for a file already uploaded |
| `GET /v1/extractions` | newest first, `?doc_type=&status=&limit=&cursor=`, or `?ids=a,b,c` (up to 100) for a batch |
| `GET /v1/extractions/{id}` | status, then the result |
| `PATCH /v1/extractions/{id}/fields` | correct fields |
| `GET /v1/extractions/{id}/export?format=json\|csv\|xlsx` | download the result |
| `DELETE /v1/extractions/{id}` | delete the document, its file and its results |
| `GET /v1/doc-types` | supported types, their formats and fields |
| `GET /health` | dependency health, no key needed |
| `GET /docs`, `GET /openapi.json` | interactive docs and the OpenAPI document |

```bash
curl -H "X-API-Key: $API_KEY" -F file=@bill.pdf -F doc_type=invoice \
     -H "Idempotency-Key: order-1042" http://localhost:8000/v1/extractions      # 202 {"id": "doc_...", "status": "queued"}
curl -H "X-API-Key: $API_KEY" http://localhost:8000/v1/extractions/doc_...     # poll until completed or failed
```

- **One resource per document.** `status` is `pending`, `queued`, `processing`, `completed` or `failed`. `result` holds the latest successful extraction and `error` the reason for a failure. The model is `src/extraction/models/public.py`.
- **No double work.** The same file again returns the existing extraction (200) without extracting it again; a failed one is re-queued. `dedupe=false` opts out: the upload is always a new extraction and is never matched later (the accounts app uses this so two accounts never share one). An `Idempotency-Key` replays the first response for 24 hours (`Idempotent-Replayed: true`). The same key with a different file gets 422, and a key whose first request is still running gets 409.
- **Results are polled.** Clients call `GET /v1/extractions/{id}` until `status` is `completed` or `failed`.
- **API key.** One static key in `API__KEY`, sent as `X-API-Key`. See [Security and operations](#security-and-operations).

## Extraction

```
POST /v1/extractions ──► queued ──worker──► processing ──► completed ──PATCH fields──► completed (reviewed)
                           ▲                     │
                           └────── failed ◄──────┘   (uploading the same file again re-queues a failed one)
```

**Upload** sniffs the type from the bytes (the extension is ignored), counts pages, and dedups by SHA-256 per document type. Limits match the base: 30 MB, PDF and common image types, 100 pages. The file is stored at `documents/<id>/original.<ext>`.

**Extract** starts right after upload: one arq job per attempt (`extract-<doc>-<n>`). The worker runs the base pipeline:

1. The engine (below) and the QR scan run in parallel. The QR scan is the base `UltimateQRDecoder`: pyzbar, then OpenCV, over raw, CLAHE, sharpened, binarized and upscaled renders at 300 DPI.
2. The PDF digital-signature check (`/FT /Sig`).
3. A null guard on the invoice block (`ERROR` with `engine_empty_result`). FS mapping and the signature block follow.
4. A signed GST e-invoice QR overrides the model's GSTIN, invoice number, date, buyer GSTIN and total, and adds the IRN. With no QR, the GSTIN check character is repaired (Luhn mod-36).
5. Date normalisation, charges, transport and line items.
6. Status: `SUCCESS`, `PARTIAL_SUCCESS` (items or FS failed, listed in `warnings`) or `ERROR` (the document is `failed` with `error.code`).

**Engines.** Our model goes first when `LIGHTOCR__URL` is set; Gemini follows only when the model fails (down, timeout, an error status or a body that isn't JSON) and a Vertex key is set. Both get the same three prompts (invoice, FS, items) from `src/extraction/prompts/invoice.py` with the schemas in `src/extraction/schemas/invoice.py`, run in parallel. The model's HTTP contract is in `src/extraction/model_client.py`: `POST {LIGHTOCR__URL}/api/v1/extract` with `file`, `prompt` and `schema`, answered with the JSON. Every try is recorded in `engine_attempts`. With no engine configured, `POST /v1/extractions` returns 503 and the document stays `pending`.

**Not in extraction, on purpose:** PO lookup, item-to-PO mapping and GSTIN-vs-provided matching. Those are validation, a separate product. The item prompt reads every line as printed.

**Output.** `GET /v1/extractions/{id}` returns the resource below; its `result` has `fields` (flat, `"invoice.invoice_number": {value, confidence, source, original}`), `line_items` (the same per cell), `warnings`, `engine`, `model_version`, `revision` and `reviewed`. The nested result, engine attempts and corrections audit trail are kept on the extraction record in Postgres. The field names map from the base keys as listed in `src/extraction/models/invoice.py`. Missing text is `null`, not `""`.

**Confidence.** The rules are in `src/extraction/postprocess/confidence.py`:

- QR values score 0.99.
- Values the engine did not score get `EXTRACTION__DEFAULT_CONFIDENCE` (0.85).
- Missing values score 0.
- Local checks lower the score: a GSTIN failing format or checksum 0.40, a repaired GSTIN 0.75, a bad PAN 0.40, a date that did not normalise 0.30.

These scores rank fields for review. They are not calibrated probabilities. `source` is one of `model`, `qr`, `checksum`, `derived` or `user`.

**Corrections.** `PATCH /v1/extractions/{id}/fields` takes `{"fields": {path: value}, "line_items": [{"index", "values"} | {"index", "remove": true} | {"values"}], "revision"}`. Values are re-validated against the result model (422 on a wrong type). The engine's value is kept in `original`, the source becomes `user` with confidence 1.0, an audit entry is appended, and `reviewed` becomes true. A stale `revision` gets 409.

**Export** has every field of the type in schema order, headed by its field path. Fields below 0.8 confidence are flagged:

- JSON: values, confidence, line items and `needs_review`.
- CSV: one row per line item with the header fields repeated.
- XLSX: a `Fields` sheet and a `Line items` sheet, with low-confidence cells highlighted.

Values a spreadsheet would run as formulas are escaped.

**Cost.** Each extraction record carries its `usage`: pages, engine calls, tokens and cost in USD. Deleting a document removes its file and its extraction records.

## Document types

Only invoices for now (`doc_type=invoice`, PDF and images). The doc type only picks the prompt, schema and result model; the model itself never sees it. The list lives in `src/extraction/doc_types.py`, which `GET /v1/doc-types` reads.

## Security and operations

- **API key.** Set `API__KEY` and every `/v1` call needs `X-API-Key` with that value (compared in constant time). Unset, no key is checked, which is for local development only: staging and production refuse to start without a key of at least 32 characters. `/health` and `/docs` stay open.
- **PII redaction in logs** (`LOG_REDACT_PII=1`, the default). GSTIN, PAN, Aadhaar, e-mail, phone and long account numbers are masked in every message and traceback before it is written. Platform ids and amounts are left alone.
- **Encryption at rest** (AES-256-GCM, `src/common/security/crypto.py`).
  - **What is covered.** With `SECURITY__ENCRYPTION_KEYS` and `SECURITY__ACTIVE_KEY_ID` set, every stored file is encrypted.
  - **Key binding.** The storage key is the associated data, so an object copied under another key fails to decrypt.
  - **Rotation.** Keys rotate by adding a key and moving the active id; old objects still decrypt.
  - **Older data.** Files stored before encryption was turned on still read.
  - **What it does not cover.** Postgres data relies on the database's own encryption at rest (on by default in RDS, Cloud SQL and most managed Postgres), set in the deployment.
- **Trace ids.** Each worker job carries the id of the API request that queued it (`trace=` in its log lines, `trace_id` in JSON logs and on the extraction record). Grepping one request id shows both the request and the job.
- **Retention.** `RETENTION__DELETE_SOURCE_AFTER_DAYS` removes stored originals older than N days in a daily worker cron (02:30 UTC). Results stay, and a re-extract answers `source_missing`. Expired Idempotency-Key records are purged by another daily cron (03:00 UTC).
- **Load test.** `scripts/loadtest.py` drives a running stack through `/v1/extractions`: concurrent uploads, polling and latency percentiles.
  - **Measured here.** One worker (10 concurrent jobs) with encryption on did 32 extractions in 19.6 s. Create took 188 ms at p50 and 230 ms at p95.
  - **Bottleneck.** The 300 DPI QR scan, not the API, so scale workers on CPU.
- **CI and deploy.**
  - **CI.** `.github/workflows/ci.yml` runs ruff, the tests against Postgres and Redis services, and an image build.
  - **Container.** The image has a health check; in Docker Compose the worker is checked with `arq --check`.

## Configuration

Everything is read from environment variables (or `.env`; copy `.env.example`). Every credential has its own variable, and nothing secret has a default outside development:

| What | Extraction service | Accounts app |
| --- | --- | --- |
| Postgres | `DATABASE__HOST`, `__PORT`, `__USER`, `__PASSWORD`, `__NAME`, `__SSL_MODE` | `ACCOUNTS_DATABASE__HOST`, `__PORT`, `__USER`, `__PASSWORD`, `__NAME`, `__SSL_MODE` |
| Redis | `REDIS__HOST`, `__PORT`, `__USERNAME`, `__PASSWORD`, `__DB`, `__SSL` | `ACCOUNTS_REDIS__HOST`, `__PORT`, `__USERNAME`, `__PASSWORD`, `__DB`, `__SSL` |
| File storage (PixelVault) | `STORAGE__PIXELVAULT_URL` | Needs `SECURITY__ENCRYPTION_KEYS` outside development; see [Storage](#storage) |
| API access | `API__KEY` | `ACCOUNTS_AUTH__JWT_SECRET` |
| Engines | `LIGHTOCR__URL`, `GEMINI__CREDENTIALS_FILE` or `GEMINI__CREDENTIALS_JSON` | |
| Encryption at rest | `SECURITY__ENCRYPTION_KEYS`, `SECURITY__ACTIVE_KEY_ID` | |

The two apps use separate variables even when they share a server, so each can get its own database user. Staging and production refuse to start without `API__KEY` and `ACCOUNTS_AUTH__JWT_SECRET`.

## Database

Both apps use PostgreSQL through SQLAlchemy's async engine on asyncpg. Each has its own database and its own Alembic history:

```bash
alembic -n extraction upgrade head     # documents, extractions, idempotency_keys
alembic -n accounts upgrade head       # accounts, users, refresh_tokens
```

The apps never create tables on startup; run the migrations first (Compose does it in its `migrate` service). Tables are declared next to their repository (for example `src/documents/repositories/document_repository.py`). After changing one, generate a migration with `alembic -n extraction revision --autogenerate -m "..."`, review it, and commit it. A test fails if the tables in code and the migrations drift apart.

Repositories return plain dicts, so services never see SQL. Ids are prefixed and time-ordered (`doc_019ac…`), and list endpoints page by id. Results, fields and corrections are `JSONB` columns.

## Run it

```bash
cp .env.example .env
docker compose up --build
curl localhost:8000/health
curl localhost:8001/health
```

The stack has these services:

- `api` serves the extraction service on :8000.
- `accounts` serves the accounts app on :8001.
- `worker` is the arq worker that consumes the job queue.
- `lightocr` serves our extraction model (`services/lightocr`), reached only by the worker.
- `frontend` is the Bear Docs web panel on :8080 (`frontend/`).
- `postgres` holds both databases (`extraction` and `accounts`), and `redis` backs the queue.
- `migrate` applies both apps' migrations and exits.
- `pixelvault` is the file store on :8006 ([PixelVault](https://github.com/RamizMohammad/PixelVault), built from a pinned commit).

Without Docker:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # STORAGE__BACKEND=local needs no PixelVault; point DATABASE__* at a Postgres
createdb extraction && createdb accounts
alembic -n extraction upgrade head && alembic -n accounts upgrade head
uvicorn src.main:app --reload
uvicorn src.accounts.main:app --reload --port 8001
arq src.worker.WorkerSettings
```

## Our model (services/lightocr)

`services/lightocr` is where our extraction model runs. Today that folder still holds the vendored [light-ocr](https://github.com/arcships/light-ocr) server, which only has `POST /api/v1/ocr` (text lines, no fields), so until the model is in place every call answers 404 and Gemini does the extraction. Once the model serves `POST /api/v1/extract` as described in `src/extraction/model_client.py`, it is used first with no code change.

## Storage

Files are stored through `StorageBackend` (`src/common/storage/`) under keys like `documents/<id>/original.pdf`. Pick the backend with `STORAGE__BACKEND`:

- **`pixelvault`** (docker compose default): [PixelVault](https://github.com/RamizMohammad/PixelVault)'s `/files` API. PixelVault names files itself, so the key → `file_id` map lives in the `storage_objects` table of the extraction database. Every file is uploaded under one PixelVault user, `STORAGE__PIXELVAULT_USER_ID` (default `bear-docs`). Deleting a document deletes its PixelVault file; a file already gone from PixelVault counts as deleted.
- **`local`**: a directory, for development and single-server setups.

**PixelVault does not authenticate file downloads.** Anyone who can reach it and knows a `file_id` can read or delete that file. So:

- keep it on a private network (a Docker network, or behind nginx with no public `/files` route);
- set `SECURITY__ENCRYPTION_KEYS` and `SECURITY__ACTIVE_KEY_ID`. Files are then encrypted with AES-256-GCM before they leave the app, and PixelVault only holds ciphertext.

Staging and production refuse to start with `pixelvault` and no encryption key.

## Web panel

`frontend/` is the Bear Docs web panel (TanStack Start, React, Tailwind): landing page, signup and login, overview, uploads, document review and corrections, exports, a developer guide with copy-paste examples, API keys and team members. It talks to the accounts app only (`VITE_API_URL`, default `http://localhost:8001`). The bear mascot and his moments live in `frontend/src/components/bear/`. See `frontend/README.md`.

## Memory

Measured on the full stack running natively (PSS per service, so shared pages are counted once), with the compose settings: Postgres `shared_buffers=64MB`, Redis `maxmemory 64mb`, `WORKER__MAX_JOBS=2`, `MALLOC_ARENA_MAX=2`, and the production frontend server.

| State | extraction API | worker | accounts | light-ocr | frontend | Postgres | Redis | **Total** |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Cold idle | 99 | 91 | 79 | 30 | 59 | 50 | 5 | **413 MB** |
| Idle, 2 min after work (model unloaded) | 107 | 172 | 84 | 43 | 58 | 66 | 5 | **535 MB** |
| Right after work (model still loaded) | 115 | 190 | 81 | 416 | 52 | 61 | 5 | **~920 MB** |
| Peak: 12 three-page PDFs at once | 102 | 488 | 82 | 418 | 52 | 64 | 5 | **1.21 GB** |

What keeps it there:

- **light-ocr unloads.** The model is unloaded after `IDLE_UNLOAD_SECONDS`; raise that for faster first pages, lower it for a smaller footprint.
- **The API never extracts.** It checks for a configured engine from settings (`configured_engine_names`) and imports the invoice pipeline lazily, so OpenCV and the Gemini SDK stay out of it (about 45 MB saved).
- **The worker trims.** After each job it returns freed memory to the OS (`src/common/memory.py`); 300 DPI QR scans otherwise leave it at 300 MB or more.
- **Peak follows concurrency.** It is set mostly by `WORKER__MAX_JOBS`, since each job's QR scan holds large page images. Scale with more workers on bigger machines.

With PixelVault as the file store the stack idles at **579 MB** two minutes after work (PixelVault itself: 70 MB), measured on 2026-12-01.

## Tests and lint

```bash
docker compose up -d postgres redis   # integration tests use real Postgres and Redis
pytest                             # unit tests always; integration tests skip if those are down
ruff check . && ruff format --check .
(cd services/lightocr && npm install && npm test)   # real model: lazy load, OCR, idle unload, errors
(cd frontend && npm install && npm test && npx tsc --noEmit)
```

Integration tests run each app's migrations once into a template database, copy it for every test, and use Redis DB 15. Point them at another server with `TEST_POSTGRES_HOST`, `TEST_POSTGRES_PORT`, `TEST_POSTGRES_USER`, `TEST_POSTGRES_PASSWORD` and `TEST_REDIS_HOST`.

Load test against a running stack:

```bash
python scripts/loadtest.py --base-url http://localhost:8000 --docs 200 --concurrency 50
```

## Layout

```
src/
  main.py              API entry point: middleware, error handlers, routers, lifespan
  worker.py            worker entry point (arq): extract_document, retention cron, ping
  db_tables.py         every table of the extraction service, for migrations
  api/                 the /v1 routes, the API key check, idempotency, /health
  accounts/            the accounts app, run on its own (main.py): login, members and roles, account-scoped extractions
  documents/           intake: upload, list, read, delete, status machine, dedup, retention
  extraction/
    extraction.py      our model first, Gemini when it is down; QR scan; then postprocess
    model_client.py    HTTP client and contract for our model (services/lightocr)
    doc_types.py       the supported types (invoice), their result schema and formats
    prompts/           invoice.py: the three invoice prompts, ported from the base project
    schemas/           invoice.py: the JSON schema each prompt answers with
    models/            invoice.py (result fields), outcome.py (engine and outcome types)
    postprocess/       invoice.py (QR corrections, GSTIN repair, dates), qr.py, signature.py, confidence.py
    models/public.py   the extraction resource the API returns
    services/          extraction lifecycle (queue, run), corrections, export, service factory
  common/
    config/            typed settings (env vars, nested with __, e.g. DATABASE__HOST)
    context/           RequestContext: request_id, trace_id, function_type
    middleware/        pure ASGI middleware that opens the context, sets X-Request-ID
    errors/            AppError types, one JSON error envelope, base error catalogue
    db/                Postgres engine (SQLAlchemy async, asyncpg), repository base, Alembic runner
    queue/             arq job queue (API enqueues, worker consumes)
    storage/           StorageBackend: PixelVault or local, validated keys
    health/            concurrent, time-bounded dependency checks
    llm/               Gemini client, JSON cleaner and repair, cost calculator
    india/             GSTIN checksum and date normalisation
    security/          PII redaction for logs, AES-GCM encryption at rest
    logging_config.py  ported from the base project
    memory.py          gives freed memory back to the OS after each worker job
    resources.py       owns every connection (and the cipher)
migrations/extraction/  Alembic history of the extraction database
migrations/accounts/    Alembic history of the accounts database (alembic.ini has both)
services/lightocr/     where our extraction model runs (today: the vendored light-ocr server)
frontend/              Bear Docs web panel (TanStack Start, React, Tailwind)
scripts/loadtest.py    load test through the /v1 API
.github/workflows/     CI
tests/unit/, tests/integration/
```

## Conventions

- **The API never does heavy work.** It stores the file, enqueues a job and returns. OCR and model calls run in the worker.
- **Every log line carries `req=` and `fn=`**, in HTTP requests and worker jobs alike, and worker jobs add `trace=` with the request that queued them. The variables match the base project (`LOG_LEVEL`, `LOG_FORMAT=json`, `LOG_DEBUG_MODULES`, ...).
- **Context is mutated, never rebound**, as in the base `RequestContext`, so values set inside a route are visible to middleware and logging.
- **Every error response uses one envelope:** `{"error": {"code", "message", "request_id"}}`. Extraction results keep the base semantics (`SUCCESS` / `PARTIAL_SUCCESS` / `ERROR`).
- **Storage keys are validated** segment by segment (`documents/<id>/original.pdf`), so a crafted id cannot point outside its own folder.
- **`/health` never returns error details.** Failures are logged; the response shows only `ok` or `down` with latency.
- **Extraction error details stay internal.** An API response carries the base `error_code` and its readable message; the raw exception text is stored on the extraction record for debugging only.
- **A new document type** is a prompt file, a schema file, a result model and an entry in `src/extraction/doc_types.py`.

## Accounts app

`src/accounts/` is a separate FastAPI app for people: `uvicorn src.accounts.main:app --port 8001`. It has its own settings (prefixed `ACCOUNTS_`, e.g. `ACCOUNTS_DATABASE__HOST`), its own database (`accounts` by default) and never imports the extraction code. It reaches the extraction service only over HTTP, at `ACCOUNTS_EXTRACTION__URL` with `ACCOUNTS_EXTRACTION__API_KEY` (the service's `API__KEY`). Docs are at `/docs`.

| Method | Path | Who |
| --- | --- | --- |
| POST | `/api/auth/signup` | anyone: creates an account and its owner |
| POST | `/api/auth/login`, `/api/auth/refresh`, `/api/auth/logout` | anyone |
| GET | `/api/me` | signed in |
| GET | `/api/members` | signed in |
| POST | `/api/members` | owner, admin (only the owner adds admins) |
| PATCH | `/api/members/{user_id}` | owner: change a role |
| DELETE | `/api/members/{user_id}` | owner; admins remove members only |
| POST | `/api/extractions` | signed in: upload a file (`file`, `doc_type`) |
| GET | `/api/extractions`, `/api/extractions/{id}` | signed in: this account's extractions |
| PATCH | `/api/extractions/{id}/fields` | signed in: correct fields |
| GET | `/api/extractions/{id}/export?format=` | signed in |
| DELETE | `/api/extractions/{id}` | owner, admin |
| GET | `/api/doc-types` | signed in |
| GET | `/api/usage` | signed in: this month's documents against the plan |
| GET, POST | `/api/api-keys` | owner, admin: list keys, create one (shown once) |
| DELETE | `/api/api-keys/{key_id}` | owner, admin: revoke |
| any | `/v1/extractions...`, `/v1/doc-types`, `/v1/usage` | the customer API: same routes, with `X-API-Key` |

- **Tokens.** The access token is a 15-minute JWT that names the user. The user, role and account are read from the database on every request, so a role change or removal applies at once. Refresh tokens are random, stored hashed, rotate on every use, and a reused one revokes all of that user's sessions.
- **Passwords** are Argon2id. Unknown emails take as long as wrong passwords, and both get the same message.
- **Signup, login and refresh** are limited per IP (`ACCOUNTS_RATE_LIMIT__AUTH_REQUESTS_PER_MINUTE`, default 20).
- **Outside development** it refuses to start without `ACCOUNTS_AUTH__JWT_SECRET`, `ACCOUNTS_AUTH__API_KEY_PEPPER` (both 32+ random characters) and `ACCOUNTS_EXTRACTION__API_KEY`.

**Who owns which extraction.** The accounts database has an `extractions` table with one row per upload: the extraction id, the account, who uploaded it, the doc type, the filename and the file's hash. Every `/api/extractions` call checks that row first, and only then forwards to the extraction service. Responses are the extraction service's, plus `uploaded_by`.

- **Another account's extraction answers 404**, exactly like an id that does not exist, so ids cannot be probed.
- **Duplicates are per account.** The same file twice in one account returns the existing extraction (200); if that one failed, it is replaced by a fresh one. Two accounts uploading the same file each get their own, because the accounts app uploads with `dedupe=false`, so one account's corrections or delete never reach another's.
- **Errors pass through.** A 4xx from the extraction service keeps its status and message. A 5xx, a timeout or a rejected key becomes 503, and `/health` shows the extraction service as a dependency.

**Customer API.** A customer's own software calls the accounts app at `/v1/...` with `X-API-Key: ep_<prefix>_<secret>`. Owners and admins create keys on the dashboard; the full key is shown once.

- **Keys** are stored as HMAC-SHA256 with `ACCOUNTS_AUTH__API_KEY_PEPPER`, found by their prefix, and can be revoked. Each key is rate-limited per minute (`ACCOUNTS_RATE_LIMIT__API_REQUESTS_PER_MINUTE`, default 120). A key acts for its account and can do everything with its extractions, but cannot manage members or keys.
- **Same rules as the dashboard.** The routes, ownership checks and per-account duplicates are the same code. Responses carry `api_key_id` for uploads made with a key.

**Usage limits.** Each account has a plan, and each plan a monthly document limit (`ACCOUNTS_PLANS__MONTHLY_DOCUMENTS`, default free 50, starter 1000, pro 10000; null means no limit). Months are calendar months in UTC.

- **What counts.** Every new extraction counts as one document, whatever its length; pages are recorded too. A duplicate of a file the account already has does not count, a failed extraction that is replaced is refunded, and an upload the extraction service refuses does not count.
- **At the limit** an upload answers 402 `usage_limit_reached`, with the limit and when it resets. The check and the count happen under a per-account lock, so concurrent uploads cannot go past it.
- **`GET /api/usage`** (and `/v1/usage`) shows the plan, documents used, the limit, what is left and pages used.
- **Razorpay** will change an account's plan (`AccountRepository.set_plan`) once payment works.

Still to come, in order: moving the frontend over, then Razorpay.

## Changes from the base extraction code

The port keeps the stage order, prompts, call settings and status semantics. These are the deliberate differences:

- **Removed as validation:** the PO lookup and item mapping, and the `provided_gstin` match.
- **Removed:** the hard-coded logistics-company GSTIN exclusion. No party is excluded when picking the supplier GSTIN.
- **Item prompt:** it keeps the base's Step 1, Step 1B and column rules, without the DB matching. It adds `serial_no`, `amount` and `item_code` (the printed MSN or item ID).
- **Fixed in the base `json_cleaner`:** truncation recovery closed an item list with `}]` and left the root object open. It now closes every open bracket in order.
- **Fixed in the base `fix_gstin_checksum`:** a fix of position 14 alone was reported as no change, so it was thrown away. It is now kept.
- **QR handling:** a decoded GST QR now sets `is_e_invoice`. The QR buyer GSTIN is applied to `buyer.gstin`; the base wrote it to a key that never reached the response.
- **FS failures:** a failed FS call now also gives `PARTIAL_SUCCESS`, not only a failed items call.
