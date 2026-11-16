import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { API_URL, api, setTokens, slugOf } from "@/lib/api";
import { coerce, groupFields, humanize } from "@/lib/fields";

const ok = (body: unknown, status = 200) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

let fetchMock: ReturnType<typeof vi.spyOn>;
const lastCall = () => {
  const [url, init] = fetchMock.mock.calls.at(-1) as [URL, RequestInit];
  return {
    url: String(url),
    method: init.method,
    body: init.body ? JSON.parse(String(init.body)) : undefined,
  };
};

beforeEach(() => {
  setTokens({
    access_token: "a",
    refresh_token: "refresh-token-for-tests-123",
    token_type: "bearer",
    expires_in: 900,
  });
  fetchMock = vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async () => ok({}));
});
afterEach(() => {
  vi.restoreAllMocks();
  setTokens(null);
});

describe("endpoint wiring", () => {
  it("lists documents of a type with cursor and status", async () => {
    fetchMock.mockResolvedValue(ok({ items: [], next_cursor: null }));
    await api
      .documents("bankdoc")
      .list({ cursor: "c1", status: "failed", limit: 25 });
    expect(lastCall().url).toBe(
      `${API_URL}/api/bankdoc?cursor=c1&status=failed&limit=25`,
    );
    expect(lastCall().method).toBe("GET");
  });

  it("sends line item corrections with the revision", async () => {
    await api.documents("payment-advices").correct("doc_1", {
      line_items: [
        { index: 0, values: { amount_paid: 10 } },
        { index: 2, remove: true },
      ],
      revision: 3,
    });
    expect(lastCall()).toEqual({
      url: `${API_URL}/api/payment-advices/doc_1/fields`,
      method: "PATCH",
      body: {
        line_items: [
          { index: 0, values: { amount_paid: 10 } },
          { index: 2, remove: true },
        ],
        revision: 3,
      },
    });
  });

  it("extracts with a template id", async () => {
    await api.documents().extract("doc_9", "tpl_1");
    expect(lastCall()).toMatchObject({
      url: `${API_URL}/api/invoices/doc_9/extract`,
      method: "POST",
      body: { template_id: "tpl_1" },
    });
  });

  it("updates and deletes templates", async () => {
    await api.templates.update("tpl_1", { is_default: true });
    expect(lastCall()).toMatchObject({
      url: `${API_URL}/api/templates/tpl_1`,
      method: "PATCH",
      body: { is_default: true },
    });
    fetchMock.mockResolvedValue(ok(null, 204));
    await api.templates.remove("tpl_1");
    expect(lastCall()).toMatchObject({
      url: `${API_URL}/api/templates/tpl_1`,
      method: "DELETE",
    });
  });

  it("filters templates by document type", async () => {
    fetchMock.mockResolvedValue(ok({ items: [] }));
    await api.templates.list("bank_statement");
    expect(lastCall().url).toBe(
      `${API_URL}/api/templates?doc_type=bank_statement`,
    );
  });

  it("wires webhook actions", async () => {
    await api.webhooks.create({
      url: "https://x.test/h",
      events: ["extraction.failed"],
    });
    expect(lastCall()).toMatchObject({
      url: `${API_URL}/api/webhooks`,
      method: "POST",
      body: { url: "https://x.test/h", events: ["extraction.failed"] },
    });
    await api.webhooks.rotateSecret("whe_1");
    expect(lastCall()).toMatchObject({
      url: `${API_URL}/api/webhooks/whe_1/rotate-secret`,
      method: "POST",
    });
    await api.webhooks.test("whe_1");
    expect(lastCall()).toMatchObject({
      url: `${API_URL}/api/webhooks/whe_1/test`,
      method: "POST",
    });
    await api.webhooks.update("whe_1", { active: false });
    expect(lastCall()).toMatchObject({
      method: "PATCH",
      body: { active: false },
    });
    await api.webhooks.deliveries("whe_1");
    expect(lastCall()).toMatchObject({
      url: `${API_URL}/api/webhooks/whe_1/deliveries`,
      method: "GET",
    });
  });

  it("wires billing and usage", async () => {
    await api.billing.checkout("starter");
    expect(lastCall()).toMatchObject({
      url: `${API_URL}/api/billing/checkout`,
      method: "POST",
      body: { plan: "starter" },
    });
    await api.billing.portal();
    expect(lastCall()).toMatchObject({
      url: `${API_URL}/api/billing/portal`,
      method: "POST",
    });
    await api.usage({
      start: "2026-11-01T00:00:00Z",
      end: "2026-11-16T00:00:00Z",
    });
    expect(lastCall().url).toBe(
      `${API_URL}/api/usage?start=2026-11-01T00%3A00%3A00Z&end=2026-11-16T00%3A00%3A00Z`,
    );
  });
});

describe("field helpers", () => {
  it("maps doc-type paths to route slugs", () => {
    expect(slugOf({ path: "/api/payment-advices" })).toBe("payment-advices");
  });

  it("coerces typed text by the previous value's type", () => {
    expect(coerce("1,180.50", 1000)).toBe(1180.5);
    expect(coerce("abc", 1000)).toBe("abc"); // the backend answers 422 and the UI rolls back
    expect(coerce("yes", false)).toBe(true);
    expect(coerce("  ", "x")).toBeNull();
    expect(coerce("INV-1", null)).toBe("INV-1");
  });

  it("humanizes and groups field paths", () => {
    expect(humanize("account.ifsc")).toBe("IFSC");
    expect(humanize("invoice.invoice_number")).toBe("Invoice number");
    expect(groupFields(["gstin", "supplier.name", "supplier.pan"])).toEqual([
      ["General", ["gstin"]],
      ["Supplier", ["supplier.name", "supplier.pan"]],
    ]);
  });
});
