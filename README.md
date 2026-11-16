# Extraction Platform

A multi-tenant document extraction API built with FastAPI, plus its web frontend in `frontend/` (TanStack Start, React, Vite). The frontend talks to the API over HTTP only; see [Frontend](#frontend).

**Status: all roadmap phases (0 to 8) are built.** Foundation, accounts and API keys, document intake, the extraction pipeline ported from the base project's `supplier_invoice` bulk flow, templates, corrections and export (phases 0 to 4); the public developer API with signed webhooks (5); Stripe billing, usage and quotas (6); more document types, discovered from their packages, with bank statements and payment advice (7); and hardening: PII redaction, encryption at rest, metrics, trace ids, admin routes, retention, load tests, CI and Kubernetes files (8). Validation is the next product and plugs into the document-type registry.

## Routes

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
| `GET /api/doc-types` | user JWT; types, their paths, formats and fields |
| `/api/bankdoc/...`, `/api/payment-advices/...` | user JWT; the same upload, list, detail, delete, extract, fields and export routes as invoices |
| `POST /api/public/v1/extractions` | API key; upload and extract in one call, `Idempotency-Key` |
| `GET /api/public/v1/extractions`, `GET /api/public/v1/extractions/{id}`, `GET .../{id}/export` | API key |
| `GET /api/public/v1/docs`, `/api/public/v1/openapi.json` | none; versioned developer docs, also in production |
| `GET`, `POST /api/webhooks`, `GET /api/webhooks/events` | user JWT; changes need owner or admin |
| `GET`, `PATCH`, `DELETE /api/webhooks/{id}`, `POST .../rotate-secret`, `POST .../test`, `GET .../deliveries` | user JWT; changes need owner or admin |
| `GET /api/billing/plans` | user JWT |
| `POST /api/billing/checkout`, `POST /api/billing/portal` | user JWT, owner or admin |
| `GET /api/usage?start=&end=` | user JWT; current period and a per day, engine and type breakdown |
| `POST /api/public/webhooks/stripe` | Stripe signature |
| `GET /metrics` | `METRICS__TOKEN` when set; keep it off the public ingress |
| `/api/admin/tenants`, `/api/admin/tenants/{id}` (GET, PATCH), `/api/admin/engine-stats` | `ADMIN__TOKEN`; 404 when unset |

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

## Public developer API (phase 5)

```bash
curl -H "X-API-Key: ep_..." -F file=@bill.pdf -F doc_type=invoice \
     -H "Idempotency-Key: order-1042" https://host/api/public/v1/extractions        # 202 {"id": "doc_...", "status": "queued"}
curl -H "X-API-Key: ep_..." https://host/api/public/v1/extractions/doc_...         # poll until completed or failed
```

- **One resource per document.** `status` is `pending`, `queued`, `processing`, `completed` or `failed`. `result` holds the latest successful extraction (fields with confidence, line items, warnings, engine) and `error` the reason for a failure. The model is `src/extraction/models/public.py`.
- **No double work.** The same file again returns the existing extraction (200) without re-extracting or billing. An `Idempotency-Key` replays the first response for 24 hours (`Idempotent-Replayed: true`). The same key with a different file gets 422, and a key whose first request is still running gets 409.
- **Webhooks.** Endpoints are registered at `/api/webhooks` and subscribe to `extraction.completed` and/or `extraction.failed`. Each event is a POST with the same `PublicExtraction` under `data.extraction`.
  - **Signature.** Each POST carries `X-Webhook-Signature: t=<unix>,v1=<hex HMAC-SHA256(secret, "<t>.<body>")>`, Stripe's scheme. Receivers should reject timestamps older than 5 minutes and de-duplicate on `X-Webhook-Id`.
  - **Retries.** A non-2xx answer or a timeout is retried after 10 s, 1 min, 5 min, 30 min, 2 h and 6 h, then marked failed. Every attempt shows under `/deliveries`.
  - **Delivery rules.** Redirects are not followed. Private, loopback and link-local targets are refused at registration and again at delivery (SSRF guard); production also refuses `http://`.

## Billing and usage (phase 6)

- **Plans** come from config (`BILLING__PLANS`, a JSON map of name to `display_name`, `monthly_requests` and an optional `stripe_price_id`). The defaults (free 50, starter 1,000, growth 10,000 requests) are placeholders until pricing is decided.
- **Checkout and portal.** `POST /api/billing/checkout {"plan"}` creates the Stripe customer once and returns a Checkout URL. `POST /api/billing/portal` returns the customer-portal URL, where plan changes and cancellations happen.
- **Stripe is the source of truth.** `POST /api/public/webhooks/stripe` verifies `Stripe-Signature` and applies `checkout.session.completed` and `customer.subscription.created|updated|deleted` to the tenant's `plan` and `billing.*`.
  - **Once only.** Each event id is processed once.
  - **No going back.** An older event never overwrites newer state.
  - **Plan mapping.** An ended subscription returns the tenant to the default plan.
  - **No SDK.** The client is about 100 lines over Stripe's REST API (`src/billing/stripe_client.py`).
- **Billing is per request, not per page.** One extraction run that produced data (`SUCCESS` or `PARTIAL_SUCCESS`) is one request, whatever its page count. A failed run, or the same file uploaded again, costs nothing; a re-extract is a new request. Pages are still recorded, for reporting only.
- **Quota.** Extract (dashboard and public API) answers 402 `quota_exceeded` when requests used this period, plus extractions queued or running now, plus this one would pass the plan's `monthly_requests`. The period is the subscription period, or the calendar month (UTC) without one. A run already queued is never stopped.
- **Usage.** `GET /api/me` shows the plan and the current period's requests used, in progress, limit and remaining, plus documents and pages for information. `GET /api/usage` adds a per-day breakdown by engine and document type (runs, pages, tokens, cost).

## Document types (phase 7)

A document type is **one package under `src/` with a `doc_type.py`** that calls `register_document_type(DocumentTypeSpec(...))`. `src/document_types.py` discovers every such package at startup. For each spec the platform then builds the following, with no edits elsewhere:

- the routes at `/api/<slug>`
- support in the public API's `doc_type`
- templates, corrections and export
- an entry in `GET /api/doc-types`

| Type | Path | Formats | Result |
| --- | --- | --- | --- |
| `invoice` | `/api/invoices` | PDF, images | the ported invoice pipeline (QR, signature, three Gemini calls) |
| `bank_statement` | `/api/bankdoc` | PDF, images, Excel, CSV | account, period, balances, every transaction |
| `payment_advice` | `/api/payment-advices` | PDF, images, Excel, CSV | payer, payee, UTR, settled invoices with TDS and deductions |

- **Schema-driven extraction.** Types other than invoices are described by a pydantic result model, a short prompt and an optional check hook. `src/extraction/generic/` does the rest:
  - **Format layer.** Excel sheets and CSV become tab-separated text for the engine.
  - **Gemini schema.** The response schema is derived from the model.
  - **Coercion.** Values like `"1,20,000.00 Cr"` become `120000.0` and `"(500)"` becomes `-500`.
  - **India rules.** Dates become YYYY-MM-DD, and any `*gstin` field gets its check character repaired.
  - **Same confidence rules** as invoices.
- **Checks catch misreads that no single field shows.**
  - **Bank statements.** The running balance is checked row by row, opening plus credits minus debits must equal the closing balance, and the printed totals must match the rows.
  - **Payment advice.** Each line's gross minus TDS and deductions must equal the amount paid, and the lines must add up to the total paid.
  - **On failure** the check adds a warning and caps the confidence of the fields involved at 0.5.
- **In-house engine.** It serves every type: the block in its response is named after `doc_type` (for example `"bank_statement"`). Spreadsheets reach it as text, like Gemini.

## Hardening (phase 8)

- **PII redaction in logs** (`LOG_REDACT_PII=1`, the default). GSTIN, PAN, Aadhaar, e-mail, phone and long account numbers are masked in every message and traceback before it is written. Platform ids and amounts are left alone.
- **Encryption at rest** (AES-256-GCM, `src/common/security/crypto.py`).
  - **What is covered.** With `SECURITY__ENCRYPTION_KEYS` and `SECURITY__ACTIVE_KEY_ID` set, every stored file and every webhook signing secret is encrypted.
  - **Tenant binding.** The storage key is the associated data, so an object moved under another tenant's prefix fails to decrypt.
  - **Rotation.** Keys rotate by adding a key and moving the active id; old objects still decrypt.
  - **Older data.** Files stored before encryption was turned on still read.
  - **What it does not cover.** MongoDB data relies on the database's own encryption at rest (Atlas or WiredTiger), set in the deployment.
- **Metrics** (Prometheus, `src/common/observability/metrics.py`).
  - **Where.** The API serves `GET /metrics`; the worker serves `:9100`.
  - **Labels.** Requests are counted by route template, and runs, pages, engine attempts and cost by type and engine. Per tenant there are runs and billable pages. There are also webhook attempts, Stripe events and quota rejections.
- **Trace ids.** Each worker job carries the id of the API request that queued it (`trace=` in its log lines, `trace_id` in JSON logs and on the extraction record). Grepping one request id shows both the request and the job.
- **Admin API** (`ADMIN__TOKEN`) is for operators. It lists tenants with this month's pages, can suspend a tenant or change its plan, and shows engine stats (runs by status, attempt outcomes and latency, pages, cost).
- **Retention.** `RETENTION__DELETE_SOURCE_AFTER_DAYS` removes stored originals older than N days in a daily worker cron (02:30 UTC). Results and usage stay, and a re-extract answers `source_missing`.
- **Tenant isolation under load.** A test runs 8 tenants × 6 uploads concurrently with cross-tenant reads and deletes, then concurrent worker runs, and checks every row stays in its tenant.
- **Load test.** `scripts/loadtest.py` drives a running stack through the public API: tenants, concurrent extractions, polling, an isolation probe, and latency percentiles. Set `EXTRACTION__ENGINE_ORDER='["loadtest"]'` to use the canned engine (refused in production) so no model is called.
  - **Measured here.** One worker (10 concurrent jobs) with encryption on did 32 extractions in 19.6 s. Create took 188 ms at p50 and 230 ms at p95.
  - **Bottleneck.** The 300 DPI QR scan, not the API, so scale workers on CPU.
- **CI and deploy.**
  - **CI.** `.github/workflows/ci.yml` runs ruff, the tests against MongoDB and Redis services, and an image build.
  - **Kubernetes.** `deploy/k8s/` is a cloud-agnostic kustomize base: API and worker Deployments with HPAs, a PDB, probes, non-root and read-only containers, plus a ConfigMap and an example Secret.
  - **Container.** The image has a health check.

## Run it

```bash
docker compose up --build
curl localhost:8000/api/public/health
```

The stack has six services (`EXTRACTION__ENGINE_ORDER='["loadtest"]' docker compose up` runs it with the canned engine):

- `api` serves FastAPI on :8000.
- `worker` is the arq worker that consumes the job queue.
- `mongo` and `redis` back the data and the queue.
- `s3` is local S3-compatible storage on :8333.
- `s3-init` creates the bucket and exits.

API docs are at `/docs` (turned off in production); developer API docs at `/api/public/v1/docs` (always on). Worker metrics are on :9100.

Without Docker:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # STORAGE__BACKEND=local needs no S3
uvicorn src.main:app --reload
arq src.workers.worker.WorkerSettings
```

## Frontend

`frontend/` is the FieldIQ web app. It calls the dashboard API (user JWT) through one client, `frontend/src/lib/api.ts`:

- **Base URL.** `VITE_API_URL`, default `http://localhost:8000` (`frontend/.env.example`).
- **Auth.** `/login` signs up (`POST /api/auth/signup`) or logs in (`POST /api/auth/login`). Tokens are kept in `localStorage` and sent as `Authorization: Bearer`. A 401 triggers one `POST /api/auth/refresh` and a retry; a failed refresh sends the user back to `/login`.
- **Errors.** The `{"error": {"code", "message", "details"?, "request_id"}}` envelope is raised as `ApiError` and shown as a toast.
- **Extraction (`/extract`).** Each file is uploaded (`POST /api/invoices/upload`), extracted (`POST .../{id}/extract`), polled (`GET .../{id}`) until `extracted` or `failed`, then read (`GET .../{id}/fields`). Edited values are sent as corrections (`PATCH .../{id}/fields` with `revision`). CSV and Excel use `GET .../{id}/export`. "Save as template" creates a template (`POST /api/templates`) with the selected field paths. The header shows the user and remaining requests from `GET /api/me`.
- **CORS.** The dev server runs on `:8080`; `APP__CORS_ORIGINS` in `.env.example` and `docker-compose.yml` allows it.

```bash
cd frontend
cp .env.example .env    # optional; the default points at localhost:8000
npm install
npm run dev             # http://localhost:8080
npm run build && npm test && npm run lint
```

`docker compose up` also starts the frontend dev server on :8080.

## Tests and lint

```bash
docker compose up -d mongo redis   # integration tests use real MongoDB and Redis
pytest                             # unit tests always; integration tests skip if those are down
ruff check . && ruff format --check .
```

Integration tests create a throwaway database per test and use Redis DB 15. They include the cross-tenant isolation checks. Outbound HTTP (webhook receivers, Stripe) is an `httpx2.MockTransport` set on `Resources.http_transport`.

Load test against a running stack:

```bash
python scripts/loadtest.py --base-url http://localhost:8000 --tenants 10 --docs 20 --concurrency 50
```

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
    india/             GSTIN checksum and date normalisation, shared by every type
    security/          PII redaction for logs, AES-GCM encryption at rest
    observability/     Prometheus metrics and GET /metrics
    ratelimit.py       per-tenant and per-IP fixed-window limits on Redis
    resources.py       owns every connection (and the cipher, outbound HTTP transport)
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
    engines/           ExtractionEngine contract, in-house HTTP engine, fallback router, canned load-test engine
    generic/           schema-driven types: format layer (Excel/CSV), Gemini schema from the model, extractor
    registry.py        DocumentTypeSpec registry: slug, extractor, result schema, formats
    models/public.py   the extraction as the public API and webhooks show it
    services/          extraction lifecycle (queue, run, fields), corrections, export
    api/               per-type routers (build_type_router), GET /api/doc-types
  invoice/             invoices: doc_type.py, extraction (prompts, schemas, engine, pipeline), qr, utils
  bank_statement/      doc_type.py, models, balance checks           -> /api/bankdoc
  payment_advice/      doc_type.py, models, total checks             -> /api/payment-advices
  templates/           per-tenant templates: CRUD and resolution
  webhooks/            endpoints, signing, SSRF guard, deliveries and retries
  billing/             plans, Stripe client, Checkout/portal, Stripe webhook, usage and quota
  admin/               platform operators' API
  document_types.py    discovers src/<package>/doc_type.py
  public_api/          GET /api/public/health; v1 sub-app (/api/public/v1), idempotency
  workers/worker.py    arq: extract_document, deliver_webhook, retention cron, ping
scripts/loadtest.py    load test through the public API
deploy/k8s/            kustomize base for Kubernetes
.github/workflows/     CI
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
- **A new document type** is one package with a `doc_type.py`: a result model, a prompt and optional checks (see `src/bank_statement/`). Routes, API, templates, export and the worker pick it up.
- **Outbound calls** (webhooks, Stripe) never follow redirects, have timeouts, and log no secrets. Webhook targets are re-checked against private address ranges at every delivery.

## Changes from the base extraction code

The port keeps the stage order, prompts, call settings and status semantics. These are the deliberate differences:

- **Removed as validation:** the PO lookup and item mapping, and the `provided_gstin` match.
- **Made a tenant setting:** the hard-coded logistics-company GSTIN exclusion is now the template's `excluded_pans`.
- **Item prompt:** it keeps the base's Step 1, Step 1B and column rules, without the DB matching. It adds `serial_no`, `amount` and `item_code` (the printed MSN or item ID).
- **Fixed in the base `json_cleaner`:** truncation recovery closed an item list with `}]` and left the root object open. It now closes every open bracket in order.
- **Fixed in the base `fix_gstin_checksum`:** a fix of position 14 alone was reported as no change, so it was thrown away. It is now kept.
- **QR handling:** a decoded GST QR now sets `is_e_invoice`. The QR buyer GSTIN is applied to `buyer.gstin`; the base wrote it to a key that never reached the response.
- **FS failures:** a failed FS call now also gives `PARTIAL_SUCCESS`, not only a failed items call.
