import { afterEach, describe, expect, it, vi } from "vitest";

import {
  API_URL,
  ApiError,
  api,
  errorMessage,
  getTokens,
  setTokens,
} from "@/lib/api";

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

afterEach(() => {
  vi.restoreAllMocks();
  setTokens(null);
});

describe("api client", () => {
  it("defaults to the local backend", () => {
    expect(API_URL).toBe("http://localhost:8000");
  });

  it("raises the backend error envelope as ApiError", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      json(404, {
        error: {
          code: "not_found",
          message: "Invoice not found.",
          request_id: "r1",
        },
      }),
    );
    setTokens(tokens(1));

    const err = await api
      .documents()
      .get("doc_1")
      .catch((e: unknown) => e);

    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({
      status: 404,
      code: "not_found",
      message: "Invoice not found.",
      requestId: "r1",
    });
  });

  it("sends the bearer token, refreshes once on 401 and retries", async () => {
    setTokens(tokens(1));
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        json(401, {
          error: { code: "unauthorized", message: "Token expired." },
        }),
      )
      .mockResolvedValueOnce(json(200, tokens(2)))
      .mockResolvedValueOnce(json(200, { items: [], next_cursor: null }));

    const list = await api.documents().list();

    expect(list.items).toEqual([]);
    const calls = fetchMock.mock.calls.map(([url, init]) => [
      String(url),
      (init?.headers as Record<string, string> | undefined)?.["Authorization"],
    ]);
    expect(calls).toEqual([
      [`${API_URL}/api/invoices`, "Bearer access-1"],
      [`${API_URL}/api/auth/refresh`, undefined],
      [`${API_URL}/api/invoices`, "Bearer access-2"],
    ]);
    expect(getTokens()?.refresh_token).toBe("refresh-token-number-2");
  });

  it("clears the session when the refresh token is rejected", async () => {
    setTokens(tokens(1));
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        json(401, {
          error: { code: "unauthorized", message: "Token expired." },
        }),
      )
      .mockResolvedValueOnce(
        json(401, {
          error: { code: "unauthorized", message: "Refresh token revoked." },
        }),
      );

    await expect(api.me()).rejects.toMatchObject({ status: 401 });
    expect(getTokens()).toBeNull();
  });

  it("formats validation details readably", () => {
    const err = new ApiError(
      422,
      "validation_error",
      "The request failed validation.",
      [{ loc: ["body", "email"], msg: "value is not a valid email address" }],
    );
    expect(errorMessage(err)).toBe("email: value is not a valid email address");
  });
});
