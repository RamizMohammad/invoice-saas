/**
 * Client for the extraction backend (FastAPI, see ../../README.md).
 *
 * - One base URL, from VITE_API_URL (default http://localhost:8000).
 * - Dashboard auth: `Authorization: Bearer <access_token>`. On a 401 the client
 *   rotates the refresh token once (/api/auth/refresh) and retries the request.
 * - Every backend error is `{"error": {"code", "message", "details"?, "request_id"?}}`
 *   and is raised as an ApiError.
 */

export const API_URL = (
  (import.meta.env["VITE_API_URL"] as string | undefined) ||
  "http://localhost:8000"
).replace(/\/+$/, "");

// -- errors -------------------------------------------------------------------

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;
  readonly requestId: string | undefined;

  constructor(
    status: number,
    code: string,
    message: string,
    details?: unknown,
    requestId?: string,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

async function toApiError(res: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    // not JSON (proxy error page, network middlebox); fall through
  }
  const err = (
    body as {
      error?: {
        code?: string;
        message?: string;
        details?: unknown;
        request_id?: string;
      };
    } | null
  )?.error;
  if (err)
    return new ApiError(
      res.status,
      err.code ?? "error",
      err.message ?? res.statusText,
      err.details,
      err.request_id,
    );
  return new ApiError(
    res.status,
    "http_error",
    res.statusText || `Request failed (${res.status})`,
  );
}

/** A readable message for a toast. */
export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (
      e.code === "validation_error" &&
      Array.isArray(e.details) &&
      e.details.length
    ) {
      const first = e.details[0] as { msg?: string; loc?: unknown[] };
      const field = Array.isArray(first.loc)
        ? first.loc.filter((p) => p !== "body").join(".")
        : "";
      return field
        ? `${field}: ${first.msg ?? e.message}`
        : (first.msg ?? e.message);
    }
    return e.message;
  }
  if (e instanceof TypeError)
    return `Cannot reach the API at ${API_URL}. Is the backend running?`;
  return e instanceof Error ? e.message : String(e);
}

// -- token storage ------------------------------------------------------------

export type Tokens = {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
};

const TOKENS_KEY = "fieldiq.tokens";

export function getTokens(): Tokens | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(TOKENS_KEY);
    return raw ? (JSON.parse(raw) as Tokens) : null;
  } catch {
    return null;
  }
}

export function setTokens(tokens: Tokens | null): void {
  if (typeof window === "undefined") return;
  try {
    if (tokens) window.localStorage.setItem(TOKENS_KEY, JSON.stringify(tokens));
    else window.localStorage.removeItem(TOKENS_KEY);
  } catch {
    // storage blocked (private mode); the session then lasts for this page only
  }
}

export const isLoggedIn = () => getTokens() !== null;

// -- core request -------------------------------------------------------------

type RequestOptions = {
  method?: string;
  json?: unknown;
  form?: FormData;
  auth?: boolean;
  query?: Record<string, string | number | undefined>;
};

let refreshing: Promise<boolean> | null = null;

/** Rotate the refresh token. Concurrent 401s share one refresh call. */
function refreshTokens(): Promise<boolean> {
  if (!refreshing) {
    refreshing = (async () => {
      const current = getTokens();
      if (!current) return false;
      const res = await fetch(`${API_URL}/api/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: current.refresh_token }),
      });
      if (!res.ok) {
        setTokens(null);
        return false;
      }
      setTokens((await res.json()) as Tokens);
      return true;
    })().finally(() => {
      refreshing = null;
    });
  }
  return refreshing;
}

async function send(path: string, opts: RequestOptions): Promise<Response> {
  const url = new URL(`${API_URL}${path}`);
  for (const [k, v] of Object.entries(opts.query ?? {}))
    if (v !== undefined && v !== "") url.searchParams.set(k, String(v));

  const headers: Record<string, string> = { Accept: "application/json" };
  let body: BodyInit | null = null;
  if (opts.form) body = opts.form;
  else if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  }
  const tokens = opts.auth === false ? null : getTokens();
  if (tokens) headers["Authorization"] = `Bearer ${tokens.access_token}`;

  return fetch(url, {
    method: opts.method ?? (body ? "POST" : "GET"),
    headers,
    body,
  });
}

/** Called when the session cannot be refreshed; the app sends the user to /login. */
let onUnauthorized: (() => void) | null = null;
export function setUnauthorizedHandler(fn: (() => void) | null) {
  onUnauthorized = fn;
}

async function raw(path: string, opts: RequestOptions = {}): Promise<Response> {
  let res = await send(path, opts);
  if (res.status === 401 && opts.auth !== false && getTokens()) {
    if (await refreshTokens()) res = await send(path, opts);
  }
  if (res.status === 401 && opts.auth !== false) {
    setTokens(null);
    onUnauthorized?.();
  }
  if (!res.ok) throw await toApiError(res);
  return res;
}

async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const res = await raw(path, opts);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

// -- types (mirror src/**/models on the backend) --------------------------------

export type DocumentStatus =
  "uploaded" | "queued" | "processing" | "extracted" | "failed" | "reviewed";

export type DocumentInfo = {
  id: string;
  doc_type: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  page_count: number;
  status: DocumentStatus;
  source: "dashboard" | "api";
  template_id: string | null;
  latest_extraction_id: string | null;
  error: { code: string; message: string } | null;
  created_at: string;
  updated_at: string;
};

export type UploadResponse = DocumentInfo & { is_duplicate: boolean };
export type DocumentList = {
  items: DocumentInfo[];
  next_cursor: string | null;
};
export type ExtractAccepted = {
  document_id: string;
  status: DocumentStatus;
  job_id: string;
  already_queued: boolean;
};

export type FieldValue = {
  value: unknown;
  confidence: number;
  source: "model" | "qr" | "checksum" | "derived" | "user";
  original: unknown;
};

export type ExtractionFields = {
  document_id: string;
  extraction_id: string;
  doc_type: string;
  status: "SUCCESS" | "PARTIAL_SUCCESS" | "ERROR";
  message: string;
  warnings: { code: string; message: string }[];
  engine: string | null;
  model_version: string | null;
  extracted_at: string;
  fields: Record<string, FieldValue>;
  line_items: Record<string, FieldValue>[];
  result: Record<string, unknown>;
  revision: number;
  corrections: {
    at: string;
    by: string | null;
    changes: Record<string, unknown>[];
  }[];
};

export type Me = {
  user: { id: string; email: string; name: string; role: string };
  tenant: { id: string; name: string; status: string };
  plan: {
    name: string;
    display_name: string;
    monthly_requests: number | null;
    subscription_status: string | null;
    cancel_at_period_end: boolean;
  };
  usage: {
    period_start: string;
    period_end: string;
    requests_processed: number;
    requests_in_progress: number;
    requests_limit: number | null;
    requests_remaining: number | null;
    documents_processed: number;
    pages_processed: number;
  };
};

export type Template = {
  id: string;
  name: string;
  doc_type: string;
  description: string | null;
  is_default: boolean;
  fields: string[] | null;
  line_item_fields: string[] | null;
  labels: Record<string, string>;
  review_threshold: number;
  excluded_pans: string[];
};

export type ApiKey = {
  id: string;
  name: string;
  prefix: string;
  created_at: string;
  last_used_at: string | null;
};
export type ExportFormat = "json" | "csv" | "xlsx";

/** Per-type route prefix, as listed by GET /api/doc-types (path without "/api/"). */
export type DocTypePath = "invoices" | "bankdoc" | "payment-advices";

export type DocTypeInfo = {
  name: string;
  label: string;
  description: string;
  path: string;
  mime_types: string[];
  fields: string[];
  line_items_key: string;
  line_item_fields: string[];
};

/** "/api/bankdoc" -> "bankdoc" */
export const slugOf = (t: Pick<DocTypeInfo, "path">) =>
  t.path.replace(/^\/api\//, "") as DocTypePath;

export type LineItemChange =
  | { index: number; values: Record<string, unknown> }
  | { index: number; remove: true }
  | { values: Record<string, unknown> };

export type TemplateInput = {
  name: string;
  doc_type: string;
  description?: string | null;
  is_default?: boolean;
  excluded_pans?: string[];
  fields?: string[] | null;
  line_item_fields?: string[] | null;
  labels?: Record<string, string>;
  review_threshold?: number;
};

export type WebhookEvent = "extraction.completed" | "extraction.failed";
export type Webhook = {
  id: string;
  url: string;
  events: WebhookEvent[];
  description: string;
  active: boolean;
  secret_hint: string;
  created_at: string;
  updated_at: string;
};
export type WebhookDelivery = {
  id: string;
  endpoint_id: string;
  event_id: string;
  event_type: string;
  status: "pending" | "succeeded" | "failed";
  attempts: {
    at: string;
    status_code: number | null;
    error: string | null;
    duration_ms: number;
  }[];
  next_attempt_at: string | null;
  created_at: string;
  delivered_at: string | null;
};

export type Plan = {
  name: string;
  display_name: string;
  monthly_requests: number | null;
  purchasable: boolean;
  current: boolean;
};

export type UsageDay = {
  day: string;
  engine: string | null;
  doc_type: string | null;
  runs: number;
  pages: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
};
export type Usage = {
  current_period: Me["usage"];
  start: string;
  end: string;
  breakdown: UsageDay[];
};

// -- endpoints ----------------------------------------------------------------

export const api = {
  health: () =>
    request<{ status: string }>("/api/public/health", { auth: false }),

  auth: {
    async signup(body: {
      email: string;
      password: string;
      name: string;
      organization_name: string;
    }) {
      const tokens = await request<Tokens>("/api/auth/signup", {
        json: body,
        auth: false,
      });
      setTokens(tokens);
      return tokens;
    },
    async login(body: { email: string; password: string }) {
      const tokens = await request<Tokens>("/api/auth/login", {
        json: body,
        auth: false,
      });
      setTokens(tokens);
      return tokens;
    },
    async logout() {
      const tokens = getTokens();
      setTokens(null);
      if (tokens)
        await request<void>("/api/auth/logout", {
          json: { refresh_token: tokens.refresh_token },
          auth: false,
        }).catch(() => undefined);
    },
  },

  me: () => request<Me>("/api/me"),

  docTypes: () => request<{ items: DocTypeInfo[] }>("/api/doc-types"),

  documents: (type: DocTypePath = "invoices") => ({
    upload(file: File) {
      const form = new FormData();
      form.append("file", file);
      return request<UploadResponse>(`/api/${type}/upload`, { form });
    },
    list: (
      query: {
        cursor?: string;
        limit?: number;
        status?: DocumentStatus;
        created_from?: string;
        created_to?: string;
      } = {},
    ) => request<DocumentList>(`/api/${type}`, { query }),
    get: (id: string) => request<DocumentInfo>(`/api/${type}/${id}`),
    remove: (id: string) =>
      request<void>(`/api/${type}/${id}`, { method: "DELETE" }),
    extract: (id: string, templateId?: string) =>
      request<ExtractAccepted>(`/api/${type}/${id}/extract`, {
        json: templateId ? { template_id: templateId } : {},
      }),
    fields: (id: string) =>
      request<ExtractionFields>(`/api/${type}/${id}/fields`),
    correct: (
      id: string,
      body: {
        fields?: Record<string, unknown>;
        line_items?: LineItemChange[];
        revision: number;
      },
    ) =>
      request<ExtractionFields>(`/api/${type}/${id}/fields`, {
        method: "PATCH",
        json: body,
      }),
    async export(
      id: string,
      format: ExportFormat,
    ): Promise<{ blob: Blob; filename: string }> {
      const res = await raw(`/api/${type}/${id}/export`, { query: { format } });
      const disposition = res.headers.get("Content-Disposition") ?? "";
      const filename =
        /filename="?([^";]+)"?/.exec(disposition)?.[1] ?? `${id}.${format}`;
      return { blob: await res.blob(), filename };
    },
  }),

  templates: {
    list: (docType?: string) =>
      request<{ items: Template[] }>("/api/templates", {
        query: { doc_type: docType },
      }),
    get: (id: string) => request<Template>(`/api/templates/${id}`),
    create: (body: TemplateInput) =>
      request<Template>("/api/templates", { json: body }),
    update: (id: string, body: Partial<Omit<TemplateInput, "doc_type">>) =>
      request<Template>(`/api/templates/${id}`, {
        method: "PATCH",
        json: body,
      }),
    remove: (id: string) =>
      request<void>(`/api/templates/${id}`, { method: "DELETE" }),
  },

  apiKeys: {
    list: () => request<{ items: ApiKey[] }>("/api/api-keys"),
    create: (name: string) =>
      request<ApiKey & { key: string }>("/api/api-keys", { json: { name } }),
    revoke: (id: string) =>
      request<void>(`/api/api-keys/${id}`, { method: "DELETE" }),
  },

  webhooks: {
    list: () => request<{ items: Webhook[] }>("/api/webhooks"),
    events: () => request<WebhookEvent[]>("/api/webhooks/events"),
    create: (body: {
      url: string;
      events: WebhookEvent[];
      description?: string;
    }) =>
      request<Webhook & { secret: string }>("/api/webhooks", { json: body }),
    update: (
      id: string,
      body: {
        url?: string;
        events?: WebhookEvent[];
        description?: string;
        active?: boolean;
      },
    ) =>
      request<Webhook>(`/api/webhooks/${id}`, { method: "PATCH", json: body }),
    remove: (id: string) =>
      request<void>(`/api/webhooks/${id}`, { method: "DELETE" }),
    rotateSecret: (id: string) =>
      request<Webhook & { secret: string }>(
        `/api/webhooks/${id}/rotate-secret`,
        {
          method: "POST",
        },
      ),
    test: (id: string) =>
      request<WebhookDelivery>(`/api/webhooks/${id}/test`, { method: "POST" }),
    deliveries: (id: string) =>
      request<{ items: WebhookDelivery[] }>(`/api/webhooks/${id}/deliveries`),
  },

  billing: {
    plans: () => request<{ items: Plan[] }>("/api/billing/plans"),
    checkout: (plan: string) =>
      request<{ url: string }>("/api/billing/checkout", { json: { plan } }),
    portal: () =>
      request<{ url: string }>("/api/billing/portal", { method: "POST" }),
  },

  usage: (query: { start?: string; end?: string } = {}) =>
    request<Usage>("/api/usage", { query }),
};

// -- extraction flow ------------------------------------------------------------

const DONE: DocumentStatus[] = ["extracted", "reviewed", "failed"];
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/**
 * Upload a file, start an extraction and wait for the worker to finish.
 * Returns the document and, unless it failed, its extracted fields.
 */
export async function uploadAndExtract(
  file: File,
  opts: {
    type?: DocTypePath;
    templateId?: string;
    onStatus?: (s: DocumentStatus) => void;
    timeoutMs?: number;
  } = {},
): Promise<{ document: DocumentInfo; fields: ExtractionFields | null }> {
  const docs = api.documents(opts.type);
  const uploaded = await docs.upload(file);
  opts.onStatus?.(uploaded.status);

  // A duplicate upload that is already extracted needs no new (billable) run.
  let document: DocumentInfo = uploaded;
  if (!(
    uploaded.is_duplicate &&
    (uploaded.status === "extracted" || uploaded.status === "reviewed")
  )) {
    const accepted = await docs.extract(uploaded.id, opts.templateId);
    opts.onStatus?.(accepted.status);
    const deadline = Date.now() + (opts.timeoutMs ?? 5 * 60_000);
    let delay = 1000;
    for (;;) {
      document = await docs.get(uploaded.id);
      opts.onStatus?.(document.status);
      if (DONE.includes(document.status)) break;
      if (Date.now() > deadline)
        throw new ApiError(
          408,
          "timeout",
          "Extraction is taking longer than expected. Check back later.",
        );
      await sleep(delay);
      delay = Math.min(delay * 1.5, 4000);
    }
  }
  if (document.status === "failed") return { document, fields: null };
  return { document, fields: await docs.fields(uploaded.id) };
}

export function saveBlob(blob: Blob, filename: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
}
