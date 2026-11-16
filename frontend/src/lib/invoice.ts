export type FieldDef = { key: string; label: string; group: string };
/**
 * Fields the user can pick, keyed by the backend's field path
 * (GET /api/invoices/{id}/fields -> `fields["invoice.invoice_number"]`, see
 * src/invoice/extraction/models.py). `line_items` is the separate line item table.
 */
export const FIELD_GROUPS: Record<string, FieldDef[]> = {
  Header: [{ key: "invoice.invoice_number", label: "Invoice Number", group: "Header" }, { key: "invoice.invoice_date", label: "Invoice Date", group: "Header" }, { key: "po_number", label: "PO Number", group: "Header" }, { key: "irn", label: "IRN (e-invoice)", group: "Header" }],
  Supplier: [{ key: "supplier.name", label: "Vendor Name", group: "Supplier" }, { key: "gstin", label: "GST / Tax ID", group: "Supplier" }, { key: "supplier.address", label: "Vendor Address", group: "Supplier" }],
  Customer: [{ key: "buyer.name", label: "Bill To", group: "Customer" }, { key: "buyer.gstin", label: "Buyer GSTIN", group: "Customer" }],
  Amounts: [{ key: "invoice.invoice_total", label: "Total", group: "Amounts" }, { key: "invoice.additional_charges.freight_charge", label: "Freight", group: "Amounts" }],
  "Line Items": [{ key: "line_items", label: "Line Items", group: "Line Items" }],
  Transport: [{ key: "invoice.transport_details.transporter_name", label: "Transporter", group: "Transport" }, { key: "invoice.transport_details.vehicle_number", label: "Vehicle Number", group: "Transport" }],
};
export type Box = { x: number; y: number; w: number; h: number };
/** Sample values for the landing page demo animation only; real results come from the API (src/lib/api.ts). */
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
