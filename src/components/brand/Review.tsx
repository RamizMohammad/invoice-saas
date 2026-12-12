import { useEffect, useState } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import {
  errorMessage,
  type ExtractionResult,
  type FieldValue,
  type LineItemChange,
} from "@/lib/api";
import { Button, Confidence } from "@/components/brand/ui";
import { coerce, display, groupFields, humanize, pct } from "@/lib/fields";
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
}: {
  value: unknown;
  onSave: (text: string) => Promise<void>;
  label: string;
  className?: string;
  readOnly?: boolean;
}) {
  const saved = display(value);
  const [draft, setDraft] = useState(saved);
  const [busy, setBusy] = useState(false);
  useEffect(() => setDraft(saved), [saved]);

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
        value={draft}
        readOnly={readOnly || busy}
        aria-label={label}
        placeholder="Not found"
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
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
  const all = [...new Set([...paths, ...Object.keys(data.fields)])];
  const shown =
    filter === "review"
      ? all.filter((p) => (data.fields[p]?.confidence ?? 0) < threshold)
      : all;
  if (!shown.length)
    return (
      <p className="rounded-[10px] border border-dashed border-rule-strong px-5 py-6 text-sm text-pencil">
        Every value read above {pct(threshold)} confidence. Nothing to check.
      </p>
    );
  return (
    <div className="space-y-6">
      {groupFields(shown).map(([group, ps]) => (
        <section key={group} className="sheet overflow-hidden rounded-[10px]">
          <h3 className="border-b border-rule bg-ledger/60 px-5 py-2.5 text-[13px] font-semibold text-ink">
            {group}
          </h3>
          <dl className="divide-y divide-rule">
            {ps.map((path) => {
              const f = data.fields[path];
              const label = labels[path] ?? humanize(path);
              const present =
                f &&
                f.value !== null &&
                f.value !== undefined &&
                f.value !== "";
              const low = present && f.confidence < threshold;
              const was =
                f?.source === "user" && f.original
                  ? display((f.original as { value?: unknown }).value) ||
                    "empty"
                  : null;
              return (
                <div
                  key={path}
                  className={cn(
                    "group grid grid-cols-[minmax(0,1fr)_auto] items-center transition-colors hover:bg-ledger/50 gap-x-3 gap-y-0.5 px-5 py-2 sm:grid-cols-[11rem_minmax(0,1fr)_auto]",
                    low && "bg-highlight-wash/60",
                  )}
                >
                  <dt
                    className="col-span-2 truncate pt-1 text-[13px] text-pencil sm:col-span-1 sm:pt-0"
                    title={path}
                  >
                    {label}
                  </dt>
                  <dd className="relative -mx-2 min-w-0">
                    <EditableValue
                      value={f?.value ?? null}
                      label={
                        group === "Invoice"
                          ? label
                          : `${group} ${label.toLowerCase()}`
                      }
                      onSave={(text) =>
                        onCorrect({
                          fields: { [path]: coerce(text, f?.value) },
                        })
                      }
                    />
                    {(was !== null || (present && f.source !== "model")) && (
                      <p className="px-2 pb-0.5 text-[11.5px] text-pencil">
                        {was !== null
                          ? `Edited, was ${was}`
                          : SOURCE_LABEL[f!.source]}
                      </p>
                    )}
                  </dd>
                  <dd
                    className="justify-self-end"
                    title={present ? SOURCE_LABEL[f.source] : undefined}
                  >
                    {present ? (
                      f.source === "user" ? (
                        <span className="inline-flex h-5 items-center rounded-sm bg-plum-wash px-1.5 text-[11px] font-medium text-plum-deep">
                          Edited
                        </span>
                      ) : (
                        <Confidence
                          value={f.confidence}
                          threshold={threshold}
                        />
                      )
                    ) : (
                      <span className="text-[11px] text-pencil/70">
                        Not found
                      </span>
                    )}
                  </dd>
                </div>
              );
            })}
          </dl>
        </section>
      ))}
    </div>
  );
}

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
  const cols = columns.length
    ? columns
    : [...new Set(data.line_items.flatMap((r) => Object.keys(r)))];
  const [busy, setBusy] = useState(false);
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
            Highlighted cells read below {pct(threshold)} confidence. Hover a
            cell for its score.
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
        <p className="rounded-[10px] border border-dashed border-rule-strong px-5 py-6 text-sm text-pencil">
          No line items were read. Add rows by hand if the invoice has them.
        </p>
      ) : (
        <div className="sheet relative overflow-x-auto rounded-[10px]">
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
                  className="group border-b border-rule last:border-0"
                >
                  <td className="tabular px-3 py-2 text-right text-[13px] text-pencil">
                    {i + 1}
                  </td>
                  {cols.map((c) => {
                    const cell = row[c];
                    const low =
                      cell &&
                      cell.value !== null &&
                      cell.confidence < threshold;
                    return (
                      <td
                        key={c}
                        className={cn(
                          "px-1.5 py-1 align-top",
                          low && "bg-highlight-wash",
                        )}
                        title={
                          cell
                            ? `${pct(cell.confidence)} · ${SOURCE_LABEL[cell.source]}`
                            : undefined
                        }
                      >
                        <EditableValue
                          value={cell?.value ?? null}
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
        </div>
      )}
    </div>
  );
}
