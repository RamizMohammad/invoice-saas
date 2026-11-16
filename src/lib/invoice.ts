export type FieldDef = { key: string; label: string; group: string };
export const FIELD_GROUPS: Record<string, FieldDef[]> = {
  Header: [{ key: "invoice_number", label: "Invoice Number", group: "Header" }, { key: "invoice_date", label: "Invoice Date", group: "Header" }, { key: "due_date", label: "Due Date", group: "Header" }],
  Vendor: [{ key: "vendor_name", label: "Vendor Name", group: "Vendor" }, { key: "tax_id", label: "GST / Tax ID", group: "Vendor" }],
  Customer: [{ key: "customer_name", label: "Bill To", group: "Customer" }],
  Amounts: [{ key: "subtotal", label: "Subtotal", group: "Amounts" }, { key: "tax", label: "Tax", group: "Amounts" }, { key: "total", label: "Total", group: "Amounts" }],
  "Line Items": [{ key: "line_items", label: "Line Items", group: "Line Items" }],
  Payment: [{ key: "bank_details", label: "Bank Details", group: "Payment" }],
};
export type Box = { x: number; y: number; w: number; h: number };
/** Simulated OCR result. Replace extractFields with a real backend call later. */
export const MOCK: Record<string, { value: string; confidence: number; box: Box }> = {
  vendor_name: { value: "Northwind Supplies Ltd.", confidence: 0.99, box: { x: 6, y: 4, w: 46, h: 8 } },
  tax_id: { value: "27AAACN1234F1Z5", confidence: 0.97, box: { x: 6, y: 12, w: 38, h: 4 } },
  invoice_number: { value: "INV-2026-0481", confidence: 0.99, box: { x: 62, y: 5, w: 32, h: 5 } },
  invoice_date: { value: "2026-11-02", confidence: 0.98, box: { x: 62, y: 11, w: 32, h: 4 } },
  due_date: { value: "2026-12-02", confidence: 0.96, box: { x: 62, y: 16, w: 32, h: 4 } },
  customer_name: { value: "Acme Finance Pvt. Ltd.", confidence: 0.95, box: { x: 6, y: 24, w: 44, h: 8 } },
  line_items: { value: "3 items · Paper A4, Toner, Courier", confidence: 0.93, box: { x: 6, y: 38, w: 88, h: 26 } },
  subtotal: { value: "₹42,300.00", confidence: 0.98, box: { x: 60, y: 68, w: 34, h: 4 } },
  tax: { value: "₹7,614.00", confidence: 0.97, box: { x: 60, y: 73, w: 34, h: 4 } },
  total: { value: "₹49,914.00", confidence: 0.99, box: { x: 60, y: 78, w: 34, h: 6 } },
  bank_details: { value: "HDFC · A/C ****4821 · IFSC HDFC0001234", confidence: 0.91, box: { x: 6, y: 88, w: 60, h: 6 } },
};
export async function extractFields(keys: string[]) {
  await new Promise((r) => setTimeout(r, 2200));
  return keys.map((k) => MOCK[k] ? { key: k, ...MOCK[k] } : { key: k, value: "Not found", confidence: 0.42, box: null });
}
