import { useState } from "react";
import { toast } from "sonner";
import { ErrorNote, inputClass } from "@/components/fieldiq/AppShell";
import { GhostButton, GradientButton } from "@/components/fieldiq/ui";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  api,
  type DocTypeInfo,
  type Template,
  type TemplateInput,
} from "@/lib/api";
import { humanize } from "@/lib/fields";
import { cn } from "@/lib/utils";

/** Create or edit a template. */
export function TemplateDialog({
  spec,
  template,
  initialFields,
  onClose,
  onSaved,
}: {
  spec: DocTypeInfo;
  template: Template | null;
  initialFields?: string[];
  onClose: () => void;
  onSaved: (t: Template) => void;
}) {
  const [name, setName] = useState(template?.name ?? "");
  const [description, setDescription] = useState(template?.description ?? "");
  const [isDefault, setIsDefault] = useState(template?.is_default ?? false);
  const [threshold, setThreshold] = useState(
    Math.round((template?.review_threshold ?? 0.8) * 100),
  );
  const [pans, setPans] = useState((template?.excluded_pans ?? []).join(", "));
  const [allFields, setAllFields] = useState(
    template ? template.fields === null : !initialFields,
  );
  const [fields, setFields] = useState<string[]>(
    template?.fields ?? initialFields ?? [],
  );
  const [allCols, setAllCols] = useState(
    template ? template.line_item_fields === null : true,
  );
  const [cols, setCols] = useState<string[]>(template?.line_item_fields ?? []);
  const [labels, setLabels] = useState<Record<string, string>>(
    template?.labels ?? {},
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const toggle = (
    _list: string[],
    set: React.Dispatch<React.SetStateAction<string[]>>,
    k: string,
  ) =>
    set((list) =>
      list.includes(k) ? list.filter((x) => x !== k) : [...list, k],
    );
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const body: Omit<TemplateInput, "doc_type"> = {
      name: name.trim(),
      description: description.trim() || null,
      is_default: isDefault,
      review_threshold: threshold / 100,
      excluded_pans: pans
        .split(/[\s,]+/)
        .map((p) => p.trim())
        .filter(Boolean),
      fields: allFields ? null : fields,
      line_item_fields: allCols ? null : cols,
      labels: Object.fromEntries(
        Object.entries(labels).filter(([, v]) => v.trim()),
      ),
    };
    try {
      const saved = template
        ? await api.templates.update(template.id, body)
        : await api.templates.create({ ...body, doc_type: spec.name });
      toast.success(`Template “${saved.name}” saved`);
      onSaved(saved);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const chip = (on: boolean) =>
    cn(
      "rounded-full border px-3 py-1 text-xs transition",
      on
        ? "border-transparent bg-secondary text-secondary-foreground"
        : "border-border text-muted-foreground hover:text-foreground",
    );
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto rounded-2xl">
        <DialogHeader>
          <DialogTitle>
            {template ? "Edit template" : "New template"} · {spec.label}
          </DialogTitle>
          <DialogDescription className="text-muted-foreground">
            Order follows the order you pick fields in.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={save} className="space-y-5">
          <div className="grid gap-3 sm:grid-cols-2">
            <input
              required
              maxLength={100}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Template name"
              aria-label="Template name"
              className={inputClass}
            />
            <input
              maxLength={500}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Description (optional)"
              aria-label="Description"
              className={inputClass}
            />
          </div>
          <div className="flex flex-wrap items-center gap-6 text-sm">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={isDefault}
                onChange={(e) => setIsDefault(e.target.checked)}
              />{" "}
              Default for {spec.label.toLowerCase()}s
            </label>
            <label className="flex items-center gap-2">
              Review below{" "}
              <input
                type="number"
                min={0}
                max={100}
                value={threshold}
                onChange={(e) => setThreshold(Number(e.target.value))}
                className="w-16 rounded-full border border-input bg-transparent px-2 py-1 text-center"
                aria-label="Review threshold percent"
              />
              %
            </label>
          </div>
          <label className="block text-sm">
            <span className="text-muted-foreground">
              Excluded PANs or GSTINs (your own company, logistics partners),
              comma separated
            </span>
            <input
              value={pans}
              onChange={(e) => setPans(e.target.value)}
              placeholder="AAACN1234F, 27AAPFU0939F1ZV"
              className={cn(inputClass, "mt-1")}
            />
          </label>

          <fieldset>
            <legend className="mb-2 flex items-center gap-3 text-sm font-semibold">
              Fields{" "}
              <label className="flex items-center gap-1.5 font-normal text-muted-foreground">
                <input
                  type="checkbox"
                  checked={allFields}
                  onChange={(e) => setAllFields(e.target.checked)}
                />{" "}
                all, in default order
              </label>
            </legend>
            {!allFields && (
              <div className="flex flex-wrap gap-1.5">
                {spec.fields.map((f) => (
                  <button
                    type="button"
                    key={f}
                    onClick={() => toggle(fields, setFields, f)}
                    className={chip(fields.includes(f))}
                  >
                    {fields.includes(f) && (
                      <span className="mr-1 font-mono">
                        {fields.indexOf(f) + 1}
                      </span>
                    )}
                    {humanize(f)}
                  </button>
                ))}
              </div>
            )}
          </fieldset>
          <fieldset>
            <legend className="mb-2 flex items-center gap-3 text-sm font-semibold">
              {humanize(spec.line_items_key)} columns{" "}
              <label className="flex items-center gap-1.5 font-normal text-muted-foreground">
                <input
                  type="checkbox"
                  checked={allCols}
                  onChange={(e) => setAllCols(e.target.checked)}
                />{" "}
                all
              </label>
            </legend>
            {!allCols && (
              <div className="flex flex-wrap gap-1.5">
                {spec.line_item_fields.map((f) => (
                  <button
                    type="button"
                    key={f}
                    onClick={() => toggle(cols, setCols, f)}
                    className={chip(cols.includes(f))}
                  >
                    {cols.includes(f) && (
                      <span className="mr-1 font-mono">
                        {cols.indexOf(f) + 1}
                      </span>
                    )}
                    {humanize(f)}
                  </button>
                ))}
              </div>
            )}
          </fieldset>
          {!allFields && fields.length > 0 && (
            <fieldset>
              <legend className="mb-2 text-sm font-semibold">
                Column headings in exports
              </legend>
              <div className="grid gap-2 sm:grid-cols-2">
                {fields.map((f) => (
                  <input
                    key={f}
                    value={labels[f] ?? ""}
                    onChange={(e) =>
                      setLabels({ ...labels, [f]: e.target.value })
                    }
                    placeholder={humanize(f)}
                    aria-label={`Heading for ${f}`}
                    className={inputClass}
                  />
                ))}
              </div>
            </fieldset>
          )}
          <ErrorNote error={error} />
          <div className="flex justify-end gap-2">
            <GhostButton type="button" className="py-2" onClick={onClose}>
              Cancel
            </GhostButton>
            <GradientButton
              type="submit"
              className="py-2"
              disabled={busy || !name.trim()}
            >
              {busy ? "Saving…" : "Save template"}
            </GradientButton>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
