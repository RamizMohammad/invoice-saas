import { useEffect, useState } from "react";
import {
  Calculator,
  ChevronRight,
  Pencil,
  Plus,
  QrCode,
  ShieldCheck,
  Trash2,
  TriangleAlert,
} from "lucide-react";
import { toast } from "sonner";
import {
  errorMessage,
  type ExtractionResult,
  type FieldValue,
  type LineItemChange,
} from "@/lib/api";
import { Button } from "@/components/brand/ui";
import {
  coerce,
  display,
  doubtsByField,
  groupFields,
  humanize,
  pct,
  pretty,
  valueNote,
} from "@/lib/fields";
import { cn } from "@/lib/utils";

const SOURCE_LABEL: Record<FieldValue["source"], string> = {
  model: "Read from the page",
  qr: "From the QR code",
  checksum: "Corrected by check digit",
  derived: "Worked out from other values",
  user: "Edited",
};

/**
 * An input that saves on blur or Enter and goes back to the saved value when the
 * save fails (the backend rejected it) or on Escape.
 */
export function EditableValue({
  value,
  onSave,
  label,
  className,
  readOnly,
  path,
  focusId,
}: {
  value: unknown;
  onSave: (text: string) => Promise<void>;
  label: string;
  className?: string;
  readOnly?: boolean;
  /** The field's path: the value reads formatted ("4 Dec 2026", "₹11,800.00") until it is focused. */
  path?: string;
  /** What the page uses to find and focus this input; defaults to `path`. */
  focusId?: string;
}) {
  const saved = display(value);
  const [draft, setDraft] = useState(saved);
  const [busy, setBusy] = useState(false);
  const [focused, setFocused] = useState(false);
  useEffect(() => setDraft(saved), [saved]);
  const shown =
    path && !focused && draft === saved ? pretty(path, value) || draft : draft;

  const commit = async () => {
    if (draft === saved || busy) return;
    setBusy(true);
    try {
      await onSave(draft);
    } catch (e) {
      toast.error(`${label}: ${errorMessage(e)}`);
      setDraft(saved); // roll back to what the server has
    } finally {
      setBusy(false);
    }
  };

  return (
    <span className="relative block">
      <input
        value={shown}
        readOnly={readOnly || busy}
        aria-label={label}
        data-field={focusId ?? path}
        placeholder="Not found"
        onChange={(e) => setDraft(e.target.value)}
        onFocus={() => setFocused(true)}
        onBlur={() => {
          setFocused(false);
          void commit();
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter") e.currentTarget.blur();
          if (e.key === "Escape") {
            setDraft(saved);
          }
        }}
        className={cn(
          "peer w-full rounded-[4px] bg-transparent py-1 pl-2 pr-7 font-mono text-[13px] text-ink outline-none transition-[background-color,box-shadow] placeholder:font-sans placeholder:text-pencil/60 placeholder:italic group-hover:bg-sheet group-hover:ring-1 group-hover:ring-rule-strong focus:bg-sheet focus:ring-2 focus:ring-plum/40",
          busy && "opacity-60",
          className,
        )}
      />
      {!readOnly && (
        <Pencil
          aria-hidden
          className="pointer-events-none absolute right-2 top-1/2 h-3 w-3 -translate-y-1/2 text-pencil opacity-0 transition-opacity group-hover:opacity-100 peer-focus:opacity-0"
        />
      )}
    </span>
  );
}

type Correct = (body: {
  fields?: Record<string, unknown>;
  line_items?: LineItemChange[];
}) => Promise<void>;

/** How sure the read is, in words: the % sits in the tooltip. */
export function ReadState({
  field,
  threshold,
  doubted,
}: {
  field: FieldValue | undefined;
  threshold: number;
  doubted?: boolean;
}) {
  const present =
    field &&
    field.value !== null &&
    field.value !== undefined &&
    field.value !== "";
  if (!present)
    return (
      <span className="inline-flex h-5 items-center rounded-sm px-1.5 text-[11px] text-pencil/80 ring-1 ring-rule-strong ring-inset">
        Not found
      </span>
    );
  if (field.source === "user")
    return (
      <span className="inline-flex h-5 items-center gap-1 rounded-sm bg-plum-wash px-1.5 text-[11px] font-medium text-plum-deep">
        <Pencil className="h-2.5 w-2.5" /> Edited
      </span>
    );
  const low = doubted || field.confidence < threshold;
  return (
    <span
      title={`${pct(field.confidence)} confident · ${SOURCE_LABEL[field.source]}`}
      className={cn(
        "inline-flex h-5 items-center gap-1.5 rounded-sm px-1.5 text-[11px] font-medium",
        low ? "bg-highlight text-[#1a1220]" : "bg-tick-wash text-tick",
      )}
    >
      <span className="relative h-1 w-6 overflow-hidden rounded-full bg-current/20">
        <span
          className="absolute inset-y-0 left-0 rounded-full bg-current"
          style={{ width: `${Math.round(field.confidence * 100)}%` }}
        />
      </span>
      {low ? "Check" : "Clear"}
    </span>
  );
}

const SOURCE_ICON: Partial<Record<FieldValue["source"], typeof QrCode>> = {
  qr: QrCode,
  checksum: ShieldCheck,
  derived: Calculator,
};

/** Header fields grouped by section, each editable. `paths` should list every field of the type so missing ones can be filled in. */
export function FieldsEditor({
  data,
  paths,
  labels = {},
  threshold = 0.8,
  onCorrect,
  filter = "all",
}: {
  data: ExtractionResult;
  paths: string[];
  labels?: Record<string, string>;
  threshold?: number;
  onCorrect: Correct;
  filter?: "all" | "review";
}) {
  const doubts = doubtsByField(data.checks);
  const all = [...new Set([...paths, ...Object.keys(data.fields)])];
  const has = (p: string) => {
    const v = data.fields[p]?.value;
    return v !== null && v !== undefined && v !== "";
  };
  const shown =
    filter === "review"
      ? all.filter(
          (p) =>
            (has(p) && (data.fields[p]?.confidence ?? 0) < threshold) ||
            (doubts.has(p) && data.fields[p]?.source !== "user"),
        )
      : all;
  // In "All values", fields the invoice doesn't carry go to one folded list at the end.
  const read = filter === "all" ? shown.filter(has) : shown;
  const missing = filter === "all" ? shown.filter((p) => !has(p)) : [];
  if (!shown.length)
    return (
      <p className="rounded-2xl border border-dashed border-rule-strong px-5 py-6 text-sm text-pencil">
        Every value read above {pct(threshold)} confidence and passed its
        checks. Nothing to check.
      </p>
    );

  const row = (path: string, group: string) => {
    const f = data.fields[path];
    const label = labels[path] ?? humanize(path);
    const present = has(path);
    const doubt = f?.source !== "user" ? doubts.get(path) : undefined;
    const low = present && (f!.confidence < threshold || !!doubt);
    const was =
      f?.source === "user" && f.original
        ? display((f.original as { value?: unknown }).value) || "empty"
        : null;
    const note = present ? valueNote(path, f!.value) : null;
    const Icon = present ? SOURCE_ICON[f!.source] : undefined;
    return (
      <div
        key={path}
        className={cn(
          "group grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-0.5 px-5 py-2 transition-colors hover:bg-ledger/50 sm:grid-cols-[min(11rem,30%)_minmax(0,1fr)_auto]",
          low && "bg-highlight-wash/60",
          doubt && "shadow-[inset_3px_0_0_var(--color-stamp)]",
        )}
      >
        <dt
          className="col-span-2 flex items-center gap-1.5 truncate pt-1 text-[13px] text-pencil sm:col-span-1 sm:pt-0"
          title={path}
        >
          <span className="truncate">{label}</span>
          {Icon && (
            <span title={SOURCE_LABEL[f!.source]} className="shrink-0">
              <Icon
                className="h-3 w-3 text-tick"
                aria-label={SOURCE_LABEL[f!.source]}
              />
            </span>
          )}
        </dt>
        <dd className="relative -mx-2 min-w-0">
          <EditableValue
            value={f?.value ?? null}
            path={path}
            label={
              group === "Invoice" ? label : `${group} ${label.toLowerCase()}`
            }
            onSave={(text) =>
              onCorrect({ fields: { [path]: coerce(text, f?.value) } })
            }
          />
          {(was !== null || note) && (
            <p className="px-2 pb-0.5 text-[11.5px] text-pencil">
              {was !== null ? `Edited, was ${was}` : note}
            </p>
          )}
          {doubt?.map((m) => (
            <p
              key={m}
              className="flex gap-1.5 px-2 pb-0.5 text-[11.5px] leading-snug text-stamp"
            >
              <TriangleAlert className="mt-px h-3 w-3 shrink-0" />
              {m}
            </p>
          ))}
        </dd>
        <dd className="justify-self-end">
          <ReadState field={f} threshold={threshold} doubted={!!doubt} />
        </dd>
      </div>
    );
  };

  return (
    <div className="space-y-6">
      {groupFields(read).map(([group, ps]) => (
        <section key={group} className="sheet overflow-hidden rounded-2xl">
          <h3 className="flex items-baseline justify-between border-b border-rule bg-ledger/60 px-5 py-2.5 text-[13px] font-semibold text-ink">
            {group}
            <span className="tabular text-[11.5px] font-normal text-pencil">
              {ps.length}
            </span>
          </h3>
          <dl className="divide-y divide-rule">
            {ps.map((p) => row(p, group))}
          </dl>
        </section>
      ))}
      {missing.length > 0 && (
        <details className="group/missing sheet overflow-hidden rounded-2xl">
          <summary className="flex cursor-pointer list-none items-center gap-2 px-5 py-3 text-[13px] text-pencil hover:text-ink [&::-webkit-details-marker]:hidden">
            <ChevronRight className="h-3.5 w-3.5 transition-transform group-open/missing:rotate-90" />
            <span className="font-medium text-ink">Not on this invoice</span>
            <span className="tabular">{missing.length}</span>
            <span className="ml-auto text-[12px]">
              Fill any in by hand if the invoice has them
            </span>
          </summary>
          <dl className="divide-y divide-rule border-t border-rule">
            {missing.map((p) => row(p, "Invoice"))}
          </dl>
        </details>
      )}
    </div>
  );
}

const num = (v: unknown) =>
  typeof v === "number" && Number.isFinite(v) ? v : null;

/** Line items (or transactions, or settled lines) as an editable table with per-cell confidence. */
export function LineItemsTable({
  data,
  columns,
  labels = {},
  threshold = 0.8,
  onCorrect,
  title = "Line items",
}: {
  data: ExtractionResult;
  columns: string[];
  labels?: Record<string, string>;
  threshold?: number;
  onCorrect: Correct;
  title?: string;
}) {
  const allCols = columns.length
    ? columns
    : [...new Set(data.line_items.flatMap((r) => Object.keys(r)))];
  // The row number already shows in the first column, so a serial-number column only repeats it.
  const cols = allCols.filter(
    (c) => !/^(s(r|l|erial)?_?no|serial(_number)?|sno|line_no)$/i.test(c),
  );
  const [busy, setBusy] = useState(false);
  const doubts = doubtsByField(data.checks);
  const run = async (body: Parameters<Correct>[0]) => {
    setBusy(true);
    try {
      await onCorrect(body);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  // Totals for the footer: the amount column, and the same with each line's GST added.
  const amounts = data.line_items.map((r) => num(r["amount"]?.value));
  const hasAmounts = cols.includes("amount") && amounts.some((a) => a !== null);
  const sum = amounts.reduce<number>((n, a) => n + (a ?? 0), 0);
  const withTax = data.line_items.reduce((n, r) => {
    const a = num(r["amount"]?.value) ?? 0;
    const rate =
      (num(r["igst_rate"]?.value) ?? 0) ||
      (num(r["cgst_rate"]?.value) ?? 0) + (num(r["sgst_rate"]?.value) ?? 0);
    return n + a * (1 + rate / 100);
  }, 0);
  const total = num(data.fields["invoice.invoice_total"]?.value);
  const money = (n: number) => pretty("amount", n);
  const flagged = new Set(
    [...doubts.keys()]
      .filter((k) => k.startsWith("line_items."))
      .map((k) => Number(k.split(".")[1])),
  );

  return (
    <div>
      <div className="mb-3 flex items-end justify-between gap-2">
        <div>
          <h3 className="text-[15px] font-semibold">
            {title}{" "}
            <span className="tabular font-normal text-pencil">
              {data.line_items.length}
            </span>
          </h3>
          <p className="mt-0.5 text-[13px] text-pencil">
            Highlighted cells read below {pct(threshold)} confidence; a red edge
            marks a row whose maths doesn't add up. Hover a cell for its score.
          </p>
        </div>
        <Button
          variant="secondary"
          size="sm"
          disabled={busy}
          onClick={() => run({ line_items: [{ values: {} }] })}
        >
          <Plus /> Add row
        </Button>
      </div>
      {data.line_items.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-rule-strong px-5 py-6 text-sm text-pencil">
          No line items were read. Add rows by hand if the invoice has them.
        </p>
      ) : (
        <div className="sheet relative overflow-x-auto rounded-2xl">
          <table className="w-full min-w-max text-sm">
            <thead>
              <tr className="border-b border-rule bg-ledger/60 text-left">
                <th className="w-10 px-3 py-2.5 text-right text-[12px] font-medium text-pencil">
                  #
                </th>
                {cols.map((c) => (
                  <th
                    key={c}
                    className="whitespace-nowrap px-3 py-2.5 text-[12px] font-medium text-pencil"
                  >
                    {labels[c] ?? humanize(c)}
                  </th>
                ))}
                <th className="px-3 py-2">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {data.line_items.map((row, i) => (
                <tr
                  key={i}
                  className={cn(
                    "group border-b border-rule last:border-0",
                    flagged.has(i) &&
                      "shadow-[inset_3px_0_0_var(--color-stamp)]",
                  )}
                >
                  <td className="tabular px-3 py-2 text-right text-[13px] text-pencil">
                    {flagged.has(i) ? (
                      <TriangleAlert
                        className="ml-auto h-3.5 w-3.5 text-stamp"
                        aria-label="Doesn't add up"
                      />
                    ) : (
                      i + 1
                    )}
                  </td>
                  {cols.map((c) => {
                    const cell = row[c];
                    const doubt = doubts.get(`line_items.${i}.${c}`);
                    const low =
                      cell &&
                      cell.value !== null &&
                      (cell.confidence < threshold || !!doubt);
                    return (
                      <td
                        key={c}
                        className={cn(
                          "px-1.5 py-1 align-top",
                          low && "bg-highlight-wash",
                        )}
                        title={[
                          cell
                            ? `${pct(cell.confidence)} · ${SOURCE_LABEL[cell.source]}`
                            : null,
                          ...(doubt ?? []),
                        ]
                          .filter(Boolean)
                          .join("\n")}
                      >
                        <EditableValue
                          value={cell?.value ?? null}
                          path={c}
                          focusId={`line_items.${i}.${c}`}
                          label={`Row ${i + 1} ${humanize(c)}`}
                          className={cn(
                            "min-w-24",
                            c === "description" &&
                              "min-w-64 font-sans text-[13.5px]",
                          )}
                          onSave={(text) =>
                            onCorrect({
                              line_items: [
                                {
                                  index: i,
                                  values: { [c]: coerce(text, cell?.value) },
                                },
                              ],
                            })
                          }
                        />
                      </td>
                    );
                  })}
                  <td className="px-3 py-1.5">
                    <button
                      disabled={busy}
                      aria-label={`Remove row ${i + 1}`}
                      onClick={() =>
                        run({ line_items: [{ index: i, remove: true }] })
                      }
                      className="grid h-7 w-7 place-items-center rounded-md text-pencil opacity-0 transition hover:bg-stamp-wash hover:text-stamp focus-visible:opacity-100 group-hover:opacity-100 disabled:opacity-50"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {hasAmounts && (
            <div className="flex flex-wrap items-center justify-end gap-x-8 gap-y-1 border-t border-rule bg-ledger/60 px-5 py-3 text-[13px]">
              <span className="text-pencil">
                Line amounts{" "}
                <span className="tabular ml-1.5 font-mono text-ink">
                  {money(sum)}
                </span>
              </span>
              {withTax !== sum && (
                <span className="text-pencil">
                  With GST{" "}
                  <span className="tabular ml-1.5 font-mono text-ink">
                    {money(withTax)}
                  </span>
                </span>
              )}
              {total !== null && (
                <span className="text-pencil">
                  Invoice total{" "}
                  <span className="tabular ml-1.5 font-mono font-medium text-ink">
                    {money(total)}
                  </span>
                </span>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
