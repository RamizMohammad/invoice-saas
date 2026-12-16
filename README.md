# Bear Docs

Document extraction for CAs, startups and small finance teams that don't run much infrastructure. Upload an invoice from the **web panel**, or send it from your own software with an **API key**, and get back structured fields with a confidence score for each. The whole stack idles under 1 GB of RAM (see [Memory](#memory)).

It runs as three containers, plus Postgres, Redis and PixelVault:

```
 web panel (Vercel) ─┐
 customer API keys ──┴─► app :8010 ──► extraction :8011 ──► lightocr :3000
                          │  login, members, API keys,      engine choice:          OCR only
                          │  usage, Razorpay billing,       light-ocr + rules,
                          │  uploads/downloads (PixelVault), Gemini vision only
                          │  results, exports, job worker    when rules miss
                          └─► Postgres, Redis, PixelVault
```

- **app** (`src/app/main.py`) is everything customer-facing, in one process: the customer API (`src/app/accounts/api.py`), the documents API (`src/app/documents/api.py`, mounted in memory) and the job worker. It is the only container with a public port and the only one that touches PixelVault and the databases.
- **extraction** (`src/extraction/main.py`) chooses the engine and returns the result. It gets the file bytes from the app with `X-Engine-Key`, holds no data and has no public port.
- **lightocr** (`services/lightocr`) only reads text off pages. Only extraction calls it.

The web panel (`frontend/`) is its own service on Vercel and calls the app over HTTPS (see [Web panel](#web-panel)). The earlier multi-tenant version is kept on the `saas-full` branch.

## API

These are the documents API's routes. In the three-container layout it is not exposed: customers call the same routes on the app at `/v1/...` with their own API keys (see [Accounts app](#accounts-app)), and the app reaches the documents API in memory.

| Route | What it does |
| --- | --- |
| `POST /v1/extractions` | upload a file (`file`, `doc_type`, optional `dedupe`, optional `products`) and start extracting it; 202, or 200 for a file already uploaded |
| `GET /v1/extractions` | newest first, `?doc_type=&status=&limit=&cursor=`, or `?ids=a,b,c` (up to 100) for a batch |
| `GET /v1/extractions/{id}` | status, then the result |
| `PATCH /v1/extractions/{id}/fields` | correct fields |
| `POST /v1/extractions/{id}/review` | confirm the values as they are; marks it reviewed |
| `GET /v1/extractions/{id}/file` | the uploaded file, served inline |
| `GET /v1/extractions/{id}/export?format=json\|csv\|xlsx` | download the result |
| `DELETE /v1/extractions/{id}` | delete the document, its file and its results |
| `GET /v1/doc-types` | supported types, their formats and fields |
| `GET /health` | dependency health, no key needed |
| `GET /docs`, `GET /openapi.json` | interactive docs and the OpenAPI document |

```bash
curl -H "X-API-Key: $API_KEY" -F file=@bill.pdf -F doc_type=invoice \
     http://localhost:8010/v1/extractions      # 202 {"id": "doc_...", "status": "queued"}
curl -H "X-API-Key: $API_KEY" http://localhost:8010/v1/extractions/doc_...     # poll until completed or failed
```

- **One resource per document.** `status` is `pending`, `queued`, `processing`, `completed` or `failed`. `result` holds the latest successful extraction and `error` the reason for a failure. The model is `src/app/documents/results.py`.
- **No double work.** The same file again returns the existing extraction (200) without extracting it again; a failed one is re-queued. `dedupe=false` opts out: the upload is always a new extraction and is never matched later (the accounts app uses this so two accounts never share one).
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

**Engines.** The worker in the app sends the file to the extraction container (`ENGINE__URL`), which tries its engines in order:

1. **light-ocr + rules** (`src/extraction/rules/`), when `LIGHTOCR__URL` is set. PDF pages are rendered at 200 DPI and read by light-ocr; the OCR lines are grouped into rows and a rules extractor reads the fields: labels found on the same line or in the cell below ("Invoice No.", "Dated", "Grand Total", ...), GSTINs and PANs by pattern with OCR repairs (`O→0`, `I→1` by position, then the checksum), the supplier from the header, the bill-to and ship-to blocks (side by side or stacked), GST rates, charges, transport, the e-way bill page and the item table (header detection, wrapped descriptions). No AI call is made. Each field's confidence is the OCR confidence of the text it came from; signature and stamp flags, which OCR cannot see, are left false at 0.3.
2. **Gemini vision**, when a Vertex key is set, only if light-ocr fails: unreachable or busy past its retries, a scan too blurry (mean OCR confidence under `LIGHTOCR__MIN_OCR_CONFIDENCE`, 0.6), or a required field missing (`invoice_number`, `invoice_total`, `supplier_gstin`, line items) or line items that add up to more than the total. It gets the three prompts (invoice, FS, items) from `src/extraction/prompts/invoice.py` with the schemas in `src/extraction/schemas/invoice.py`.

Every try is recorded in `engine_attempts`, with the reason light-ocr was passed over (`lightocr_incomplete`, `missing=...`). If no engine reads every required field (Gemini not configured, or it fails too), light-ocr's partial read is returned as `PARTIAL_SUCCESS`: what it read is kept, a `fields_not_found` warning names what is missing, and if the item rows add up to more than the total they are kept with a `line_items_unverified` warning and every value in them marked for review. With neither configured, uploads answer 503 and the document stays `pending`.

**Optional product list.** An upload may carry `products`, a JSON array of up to 2000 objects, each with a `product_id` and any of `product_name`, `qty`, `unit_price`, `unit`, `hsn_code`, `spo_item_id`, `msn`. Line items are still read as printed; afterwards each is matched to at most one product, in this order: the SpoItemID (a 6-7 digit id in the description or item code), the MSN, then the description (similarity of at least 0.55). A matched row gains `product_id`, the list's `db_*` values, `identified_through` and a `match_remark` naming any quantity, price, unit or HSN difference; the result gains `product_match` with the counts and the unmatched product ids. Without `products` nothing is matched (`src/extraction/utils/products.py`).

**E-way bill.** `invoice.ewaybill_details` (number, date) comes from the invoice block, and `eway` (the 8 fields of an attached e-way bill page) from the FS block; `eway` is null when the document has no e-way bill.

**Master format.** Every engine's reading becomes one master invoice (`src/extraction/master/`) the moment the engine returns; nothing after that reads an engine's JSON. Every output format is a mapping from the master (`src/extraction/mappings/`). Today there is one, `bear_docs_api.py`, which gives the API result below and the CSV/Excel exports; another format (Tally, say) would be another module there.

- **Same paths as the API result.** `invoice.invoice_number`, `supplier.gstin`, `line_items.0.quantity` and the rest, so field confidence and corrections address both. It adds derived values: each party's `state_code` and `state` from its GSTIN, `gst.tax_type` (intra- or inter-state), `totals.items_amount`, plus `checks` and `schema_version`.
- **Normalised.** "Not Found" becomes `null`; GSTIN, PAN, e-way bill and vehicle numbers lose their spaces; HSN keeps digits only; dates are real calendar dates as `YYYY-MM-DD` (a printed date that can't be read is `null` and fails `date_readable`, naming what was printed).
- **Cross-checked** (`master/checks.py`): GSTIN format and check character; PAN against GSTIN; CGST+SGST within one state and IGST across states; CGST = SGST; quantity × rate (less discount) = line amount; line amounts within the total; lines + charges + GST = total; 4/6/8-digit HSN; invoice date between 2017-07-01 and today; the e-way bill page naming the same invoice, supplier and amount. A failed check becomes a `check_<code>` warning, and the fields it doubts are capped at 0.5 confidence, so they are marked for review.
- **Stored** with each extraction (`extractions.master`). A correction updates it, and its derived values and checks are worked out again.

**Output.** `GET /v1/extractions/{id}` returns the resource below; its `result` has `fields` (flat, `"invoice.invoice_number": {value, confidence, source, original}`), `line_items` (the same per cell), `warnings`, `engine`, `model_version`, `revision` and `reviewed`. The nested result, engine attempts and corrections audit trail are kept on the extraction record in Postgres. The field names map from the base keys as listed in `src/extraction/models/invoice.py`. Missing text is `null`, not `""`.

**Confidence.** The rules are in `src/extraction/utils/confidence.py`:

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
- **Encryption at rest** (AES-256-GCM, `src/common/crypto.py`).
  - **What is covered.** With `SECURITY__ENCRYPTION_KEYS` and `SECURITY__ACTIVE_KEY_ID` set, every stored file is encrypted.
  - **Key binding.** The storage key is the associated data, so an object copied under another key fails to decrypt.
  - **Rotation.** Keys rotate by adding a key and moving the active id; old objects still decrypt.
  - **Older data.** Files stored before encryption was turned on still read.
  - **What it does not cover.** Postgres data relies on the database's own encryption at rest (on by default in RDS, Cloud SQL and most managed Postgres), set in the deployment.
- **Trace ids.** Each worker job carries the id of the API request that queued it (`trace=` in its log lines, `trace_id` in JSON logs and on the extraction record). Grepping one request id shows both the request and the job.
- **Retention.** `RETENTION__DELETE_SOURCE_AFTER_DAYS` removes stored originals older than N days in a daily worker cron (02:30 UTC). Results stay, and a re-extract answers `source_missing`.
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
| Postgres | `DATABASE__URL` (`postgresql://user:pass@host:5432/extraction?sslmode=require`) | the same `DATABASE__URL`; its tables in the `accounts` schema of that database |
| Redis | `REDIS__URL` (`redis://user:pass@host:6379/0`, `rediss://` for TLS) | the same `REDIS__URL` |
| File storage (PixelVault) | `STORAGE__PIXELVAULT_URL` | Needs `SECURITY__ENCRYPTION_KEYS` outside development; see [Storage](#storage) |
| API access | `API__KEY` | `ACCOUNTS_AUTH__JWT_SECRET` |
| Extraction container | `LIGHTOCR__URL`, `LIGHTOCR__MIN_OCR_CONFIDENCE`, `GEMINI__CREDENTIALS_FILE` or `GEMINI__CREDENTIALS_JSON`, `ENGINE__KEY`, `ENGINE__CONCURRENCY` | |
| App → extraction | `ENGINE__URL`, `ENGINE__KEY` (the same value in both containers), `ENGINE__TIMEOUT_SECONDS` | |
| Payments | | `ACCOUNTS_RAZORPAY__KEY_ID`, `__KEY_SECRET`, `__WEBHOOK_SECRET`, `__PLAN_IDS` |
| Web panel origins | | `ACCOUNTS_APP__CORS_ORIGINS` (the Vercel domains) |
| Encryption at rest | `SECURITY__ENCRYPTION_KEYS`, `SECURITY__ACTIVE_KEY_ID` | |

The two apps use separate variables even when they share a server, so each can get its own database user. Staging and production refuse to start without `API__KEY`, `ACCOUNTS_EXTRACTION__API_KEY` (set both to the same value: the app's accounts part sends it to its documents part), `ACCOUNTS_AUTH__JWT_SECRET` and `ENGINE__KEY`.

## Database

Both apps use PostgreSQL through SQLAlchemy's async engine on asyncpg. Each has its own database and its own Alembic history:

```bash
alembic -n extraction upgrade head     # documents, extractions, storage_objects
alembic -n accounts upgrade head       # accounts, users, refresh_tokens
```

The apps never create tables on startup; run the migrations first (Compose does it in its `migrate` service). Tables are declared next to their repository (for example `src/app/documents/tables.py`). After changing one, generate a migration with `alembic -n extraction revision --autogenerate -m "..."`, review it, and commit it. A test fails if the tables in code and the migrations drift apart.

Repositories return plain dicts, so services never see SQL. Ids are prefixed and time-ordered (`doc_019ac…`), and list endpoints page by id. Results, fields and corrections are `JSONB` columns.

## Run it

```bash
cp .env.example .env
docker compose up --build
curl localhost:8010/health
```

The stack has these services:

- `app` serves the accounts app, the customer API and the documents API on :8010, and runs the job worker.
- `extraction` picks the engine and extracts; reachable only by `app` on the compose network.
- `lightocr` reads text off pages (`services/lightocr`); reachable only by `extraction`.
- The `app` container creates the database in `DATABASE__URL` only if it doesn't exist, then applies both apps' migrations (extraction tables in `public`, accounts tables in the `accounts` schema) before starting.

Postgres, Redis and [PixelVault](https://github.com/RamizMohammad/PixelVault) are not in Compose: the stack uses your existing servers, with their addresses and credentials in `.env` (`DATABASE__URL` and `REDIS__URL`, shared by both apps, and `STORAGE__PIXELVAULT_URL`). Inside the containers:

- **A server on the same machine** is `host.docker.internal`, not `localhost`. Postgres must listen on the Docker bridge (`listen_addresses`), with `pg_hba.conf` allowing the Docker subnet; Redis's `bind` must include it too.
- **A server in another Compose project** is reachable by its service name: set `EXISTING_NETWORK` to that project's network (`docker network ls`) and `EXISTING_NETWORK_EXTERNAL=true`.
- **A managed or remote server** is its hostname; set `DATABASE__SSL_MODE=require` where needed.

The database user needs `CREATEDB` for `migrate` to create the databases; otherwise create `extraction` and `accounts` yourself first.

The web panel is not in Compose; run it with `cd frontend && bun run dev` (:8080), or deploy it to Vercel.

Without Docker:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # STORAGE__BACKEND=local needs no PixelVault; point DATABASE__* at a Postgres
createdb extraction && createdb accounts
alembic -n extraction upgrade head && alembic -n accounts upgrade head
uvicorn src.extraction.main:app --port 8011                     # with LIGHTOCR__URL and/or Gemini set
ENGINE__URL=http://localhost:8011 uvicorn src.app.main:app --reload --port 8010
```

## light-ocr (services/lightocr)

`services/lightocr` is the vendored [light-ocr](https://github.com/arcships/light-ocr) server: `POST /api/v1/ocr` with a page image answers text lines with a confidence and a box each. The model (~320 MB) loads in a child process on the first page and is unloaded after `IDLE_UNLOAD_SECONDS` without work, so it idles at about 50 MB. When it is busy (429), restarting its model (5xx) or briefly unreachable, the extraction container waits and retries for up to 45 s before falling back. An unload never touches a request already arriving: the next page starts a fresh OCR process, and a process that dies under a page is replaced and the page retried once.

Photos and scans are turned upright by their EXIF orientation and shrunk to 2400 px on the long side before OCR. A page that reads sideways (most text boxes taller than wide) is turned 90° both ways and read again, and one that reads with low confidence is also tried upside down; the best reading is kept. Upright pages are read once. The fields are read by the rules in `src/extraction/rules/`, tested against real light-ocr output in `tests/fixtures/ocr/`.

## Storage

Files are stored through `StorageBackend` (`src/app/core/storage.py`) under keys like `documents/<id>/original.pdf`. Pick the backend with `STORAGE__BACKEND`:

- **`pixelvault`** (docker compose default): [PixelVault](https://github.com/RamizMohammad/PixelVault)'s `/files` API. PixelVault names files itself, so the key → `file_id` map lives in the `storage_objects` table of the extraction database. Every file is uploaded under one PixelVault user, `STORAGE__PIXELVAULT_USER_ID` (default `bear-docs`). Deleting a document deletes its PixelVault file; a file already gone from PixelVault counts as deleted.
- **`local`**: a directory, for development and single-server setups.

**PixelVault does not authenticate file downloads.** Anyone who can reach it and knows a `file_id` can read or delete that file. So:

- keep it on a private network (a Docker network, or behind nginx with no public `/files` route);
- set `SECURITY__ENCRYPTION_KEYS` and `SECURITY__ACTIVE_KEY_ID`. Files are then encrypted with AES-256-GCM before they leave the app, and PixelVault only holds ciphertext.

Staging and production refuse to start with `pixelvault` and no encryption key.

## Web panel

`frontend/` is the Bear Docs web panel (TanStack Start, React, Tailwind): landing page, signup and login, overview, uploads, document review and corrections, exports, a developer guide with copy-paste examples, API keys and team members. It talks to the app container only (`VITE_API_URL`, default `http://localhost:8010`), and is deployed separately on Vercel (`frontend/vercel.json`, root directory `frontend`, `VITE_API_URL` set to the app's public HTTPS address). Add the Vercel domains to `ACCOUNTS_APP__CORS_ORIGINS`. `/billing` opens Razorpay Checkout. The bear mascot and his moments live in `frontend/src/components/bear/`. See `frontend/README.md`.

## Memory

Measured on 2026-12-02 with the three backend containers running natively (PSS per process, so shared pages are counted once), with the compose settings: Postgres `shared_buffers=64MB`, Redis `maxmemory 64mb`, `WORKER__MAX_JOBS=2`, `ENGINE__CONCURRENCY=2`, `MALLOC_ARENA_MAX=2`, PixelVault as the store. The web panel runs on Vercel and is not counted.

| State | app | extraction | light-ocr | Postgres | Redis | PixelVault | **Total** |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Cold idle | 126 | 52 | 48 | 65 | 5 | 57 | **353 MB** |
| Right after work (model still loaded) | 133 | 196 | 432 | 71 | 5 | 56 | **893 MB** |
| Idle, 2 min after work (model unloaded) | 134 | 200 | 53 | 71 | 5 | 56 | **519 MB** |
| Peak: 12 invoices at once | | | | | | | **1.21 GB** |

What keeps it there:

- **light-ocr unloads.** The model is unloaded after `IDLE_UNLOAD_SECONDS`; raise that for faster first pages, lower it for a smaller footprint.
- **The app never extracts.** It sends files to the extraction container, so OpenCV, PyMuPDF rendering and the Gemini SDK are not loaded in it.
- **The extraction container trims.** After each request it returns freed memory to the OS (`src/common/memory.py`).
- **Peak follows concurrency.** It is set by `ENGINE__CONCURRENCY` and light-ocr's queue, since each document's page renders and QR scan hold large images.

## Tests and lint

```bash
# integration tests use a real Postgres and Redis (TEST_DATABASE_URL, TEST_REDIS_URL, below)
pytest                             # unit tests always; integration tests skip if those are down
ruff check . && ruff format --check .
(cd services/lightocr && npm install && npm test)   # real model: lazy load, OCR, idle unload, errors
(cd frontend && npm install && npm test && npx tsc --noEmit)
```

Integration tests run each app's migrations once into a template database, copy it for every test, and use Redis DB 15. Point them at another server with `TEST_DATABASE_URL` (default `postgresql://postgres:postgres@localhost:5432/postgres`) and `TEST_REDIS_URL` (default `redis://localhost:6379/15`).

Load test against a running stack:

```bash
python scripts/loadtest.py --base-url http://localhost:8010 --docs 200 --concurrency 50
```

## Layout

```
src/
  app/                   container 1, everything customers use (the only public one)
    main.py              starts it: customer API + documents API (in memory) + job worker
    accounts/            who you are and what you may do
      api.py             the customer FastAPI app (/api for the web panel, /v1 for API keys)
      routes.py          every customer route: signup/login, members, API keys, usage, billing, extractions
      auth.py            who is calling: a logged-in user (Bearer token) or an API key
      login.py           signup, login, passwords, tokens, rate limit
      members.py, roles.py   team members and their roles
      api_keys.py        customer API keys
      billing.py         Razorpay plans, checkout and webhooks
      usage.py           monthly document limits
      my_documents.py    an account's own documents (checks ownership, then asks documents/)
      tables.py          accounts schema: every table and its queries
      settings.py        settings of the customer side (ACCOUNTS_*)
      models.py          request and response bodies
    documents/           each uploaded invoice, start to finish (reading it is extraction's job)
      api.py, routes.py  upload, status, result, edit, export, delete
      upload.py          file checks, duplicate check, delete, retention
      status.py          queued, processing, completed, failed, and the allowed moves
      results.py         saves results, applies edits, exports JSON / CSV / XLSX, queues and runs a job
      tables.py          documents database: documents and extractions tables (migrations read it)
      client.py          how accounts/ calls these routes
    core/                plumbing
      db.py              Postgres connection, shared query helpers, migration runner
      storage.py         file storage: PixelVault or a local folder
      queue.py, jobs.py  Redis job queue and the background worker
      engine_client.py   HTTP client for the extraction container
      connections.py     opens and closes every connection
  extraction/            container 2, reads invoices (private)
    main.py              starts it: POST /v1/extract, GET /health
    extract.py           the flow: light-ocr + rules first, Gemini when they fall short; QR scan; then utils/fix_invoice.py
    prompts/             one file per document type: invoice.py (the three invoice prompts, from the base project)
    schemas/             one file per document type: invoice.py (the JSON schema each prompt answers with)
    models/              invoice.py (result fields), outcome.py (what an engine returns)
    rules/               the light-ocr path: ocr.py (light-ocr client, pages, rows), invoice.py (field rules), engine.py
    master/              the master format: model.py, build.py (engine reading -> master), checks.py (cross-checks)
    mappings/            master -> output formats: bear_docs_api.py (the API result, fields, warnings)
    gemini.py            Gemini client and cost; json_cleaner.py repairs its JSON
    utils/               from the base utils: qr.py (pyzbar QR decode), gstin.py, dates.py, signature.py,
                         fix_invoice.py (on the master: QR corrections, GSTIN repair, signature, checks),
                         products.py (optional product matching), confidence.py (per-field score)
    errors.py            turns model failures into stable error codes
    doc_types.py         the supported types (invoice), their result schema and formats
  common/                used by both containers
    config.py            settings (env vars, nested with __, e.g. DATABASE__URL)
    logs.py              logging setup; context.py (request id), errors.py (one JSON error envelope),
                         crypto.py (AES-GCM at rest), redaction.py (PII in logs), health.py, memory.py
migrations/extraction/  Alembic history of the extraction database
migrations/accounts/    Alembic history of the accounts schema (alembic.ini has both)
services/lightocr/     the vendored light-ocr server (OCR only)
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
- **A new document type** is a file in prompts/, a file in schemas/, a result model and an entry in `src/extraction/doc_types.py`.

## Accounts app

The customer side of the app container (accounts, members, keys, usage, billing in `src/app/`) has its own settings (prefixed `ACCOUNTS_`, e.g. `ACCOUNTS_AUTH__JWT_SECRET`), its own `accounts` schema in the shared Postgres database (`DATABASE__URL`), the shared Redis (`REDIS__URL`) and never imports the extraction code. It reaches the documents API through an HTTP client, in memory inside the app container (`src/app/main.py`) or over the network when run on its own (`uvicorn src.app.accounts.api:app`, `ACCOUNTS_EXTRACTION__URL`). Docs are at `/docs`.

| Method | Path | Who |
| --- | --- | --- |
| POST | `/api/auth/signup` | anyone: creates an account and its owner |
| POST | `/api/auth/login`, `/api/auth/refresh`, `/api/auth/logout` | anyone |
| GET | `/api/me` | signed in |
| GET | `/api/members` | signed in |
| POST | `/api/members` | owner, admin (only the owner adds admins) |
| PATCH | `/api/members/{user_id}` | owner: change a role |
| DELETE | `/api/members/{user_id}` | owner; admins remove members only |
| POST | `/api/extractions` | signed in: upload a file (`file`, `doc_type`, optional `products`) |
| GET | `/api/extractions`, `/api/extractions/{id}` | signed in: this account's extractions |
| PATCH | `/api/extractions/{id}/fields` | signed in: correct fields |
| POST | `/api/extractions/{id}/review` | signed in: confirm the values |
| GET | `/api/extractions/{id}/file` | signed in: the uploaded file |
| GET | `/api/extractions/{id}/export?format=` | signed in |
| DELETE | `/api/extractions/{id}` | owner, admin |
| GET | `/api/doc-types` | signed in |
| GET | `/api/usage` | signed in: this month's documents against the plan |
| GET, POST | `/api/api-keys` | owner, admin: list keys, create one (shown once) |
| DELETE | `/api/api-keys/{key_id}` | owner, admin: revoke |
| GET | `/api/billing` | signed in: plan, subscription, plans on sale |
| POST | `/api/billing/subscription`, `/api/billing/verify`, `/api/billing/cancel` | owner, admin |
| POST | `/api/billing/webhook` | Razorpay (signed) |
| any | `/v1/extractions...`, `/v1/doc-types`, `/v1/usage` | the customer API: same routes, with `X-API-Key` |

- **Tokens.** The access token is a 15-minute JWT that names the user. The user, role and account are read from the database on every request, so a role change or removal applies at once. Refresh tokens are random, stored hashed, rotate on every use, and a reused one revokes all of that user's sessions.
- **Passwords** are Argon2id. Unknown emails take as long as wrong passwords, and both get the same message.
- **Signup, login and refresh** are limited per IP (`ACCOUNTS_RATE_LIMIT__AUTH_REQUESTS_PER_MINUTE`, default 20).
- **Outside development** it refuses to start without `ACCOUNTS_AUTH__JWT_SECRET`, `ACCOUNTS_AUTH__API_KEY_PEPPER` (both 32+ random characters) and `ACCOUNTS_EXTRACTION__API_KEY`.

**Who owns which extraction.** The accounts schema has an `extractions` table with one row per upload: the extraction id, the account, who uploaded it, the doc type, the filename and the file's hash. Every `/api/extractions` call checks that row first, and only then forwards to the extraction service. Responses are the extraction service's, plus `uploaded_by`.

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
**Billing (Razorpay subscriptions).** Create one Razorpay plan per paid plan, set `ACCOUNTS_RAZORPAY__PLAN_IDS={"starter": "plan_...", "pro": "plan_..."}` with the key id, key secret and webhook secret, and point a Razorpay webhook at `https://<app host>/api/billing/webhook` with the `subscription.*` events. Billing stays off (`enabled: false`, 503 on purchase) until the keys are set.

- **Upgrade.** An owner or admin picks a plan; the app creates a subscription with the account id and plan in its notes, and the panel opens Razorpay Checkout with it. Checkout's success handler posts the payment id and signature to `/api/billing/verify`; once `HMAC-SHA256(key_secret, payment_id|subscription_id)` matches and the subscription's notes name this account, the account moves to the plan.
- **Webhooks keep it in step**, signed with `X-Razorpay-Signature` and applied once per `X-Razorpay-Event-Id`. `activated`/`charged`/`resumed` keep the paid plan (and activate it if Checkout closed before verify); `halted`, `cancelled`, `completed`, `expired` and `paused` move the account to the default plan.
- **Changing plan** creates a new subscription; once it is paid, the old one is cancelled at once and its later events are ignored.
- **Cancel** stops renewal at the end of the paid period; the plan stays until Razorpay sends `cancelled`.
- No card or UPI details reach Bear Docs.

## Changes from the base extraction code

The port keeps the stage order, prompts, call settings and status semantics. These are the deliberate differences:

- **Item mapping is optional:** the base's PO lookup is replaced by matching against a product list sent with the upload (SpoItemID, MSN, description), with the same `product_id`, `db_*` and `identified_through` fields. The `provided_gstin` match is still removed.
- **Removed:** the hard-coded logistics-company GSTIN exclusion. No party is excluded when picking the supplier GSTIN.
- **E-way bill:** extracted again, as `ewaybill_details` on the invoice block and `fs_eway_info` on an attached e-way bill page.
- **Item prompt:** it keeps the base's Step 1, Step 1B and column rules, without the DB matching. It adds `serial_no`, `amount` and `item_code` (the printed MSN or item ID).
- **Fixed in the base `json_cleaner`:** truncation recovery closed an item list with `}]` and left the root object open. It now closes every open bracket in order.
- **Fixed in the base `fix_gstin_checksum`:** a fix of position 14 alone was reported as no change, so it was thrown away. It is now kept.
- **QR handling:** a decoded GST QR now sets `is_e_invoice`. The QR buyer GSTIN is applied to `buyer.gstin`; the base wrote it to a key that never reached the response.
- **FS failures:** a failed FS call now also gives `PARTIAL_SUCCESS`, not only a failed items call.
