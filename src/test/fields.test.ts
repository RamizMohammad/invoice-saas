import { describe, expect, it } from "vitest";
import {
  doubtsByField,
  gstinInfo,
  groupChecks,
  pretty,
  seconds,
  valueNote,
} from "@/lib/fields";

describe("pretty", () => {
  it("formats dates, money and rates for reading", () => {
    expect(pretty("invoice.invoice_date", "2026-12-04")).toBe("4 Dec 2026");
    expect(pretty("invoice.invoice_total", 11800)).toBe("₹11,800.00");
    expect(pretty("amount", 1234567.5)).toBe("₹12,34,567.50");
    expect(pretty("gst.cgst_rate", 9)).toBe("9%");
    expect(pretty("quantity", 1200)).toBe("1,200");
  });
  it("leaves odd values as they are", () => {
    expect(pretty("invoice.invoice_date", "04/12/2026")).toBe("04/12/2026");
    expect(pretty("supplier.name", null)).toBe("");
    expect(pretty("is_e_invoice", true)).toBe("Yes");
  });
});

describe("gstinInfo", () => {
  it("reads the state and PAN from a GSTIN", () => {
    expect(gstinInfo("27AABCU9603R1ZM")).toEqual({
      state: "Maharashtra",
      pan: "AABCU9603R",
    });
    expect(valueNote("supplier.gstin", "29AABCU9603R1ZJ")).toBe(
      "Karnataka · PAN AABCU9603R",
    );
  });
  it("ignores values that aren't GSTINs", () => {
    expect(gstinInfo("not a gstin")).toBeNull();
    expect(valueNote("supplier.name", "27AABCU9603R1ZM")).toBeNull();
  });
});

describe("checks", () => {
  const checks = [
    { code: "gstin_valid", passed: true, message: "a", fields: [] },
    { code: "gstin_valid", passed: true, message: "b", fields: [] },
    {
      code: "total_adds_up",
      passed: false,
      message: "Totals differ",
      fields: ["invoice.invoice_total"],
    },
  ];
  it("groups by kind, failed first", () => {
    const g = groupChecks(checks);
    expect(g.map((x) => x.code)).toEqual(["total_adds_up", "gstin_valid"]);
    expect(g[1]).toMatchObject({ passed: 2, failed: [] });
  });
  it("maps failed checks to the fields they doubt", () => {
    expect(doubtsByField(checks).get("invoice.invoice_total")).toEqual([
      "Totals differ",
    ]);
    expect(doubtsByField(undefined).size).toBe(0);
  });
});

it("formats durations", () => {
  expect(seconds(6.24)).toBe("6.2 s");
  expect(seconds(65)).toBe("1 min 5 s");
});
