# Extraction Platform

A backend-only, multi-tenant document extraction API built with FastAPI. A frontend connects to it over HTTP; this repository holds no UI.

**Status: phases 0 to 4 done.** Foundation (settings, logging, MongoDB, the Redis job queue, object storage, the worker, health), accounts (tenants, users, JWT, API keys, rate limits), invoice intake, the extraction pipeline ported from the base project's `supplier_invoice` bulk flow, templates, field corrections and export. Next on the roadmap: the public API (`/api/public/v1/extractions`), billing and usage in `/api/me`.

## Routes so far

| Route | Auth |
| --- | --- |
| `GET /api/public/health` | none |
| `POST /api/auth/signup` | none; creates a tenant and its owner |
| `POST /api/auth/login`, `/refresh`, `/logout` | none; rate limited per IP |
| `GET /api/me` | user JWT |
| `GET /api/api-keys` | user JWT |
| `POST /api/api-keys`, `DELETE /api/api-keys/{id}` | user JWT, owner or admin |
| `POST /api/invoices/upload` | user JWT; 201, or 200 with `is_duplicate` for the same file |
| `GET /api/invoices` | user JWT; newest first, `?cursor=&limit=&status=&created_from=&created_to=` |
| `GET /api/invoices/{id}`, `DELETE /api/invoices/{id}` | user JWT |
| `POST /api/invoices/{id}/extract` | user JWT; 202, body `{"template_id"?}` |
| `GET /api/invoices/{id}/fields` | user JWT; 409 until extracted |
| `PATCH /api/invoices/{id}/fields` | user JWT; corrections |
| `GET /api/invoices/{id}/export?format=json\|csv\|xlsx` | user JWT |
| `GET /api/templates`, `GET /api/templates/{id}` | user JWT |
| `POST`, `PATCH /api/templates/{id}`, `DELETE /api/templates/{id}` | user JWT, owner or admin |

**Dashboard auth.** Send `Authorization: Bearer <access_token>` (a 15-minute JWT). When it expires, call `/api/auth/refresh` with the refresh token. Refresh tokens rotate on every use, and replaying an old one revokes all of that user's sessions.

**Developer auth.** Send `X-API-Key: ep_...`. Keys are shown once at creation. The server stores only an HMAC with a server-side pepper.

## Extraction

```
upload ──► uploaded ──POST extract──► queued ──worker──► processing ──► extracted ──PATCH fields──► reviewed
                                         ▲                    │
                                         └──── failed ◄───────┘   (re-extract from failed, extracted or reviewed)
```

**Upload** sniffs the type from the bytes (the extension is ignored), counts pages, and dedups per tenant by SHA-256. Limits match the base: 30 MB, PDF and common image types, 100 pages.

**Extract** queues one arq job per attempt (`extract-<doc>-<n>`). Asking again while a job is queued or running returns that job (`already_queued: true`). The worker runs the base pipeline:

1. The engine (below) and the QR scan run in parallel. The QR scan is the base `UltimateQRDecoder`: pyzbar, then OpenCV, over raw, CLAHE, sharpened, binarized and upscaled renders at 300 DPI.
2. The PDF digital-signature check (`/FT /Sig`).
3. A null guard on the invoice block (`ERROR` with `engine_empty_result`). FS mapping and the signature block follow.
4. A signed GST e-invoice QR overrides the model's GSTIN, invoice number, date, buyer GSTIN and total, and adds the IRN. With no QR, the GSTIN check character is repaired (Luhn mod-36).
5. Date normalisation, charges, transport and line items.
6. Status: `SUCCESS`, `PARTIAL_SUCCESS` (items or FS failed, listed in `warnings`) or `ERROR` (the document is `failed` with `error.code`).

**Engines** are tried in `EXTRACTION__ENGINE_ORDER`. The in-house model goes first when `INHOUSE__URL` is set; its contract is in `src/extraction/engines/inhouse.py`. Gemini follows when a Vertex key is set. The next engine is tried on an error, on a timeout, or when the in-house mean confidence is below `INHOUSE__MIN_CONFIDENCE`. Every try is recorded in `engine_attempts`. Gemini makes the base's three parallel calls (invoice, FS, items) with the base prompts, schemas, settings and JSON repair. With no engine configured, extract returns 503.

**Not in extraction, on purpose:** PO lookup, item-to-PO mapping and GSTIN-vs-provided matching. Those are validation, a separate product. The item prompt reads every line as printed.

**Output.** `GET /fields` returns `fields` (flat, `"invoice.invoice_number": {value, confidence, source, original}`), `line_items` (the same per cell), `result` (the same values, nested), `warnings`, `engine`, `model_version`, `revision` and `corrections`. The field names map from the base keys as listed in `src/invoice/extraction/models.py`. Missing text is `null`, not `""`.

**Confidence.** The in-house model reports a confidence per field; Gemini reports none. The rules are in `src/invoice/extraction/confidence.py`:

- QR values score 0.99.
- Values the engine did not score get `EXTRACTION__DEFAULT_CONFIDENCE` (0.85).
- Missing values score 0.
- Local checks lower the score: a GSTIN failing format or checksum 0.40, a repaired GSTIN 0.75, a bad PAN 0.40, a date that did not normalise 0.30.

These scores rank fields for review. They are not calibrated probabilities. `source` is one of `model`, `qr`, `checksum`, `derived` or `user`.

**Templates** (per tenant and document type) hold:

- `excluded_pans`: PANs or GSTINs that must never be read as the supplier, such as the tenant itself or its logistics partner. This replaces the base's hard-coded exclusion.
- `fields` and `line_item_fields`: the export columns and their order.
- `labels`: the export headings.
- `review_threshold`: the confidence below which a field is flagged.

One template can be the default. Extract applies the template named in the body, or else the default, and stores a snapshot on the run.

**Corrections.** `PATCH /fields` takes `{"fields": {path: value}, "line_items": [{"index", "values"} | {"index", "remove": true} | {"values"}], "revision"}`. Values are re-validated against the result model (422 on a wrong type). The engine's value is kept in `original`, the source becomes `user` with confidence 1.0, an audit entry is appended, and the document moves to `reviewed`. A stale `revision` gets 409.

**Export** follows the template:

- JSON: values, confidence, line items and `needs_review`.
- CSV: one row per line item with the header fields repeated.
- XLSX: a `Fields` sheet and a `Line items` sheet, with low-confidence cells highlighted.

Values a spreadsheet would run as formulas are escaped.

**Usage.** Each run that reached an engine writes a `usage_events` row (pages, engine, tokens, cost, `billable`). Deleting a document removes its file and its extraction records but keeps usage.

## Run it

```bash
docker compose up --build
curl localhost:8000/api/public/health
```

The stack has six services:

- `api` serves FastAPI on :8000.
- `worker` is the arq worker that consumes the job queue.
- `mongo` and `redis` back the data and the queue.
- `s3` is local S3-compatible storage on :8333.
- `s3-init` creates the bucket and exits.

API docs are at `/docs` (turned off in production).

Without Docker:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # STORAGE__BACKEND=local needs no S3
uvicorn src.main:app --reload
arq src.workers.worker.WorkerSettings
```

## Tests and lint

```bash
docker compose up -d mongo redis   # integration tests use real MongoDB and Redis
pytest                             # unit tests always; integration tests skip if those are down
ruff check . && ruff format --check .
```

Integration tests create a throwaway database per test and use Redis DB 15. They include the cross-tenant isolation checks.

## Layout

```
src/
  main.py              create_app(): middleware, error handlers, routers, lifespan
  logging_config.py    ported from the base project; adds tenant= to req= / fn=
  common/
    config/            typed settings (env vars, nested with __, e.g. MONGO__URI)
    context/           RequestContext: request_id, tenant_id, function_type
    middleware/        pure ASGI middleware that opens the context, sets X-Request-ID
    errors/            AppError types and one JSON error envelope
    db/                MongoDB (PyMongo async client)
    queue/             arq job queue (API enqueues, worker consumes)
    storage/           StorageBackend: local or S3, tenant-scoped keys
    health/            concurrent, time-bounded dependency checks
    auth/              password hashing (Argon2id), JWT, API key format, Principal
    db/repository.py   TenantScopedRepository: every query carries tenant_id
    ratelimit.py       per-tenant and per-IP fixed-window limits on Redis
    resources.py       owns every connection; shared by the API and the worker
  account/             tenants, users, auth, API keys (same module shape as the base)
    api/routes.py
    dependencies.py    CurrentUser, CurrentApiKey, require_roles: used by every module
    models/            request and response models
    repositories/      tenant-scoped Mongo repositories + indexes
    services/          auth, account, API key services
    llm/               Gemini client (base GeminiService), JSON cleaner + repair, cost calculator
    errors/classify.py base error catalogue: exception -> (message, error_code, detail)
  documents/           intake shared by every document type: upload, list, detail, delete,
                       status machine, dedup, delete hooks (router_factory.build_document_router)
  extraction/          extraction shared by every document type
    engines/           ExtractionEngine contract, in-house HTTP engine, fallback router
    registry.py        document type -> extractor and result schema
    services/          extraction lifecycle (queue, run, fields), corrections, export
    api/routes.py      extract, fields (GET/PATCH), export, added to each type's router
  invoice/             everything invoice-specific
    extraction/        prompts, Gemini schemas, Gemini engine, pipeline, output models, confidence
    qr/                QR decoder and per-page scan (base core/decoder.py, file_processor.py)
    utils/             GSTIN checksum, date normalisation, signature checks
    api/routes.py      /api/invoices = intake + extraction routes
  templates/           per-tenant templates: CRUD and resolution
  document_types.py    the document types the API and worker load
  public_api/api/      GET /api/public/health
  workers/worker.py    arq WorkerSettings: extract_document, ping; each job has its own RequestContext
tests/unit/, tests/integration/
```

## Conventions

- **The API never does heavy work.** It stores the file, enqueues a job and returns. OCR and model calls run in the worker.
- **Every log line carries `req=`, `tenant=` and `fn=`**, in HTTP requests and worker jobs alike: `grep 'tenant=t_42'`. The variables match the base project (`LOG_LEVEL`, `LOG_FORMAT=json`, `LOG_DEBUG_MODULES`, ...).
- **Context is mutated, never rebound**, as in the base `RequestContext`, so values set inside a route are visible to middleware and logging.
- **Every error response uses one envelope:** `{"error": {"code", "message", "request_id"}}`. Extraction results keep the base semantics (HTTP 200 with `SUCCESS` / `PARTIAL_SUCCESS` / `ERROR`).
- **Storage keys are tenant-scoped** (`tenants/<tenant_id>/...`) and validated, so one tenant's id can never address another tenant's objects.
- **Tenant isolation lives in the repository layer.** Every query goes through `TenantScopedRepository._scope()`. The only unscoped lookups are the ones that establish the tenant: login by email, API key by prefix, and refresh token by hash. Another tenant's resource returns 404, never 403.
- **Staging and production refuse to start with development secrets** (`AUTH__JWT_SECRET`, `AUTH__API_KEY_PEPPER`).
- **`/health` never returns error details.** Failures are logged; the response shows only `ok` or `down` with latency.
- **Extraction error details stay internal.** An API response carries the base `error_code` and its readable message; the raw exception text is stored on the extraction record for debugging only.
- **A new document type** is a module with its own prompts, engine and pipeline, registered in `document_types.py` and given a router with `build_document_router(...)` and `add_extraction_routes(...)`.

## Changes from the base extraction code

The port keeps the stage order, prompts, call settings and status semantics. These are the deliberate differences:

- **Removed as validation:** the PO lookup and item mapping, and the `provided_gstin` match.
- **Made a tenant setting:** the hard-coded logistics-company GSTIN exclusion is now the template's `excluded_pans`.
- **Item prompt:** it keeps the base's Step 1, Step 1B and column rules, without the DB matching. It adds `serial_no`, `amount` and `item_code` (the printed MSN or item ID).
- **Fixed in the base `json_cleaner`:** truncation recovery closed an item list with `}]` and left the root object open. It now closes every open bracket in order.
- **Fixed in the base `fix_gstin_checksum`:** a fix of position 14 alone was reported as no change, so it was thrown away. It is now kept.
- **QR handling:** a decoded GST QR now sets `is_e_invoice`. The QR buyer GSTIN is applied to `buyer.gstin`; the base wrote it to a key that never reached the response.
- **FS failures:** a failed FS call now also gives `PARTIAL_SUCCESS`, not only a failed items call.
#   i n v o i c e - s a a s  
 