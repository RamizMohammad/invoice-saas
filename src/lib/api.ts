/**
 * Client for the Bear Docs accounts app (src/accounts, see ../../README.md).
 *
 * - One base URL, from VITE_API_URL (default http://localhost:8001, the accounts app).
 *   The dashboard uses /api/*; customers integrate with the same routes under /v1
 *   using an API key (see the Developers page).
 * - Dashboard auth: `Authorization: Bearer <access_token>`. On a 401 the client
 *   rotates the refresh token once (/api/auth/refresh) and retries the request.
 * - Every backend error is `{"error": {"code", "message", "details"?, "request_id"?}}`
 *   and is raised as an ApiError.
 */

export const API_URL = (
  (import.meta.env["VITE_API_URL"] as string | undefined) ||
  "http://localhost:8001"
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

const TOKENS_KEY = "beardocs.tokens";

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

// -- types (mirror src/accounts/models and src/extraction/models/public.py) ------

export type ExtractionStatus =
  "pending" | "queued" | "processing" | "completed" | "failed";

export type FieldSource = "model" | "qr" | "checksum" | "derived" | "user";

export type FieldValue = {
  value: unknown;
  confidence: number;
  source: FieldSource;
  original?: unknown;
};

export type ExtractionResult = {
  extraction_id: string;
  status: "SUCCESS" | "PARTIAL_SUCCESS";
  engine: string | null;
  model_version: string | null;
  extracted_at: string;
  reviewed: boolean;
  revision: number;
  warnings: { code: string; message: string }[];
  fields: Record<string, FieldValue>;
  line_items: Record<string, FieldValue>[];
};

export type Extraction = {
  id: string;
  object: "extraction";
  doc_type: string;
  status: ExtractionStatus;
  file: {
    filename: string;
    content_type: string;
    size_bytes: number;
    page_count: number;
  };
  created_at: string;
  updated_at: string;
  result: ExtractionResult | null;
  error: { code: string; message: string } | null;
};

export type ExtractionList = {
  items: Extraction[];
  next_cursor: string | null;
};

export type LineItemChange =
  | { index: number; values: Record<string, unknown> }
  | { index: number; remove: true }
  | { values: Record<string, unknown> };

export type CorrectionBody = {
  fields?: Record<string, unknown>;
  line_items?: LineItemChange[];
  revision: number;
};

export type Role = "owner" | "admin" | "member";

export type User = {
  id: string;
  email: string;
  name: string;
  role: Role;
  created_at: string;
  last_login_at: string | null;
};

export type Me = {
  user: User;
  account: { id: string; name: string; status: string; plan: string };
};

export type ApiKey = {
  id: string;
  name: string;
  prefix: string;
  created_at: string;
  last_used_at: string | null;
};

export type DocTypeInfo = {
  name: string;
  label: string;
  description: string;
  mime_types: string[];
  fields: string[];
  line_items_key: string;
  line_item_fields: string[];
};

export type Usage = {
  plan: string;
  period_start: string;
  period_end: string;
  documents_used: number;
  documents_limit: number | null;
  documents_remaining: number | null;
  pages_used: number;
};

export type ExportFormat = "json" | "csv" | "xlsx";

export type BillingPlan = {
  name: string;
  monthly_documents: number | null;
  purchasable: boolean;
};

export type Billing = {
  enabled: boolean;
  key_id: string | null;
  plan: string;
  subscription_status: string | null;
  subscription_plan: string | null;
  renews_at: string | null;
  plans: BillingPlan[];
};

export type SubscriptionCheckout = {
  subscription_id: string;
  key_id: string;
  plan: string;
  short_url: string | null;
};

/** What Razorpay Checkout hands to its success handler. */
export type RazorpayPayment = {
  razorpay_payment_id: string;
  razorpay_subscription_id: string;
  razorpay_signature: string;
};

// -- endpoints ----------------------------------------------------------------

export const api = {
  health: () => request<{ status: string }>("/health", { auth: false }),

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
    async login(email: string, password: string) {
      const tokens = await request<Tokens>("/api/auth/login", {
        json: { email, password },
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

  members: {
    list: () => request<{ items: User[] }>("/api/members"),
    add: (body: {
      email: string;
      name: string;
      password: string;
      role: "admin" | "member";
    }) => request<User>("/api/members", { json: body }),
    setRole: (id: string, role: "admin" | "member") =>
      request<User>(`/api/members/${id}`, { method: "PATCH", json: { role } }),
    remove: (id: string) =>
      request<void>(`/api/members/${id}`, { method: "DELETE" }),
  },

  apiKeys: {
    list: () => request<{ items: ApiKey[] }>("/api/api-keys"),
    create: (name: string) =>
      request<ApiKey & { key: string }>("/api/api-keys", { json: { name } }),
    revoke: (id: string) =>
      request<void>(`/api/api-keys/${id}`, { method: "DELETE" }),
  },

  docTypes: () => request<{ items: DocTypeInfo[] }>("/api/doc-types"),

  usage: () => request<Usage>("/api/usage"),

  billing: {
    get: () => request<Billing>("/api/billing"),
    subscribe: (plan: string) =>
      request<SubscriptionCheckout>("/api/billing/subscription", {
        json: { plan },
      }),
    verify: (payment: RazorpayPayment) =>
      request<Billing>("/api/billing/verify", { json: payment }),
    cancel: () => request<Billing>("/api/billing/cancel", { method: "POST" }),
  },

  extractions: {
    /** `products`: optional JSON array of {product_id, ...} to match line items against. */
    upload(file: File, docType = "invoice", products?: string) {
      const form = new FormData();
      form.append("file", file);
      form.append("doc_type", docType);
      if (products?.trim()) form.append("products", products);
      return request<Extraction>("/api/extractions", { form });
    },
    list: (
      query: {
        cursor?: string | undefined;
        limit?: number | undefined;
        doc_type?: string | undefined;
      } = {},
    ) => request<ExtractionList>("/api/extractions", { query }),
    get: (id: string) => request<Extraction>(`/api/extractions/${id}`),
    correct: (id: string, body: CorrectionBody) =>
      request<Extraction>(`/api/extractions/${id}/fields`, {
        method: "PATCH",
        json: body,
      }),
    remove: (id: string) =>
      request<void>(`/api/extractions/${id}`, { method: "DELETE" }),
    async export(
      id: string,
      format: ExportFormat,
    ): Promise<{ blob: Blob; filename: string }> {
      const res = await raw(`/api/extractions/${id}/export`, {
        query: { format },
      });
      const disposition = res.headers.get("Content-Disposition") ?? "";
      const filename =
        /filename="?([^";]+)"?/.exec(disposition)?.[1] ?? `${id}.${format}`;
      return { blob: await res.blob(), filename };
    },
  },
};

// -- extraction flow ------------------------------------------------------------

export const isDone = (s: ExtractionStatus) =>
  s === "completed" || s === "failed";
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/**
 * Upload a file and wait for the worker to finish it. The upload starts the
 * extraction; a file uploaded before comes back as the existing extraction.
 */
export async function uploadAndWait(
  file: File,
  opts: {
    docType?: string;
    onStatus?: (s: ExtractionStatus) => void;
    timeoutMs?: number;
  } = {},
): Promise<Extraction> {
  let extraction = await api.extractions.upload(file, opts.docType);
  opts.onStatus?.(extraction.status);
  const deadline = Date.now() + (opts.timeoutMs ?? 5 * 60_000);
  let delay = 800;
  while (!isDone(extraction.status)) {
    if (Date.now() > deadline)
      throw new ApiError(
        408,
        "timeout",
        "This one is taking a while. It will show up in Documents when it is done.",
      );
    await sleep(delay);
    delay = Math.min(delay * 1.4, 4000);
    extraction = await api.extractions.get(extraction.id);
    opts.onStatus?.(extraction.status);
  }
  return extraction;
}

export function saveBlob(blob: Blob, filename: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
}
