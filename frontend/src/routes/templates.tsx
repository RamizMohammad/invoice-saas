import { createFileRoute } from "@tanstack/react-router";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Pencil, Plus, Star, Trash2 } from "lucide-react";
import { toast } from "sonner";
import {
  AdminNote,
  AppShell,
  EmptyState,
  ErrorNote,
  PageHeader,
  useSession,
} from "@/components/fieldiq/AppShell";
import {
  GhostButton,
  GlassCard,
  GradientButton,
} from "@/components/fieldiq/ui";
import { TemplateDialog } from "@/components/fieldiq/TemplateDialog";
import { api, errorMessage, type Template } from "@/lib/api";
import { humanize, pct } from "@/lib/fields";
import { useDocTypes, useTemplates } from "@/lib/queries";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/templates")({
  head: () => ({
    meta: [
      { title: "Templates — FieldIQ" },
      {
        name: "description",
        content: "Export columns, labels and review rules per document type.",
      },
    ],
  }),
  component: Templates,
});

function Templates() {
  const docTypes = useDocTypes();
  const { isAdmin } = useSession();
  const [docType, setDocType] = useState("invoice");
  const templates = useTemplates(docType);
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<Template | "new" | null>(null);
  const spec = docTypes.byName(docType);
  const refresh = () =>
    queryClient.invalidateQueries({ queryKey: ["templates"] });

  const makeDefault = async (t: Template) => {
    try {
      await api.templates.update(t.id, { is_default: true });
      toast.success(`“${t.name}” is now the default`);
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  const remove = async (t: Template) => {
    if (!window.confirm(`Delete template “${t.name}”?`)) return;
    try {
      await api.templates.remove(t.id);
      toast.success("Template deleted");
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  return (
    <AppShell>
      <PageHeader
        title="Templates"
        description="Choose which fields to export and in what order, rename columns, set the review threshold and list PANs that must never be read as the supplier. The default template applies to every extraction that names none."
        actions={
          <GradientButton
            className="py-2"
            disabled={!isAdmin}
            onClick={() => setEditing("new")}
          >
            <Plus className="h-4 w-4" /> New template
          </GradientButton>
        }
      />
      <AdminNote />
      <div
        className="glass mb-6 inline-flex flex-wrap gap-1 rounded-full p-1"
        role="tablist"
        aria-label="Document type"
      >
        {docTypes.items.map((t) => (
          <button
            key={t.name}
            role="tab"
            aria-selected={t.name === docType}
            onClick={() => setDocType(t.name)}
            className={cn(
              "rounded-full px-4 py-1.5 text-sm",
              t.name === docType
                ? "bg-secondary font-semibold text-secondary-foreground"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>
      <ErrorNote error={templates.error} />
      {templates.isPending ? (
        <div className="glass h-32 animate-pulse rounded-2xl" />
      ) : !templates.data?.items.length ? (
        <EmptyState title="No templates yet">
          Without one, exports include every field and the review threshold is
          80%.
        </EmptyState>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {templates.data.items.map((t) => (
            <GlassCard key={t.id} className="hover:translate-y-0">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="flex items-center gap-2 font-semibold">
                    {t.name}
                    {t.is_default && (
                      <span className="rounded-full bg-secondary px-2 py-0.5 text-xs text-secondary-foreground">
                        Default
                      </span>
                    )}
                  </p>
                  {t.description && (
                    <p className="mt-1 text-sm text-muted-foreground">
                      {t.description}
                    </p>
                  )}
                </div>
                <div className="flex shrink-0 gap-1">
                  {!t.is_default && (
                    <button
                      disabled={!isAdmin}
                      onClick={() => makeDefault(t)}
                      title="Make default"
                      aria-label={`Make ${t.name} the default`}
                      className="grid h-8 w-8 place-items-center rounded-full hover:bg-foreground/15 disabled:opacity-40"
                    >
                      <Star className="h-4 w-4" />
                    </button>
                  )}
                  <button
                    disabled={!isAdmin}
                    onClick={() => setEditing(t)}
                    aria-label={`Edit ${t.name}`}
                    className="grid h-8 w-8 place-items-center rounded-full hover:bg-foreground/15 disabled:opacity-40"
                  >
                    <Pencil className="h-4 w-4" />
                  </button>
                  <button
                    disabled={!isAdmin}
                    onClick={() => remove(t)}
                    aria-label={`Delete ${t.name}`}
                    className="grid h-8 w-8 place-items-center rounded-full hover:bg-destructive disabled:opacity-40"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
              <dl className="mt-4 grid grid-cols-2 gap-2 text-sm">
                <dt className="text-muted-foreground">Fields</dt>
                <dd>{t.fields ? `${t.fields.length} selected` : "All"}</dd>
                <dt className="text-muted-foreground">
                  {spec ? humanize(spec.line_items_key) : "Line items"}
                </dt>
                <dd>
                  {t.line_item_fields
                    ? `${t.line_item_fields.length} columns`
                    : "All"}
                </dd>
                <dt className="text-muted-foreground">Review below</dt>
                <dd>{pct(t.review_threshold)}</dd>
                <dt className="text-muted-foreground">Excluded PANs</dt>
                <dd className="truncate">
                  {t.excluded_pans.join(", ") || "—"}
                </dd>
              </dl>
            </GlassCard>
          ))}
        </div>
      )}
      {editing && spec && (
        <TemplateDialog
          spec={spec}
          template={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            refresh();
          }}
        />
      )}
    </AppShell>
  );
}
