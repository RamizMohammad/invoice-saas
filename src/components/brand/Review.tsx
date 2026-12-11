import { useEffect, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import {
  errorMessage,
  type ExtractionResult,
  type FieldValue,
  type LineItemChange,
} from "@/lib/api";
import {
  coerce,
  confidenceClass,
  display,
  groupFields,
  humanize,
  pct,
} from "@/lib/fields";
import { cn } from "@/lib/utils";

const SOURCE_LABEL: Record<FieldValue["source"], string> = {
  model: "model",
  qr: "QR",
  checksum: "checksum fix",
  derived: "derived",
  user: "edited",
};

export function ConfidencePill({
  field,
  threshold,
}: {
  field: FieldValue | undefined;
  threshold?: number;
}) {
  const c =
    field && field.value !== null && field.value !== undefined
      ? field.confidence
      : 0;
  return (
    <span
      className={cn(
        "shrink-0 rounded-full px-2 py-0.5 font-mono text-xs",
        confidenceClass(c, threshold),
      )}
      title="Confidence"
    >
      {pct(c)}
    </span>
  );
}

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
        "w-full bg-transparent font-mono outline-none placeholder:text-muted-foreground/70",
        busy && "opacity-60",
        className,
      )}
    />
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
      <p className="text-sm text-muted-foreground">
        Nothing to check here. The bear is confident about every field.
      </p>
    );
  return (
    <div className="space-y-6">
      {groupFields(shown).map(([group, ps]) => (
        <div key={group}>
          <p className="mb-2 font-mono text-xs uppercase tracking-widest text-muted-foreground">
            {group}
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            {ps.map((path) => {
              const f = data.fields[path];
              const label = labels[path] ?? humanize(path);
              return (
                <div key={path} className="glass rounded-xl p-4">
                  <div className="flex items-center justify-between gap-2 text-sm">
                    <span
                      className="truncate text-muted-foreground"
                      title={path}
                    >
                      {label}
                    </span>
                    <ConfidencePill field={f} threshold={threshold} />
                  </div>
                  <EditableValue
                    value={f?.value ?? null}
                    label={
                      group === "General"
                        ? label
                        : `${group} ${label.toLowerCase()}`
                    }
                    className="mt-1"
                    onSave={(text) =>
                      onCorrect({ fields: { [path]: coerce(text, f?.value) } })
                    }
                  />
                  {f && f.value !== null && (
                    <p className="mt-1 text-xs text-muted-foreground">
                      {SOURCE_LABEL[f.source]}
                      {f.source === "user" && f.original
                        ? ` · was ${display((f.original as { value?: unknown }).value) || "empty"}`
                        : ""}
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        </div>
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
      <div className="mb-3 flex items-center justify-between gap-2">
        <h3 className="text-lg font-semibold">
          {title}{" "}
          <span className="text-muted-foreground">
            ({data.line_items.length})
          </span>
        </h3>
        <button
          disabled={busy}
          onClick={() => run({ line_items: [{ values: {} }] })}
          className="glass inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 text-sm font-semibold disabled:opacity-50"
        >
          <Plus className="h-4 w-4" /> Add row
        </button>
      </div>
      {data.line_items.length === 0 ? (
        <p className="glass rounded-xl p-4 text-sm text-muted-foreground">
          No rows were extracted.
        </p>
      ) : (
        <div className="relative glass overflow-x-auto rounded-xl">
          <table className="w-full min-w-max text-sm">
            <thead>
              <tr className="border-b border-border text-left">
                <th className="px-3 py-2 font-mono text-xs uppercase tracking-widest text-muted-foreground">
                  #
                </th>
                {cols.map((c) => (
                  <th
                    key={c}
                    className="px-3 py-2 font-mono text-xs uppercase tracking-widest text-muted-foreground"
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
                <tr key={i} className="border-b border-border/50 last:border-0">
                  <td className="px-3 py-2 text-muted-foreground">{i + 1}</td>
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
                          "px-3 py-1.5 align-top",
                          low && "bg-destructive/30",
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
                          className="min-w-24 text-sm"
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
                      className="grid h-7 w-7 place-items-center rounded-full hover:bg-destructive disabled:opacity-50"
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
      <p className="mt-2 text-xs text-muted-foreground">
        Cells below {pct(threshold)} confidence are highlighted. Hover a cell
        for its score.
      </p>
    </div>
  );
}
