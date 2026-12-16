import { afterEach, describe, expect, it, vi } from "vitest";

import {
  API_URL,
  ApiError,
  api,
  errorMessage,
  getTokens,
  isLimitReached,
  setTokens,
  uploadAndWait,
  type Extraction,
} from "@/lib/api";
import { needsReview } from "@/lib/fields";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
const tokens = (n: number) => ({
  access_token: `access-${n}`,
  refresh_token: `refresh-token-number-${n}`,
  token_type: "bearer",
  expires_in: 900,
});

const extraction = (
  status: Extraction["status"],
  confidence = 0.97,
): Extraction => ({
  id: "doc_1",
  object: "extraction",
  doc_type: "invoice",
  status,
  file: {
    filename: "bill.pdf",
    content_type: "application/pdf",
    size_bytes: 10,
    page_count: 1,
  },
  created_at: "2026-11-30T00:00:00Z",
  updated_at: "2026-11-30T00:00:00Z",
  result:
    status === "completed"
      ? {
          extraction_id: "ext_1",
          status: "SUCCESS",
          engine: "lightocr",
          model_version: "light-ocr+gemini",
          extracted_at: "2026-11-30T00:00:01Z",
          reviewed: false,
          revision: 0,
          warnings: [],
          fields: {
            "invoice.invoice_number": {
              value: "INV-1",
              confidence,
              source: "model",
            },
          },
          line_items: [],
        }
      : null,
  error: null,
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
  setTokens(null);
});

describe("api client", () => {
  it("defaults to the local accounts app", () => {
    expect(API_URL).toBe("http://localhost:8001");
  });

  it("raises the backend error envelope as ApiError", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      json(402, {
        error: {
          code: "usage_limit_reached",
          message: "Plan used up.",
          request_id: "r1",
        },
      }),
    );
    setTokens(tokens(1));
    const err = await api.extractions.get("doc_1").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({
      status: 402,
      code: "usage_limit_reached",
      message: "Plan used up.",
      requestId: "r1",
    });
    expect(errorMessage(err)).toBe("Plan used up.");
  });

  it("sends the bearer token, refreshes once on 401 and retries", async () => {
    setTokens(tokens(1));
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        json(401, { error: { code: "unauthorized", message: "expired" } }),
      )
      .mockResolvedValueOnce(json(200, tokens(2)))
      .mockResolvedValueOnce(json(200, { items: [], next_cursor: null }));

    const list = await api.extractions.list({ limit: 5, doc_type: "invoice" });

    expect(list.items).toEqual([]);
    const [first, refresh, retry] = fetchMock.mock.calls;
    expect(String(first?.[0])).toBe(
      `${API_URL}/api/extractions?limit=5&doc_type=invoice`,
    );
    expect(
      (first?.[1]?.headers as Record<string, string>)["Authorization"],
    ).toBe("Bearer access-1");
    expect(String(refresh?.[0])).toBe(`${API_URL}/api/auth/refresh`);
    expect(
      (retry?.[1]?.headers as Record<string, string>)["Authorization"],
    ).toBe("Bearer access-2");
    expect(getTokens()?.access_token).toBe("access-2");
  });

  it("uploads as multipart with the document type", async () => {
    setTokens(tokens(1));
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(json(202, extraction("queued")));
    await api.extractions.upload(
      new File(["%PDF"], "bill.pdf", { type: "application/pdf" }),
      "bank_statement",
    );
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(String(url)).toBe(`${API_URL}/api/extractions`);
    expect(init?.method).toBe("POST");
    const body = init?.body as FormData;
    expect(body.get("doc_type")).toBe("bank_statement");
    expect((body.get("file") as File).name).toBe("bill.pdf");
  });

  it("sends corrections with the revision", async () => {
    setTokens(tokens(1));
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(json(200, extraction("completed")));
    await api.extractions.correct("doc_1", {
      fields: { "invoice.invoice_number": "INV-2" },
      revision: 3,
    });
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(String(url)).toBe(`${API_URL}/api/extractions/doc_1/fields`);
    expect(init?.method).toBe("PATCH");
    expect(JSON.parse(String(init?.body))).toEqual({
      fields: { "invoice.invoice_number": "INV-2" },
      revision: 3,
    });
  });

  it("logs in, stores the tokens and logs out", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json(200, tokens(7)))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    await api.auth.login("a@b.in", "secret-password");
    expect(getTokens()?.access_token).toBe("access-7");
    await api.auth.logout();
    expect(getTokens()).toBeNull();
    expect(String(fetchMock.mock.calls[1]?.[0])).toBe(
      `${API_URL}/api/auth/logout`,
    );
  });

  it("polls an upload until it is done", async () => {
    vi.useFakeTimers();
    setTokens(tokens(1));
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json(202, extraction("queued")))
      .mockResolvedValueOnce(json(200, extraction("processing")))
      .mockResolvedValueOnce(json(200, extraction("completed")));
    const seen: string[] = [];
    const pending = uploadAndWait(new File(["x"], "bill.pdf"), {
      onStatus: (s) => seen.push(s),
    });
    await vi.runAllTimersAsync();
    const done = await pending;
    expect(done.status).toBe("completed");
    expect(seen).toEqual(["queued", "processing", "completed"]);
  });

  it("says when an upload was a file the account already had", async () => {
    setTokens(tokens(1));
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      json(200, extraction("completed")),
    );
    const flags: boolean[] = [];
    const done = await uploadAndWait(new File(["x"], "bill.pdf"), {
      onUploaded: (_, duplicate) => flags.push(duplicate),
    });
    expect(done.status).toBe("completed");
    expect(flags).toEqual([true]);
  });

  it("marks an invoice reviewed and fetches its original", async () => {
    setTokens(tokens(1));
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json(200, extraction("completed")))
      .mockResolvedValueOnce(
        new Response("%PDF", {
          status: 200,
          headers: { "Content-Type": "application/pdf" },
        }),
      );
    await api.extractions.review("doc_1");
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(String(url)).toBe(`${API_URL}/api/extractions/doc_1/review`);
    expect(init?.method).toBe("POST");
    const blob = await api.extractions.file("doc_1");
    expect(await blob.text()).toBe("%PDF");
    expect(String(fetchMock.mock.calls[1]?.[0])).toBe(
      `${API_URL}/api/extractions/doc_1/file`,
    );
  });

  it("flags extractions with low-confidence fields for review", () => {
    expect(needsReview(extraction("completed", 0.5))).toBe(true);
    expect(needsReview(extraction("completed", 0.95))).toBe(false);
    expect(needsReview(extraction("processing"))).toBe(false);
  });
});

describe("api client against the accounts spec", () => {
  it("reads FastAPI's validation shape", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      json(422, {
        detail: [
          {
            loc: ["body", "email"],
            msg: "not a valid email",
            type: "value_error",
          },
        ],
      }),
    );
    const err = await api.auth.login("x", "y").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(errorMessage(err)).toBe("email: not a valid email");
  });

  it("marks a bare 402 as the usage limit", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response("", { status: 402 }),
    );
    setTokens(tokens(1));
    const err = await api.extractions
      .upload(new File(["x"], "a.pdf"))
      .catch((e: unknown) => e);
    expect(isLimitReached(err)).toBe(true);
    expect((err as ApiError).code).toBe("usage_limit_reached");
  });

  it("refreshes an access token that is about to expire before sending", async () => {
    setTokens({ ...tokens(1), expires_at: Date.now() + 5_000 });
    const fetch = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json(200, tokens(2)))
      .mockResolvedValueOnce(json(200, { items: [] }));
    await api.members.list();
    expect(String(fetch.mock.calls[0]?.[0])).toContain("/api/auth/refresh");
    const headers = fetch.mock.calls[1]?.[1]?.headers as Record<string, string>;
    expect(headers["Authorization"]).toBe("Bearer access-2");
    expect(getTokens()?.expires_at).toBeGreaterThan(Date.now() + 800_000);
  });

  it("accepts doc types as a list or a map", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      json(200, { invoice: { label: "Invoice", fields: ["gstin"] } }),
    );
    setTokens(tokens(1));
    const { items } = await api.docTypes();
    expect(items[0]?.name).toBe("invoice");
    expect(items[0]?.fields).toEqual(["gstin"]);
  });
});
