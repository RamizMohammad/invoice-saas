import { createFileRoute } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ChevronDown, Copy, Plus, RotateCw, Send, Trash2 } from "lucide-react";
import { toast } from "sonner";
import {
  AdminNote,
  AppShell,
  EmptyState,
  ErrorNote,
  PageHeader,
  inputClass,
  useSession,
} from "@/components/fieldiq/AppShell";
import {
  GhostButton,
  GlassCard,
  GradientButton,
} from "@/components/fieldiq/ui";
import { api, errorMessage, type Webhook, type WebhookEvent } from "@/lib/api";
import { formatDate } from "@/lib/fields";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/webhooks")({
  head: () => ({
    meta: [
      { title: "Webhooks — FieldIQ" },
      {
        name: "description",
        content: "Get extraction results pushed to your endpoint.",
      },
    ],
  }),
  component: Webhooks,
});

const ALL_EVENTS: WebhookEvent[] = [
  "extraction.completed",
  "extraction.failed",
];

function Webhooks() {
  const { isAdmin } = useSession();
  const queryClient = useQueryClient();
  const hooks = useQuery({
    queryKey: ["webhooks"],
    queryFn: api.webhooks.list,
  });
  const events = useQuery({
    queryKey: ["webhook-events"],
    queryFn: api.webhooks.events,
    staleTime: Infinity,
  });
  const [adding, setAdding] = useState(false);
  const [secret, setSecret] = useState<{ url: string; secret: string } | null>(
    null,
  );
  const refresh = () =>
    queryClient.invalidateQueries({ queryKey: ["webhooks"] });

  return (
    <AppShell>
      <PageHeader
        title="Webhooks"
        description={
          <>
            We POST <code className="font-mono">extraction.completed</code> and{" "}
            <code className="font-mono">extraction.failed</code> events to your
            endpoints, signed with{" "}
            <code className="font-mono">
              X-Webhook-Signature: t=…,v1=HMAC-SHA256
            </code>
            . Failed deliveries are retried for up to 6 hours.
          </>
        }
        actions={
          <GradientButton
            className="py-2"
            disabled={!isAdmin}
            onClick={() => setAdding(true)}
          >
            <Plus className="h-4 w-4" /> Add endpoint
          </GradientButton>
        }
      />
      <AdminNote />
      {secret && (
        <div className="mb-6 rounded-2xl bg-secondary p-5 text-secondary-foreground">
          <p className="text-sm font-semibold">
            Signing secret for {secret.url}. Copy it now; it won't be shown
            again.
          </p>
          <div className="mt-2 flex items-center gap-2">
            <code className="min-w-0 flex-1 break-all rounded-lg bg-background/10 px-3 py-2 font-mono text-sm">
              {secret.secret}
            </code>
            <button
              onClick={() =>
                navigator.clipboard
                  .writeText(secret.secret)
                  .then(() => toast.success("Copied"))
              }
              aria-label="Copy secret"
              className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-primary text-primary-foreground"
            >
              <Copy className="h-4 w-4" />
            </button>
            <button
              onClick={() => setSecret(null)}
              className="rounded-full px-3 py-2 text-sm font-semibold"
            >
              Done
            </button>
          </div>
        </div>
      )}
      {adding && (
        <NewEndpoint
          events={events.data ?? ALL_EVENTS}
          onCancel={() => setAdding(false)}
          onCreated={(h) => {
            setAdding(false);
            setSecret({ url: h.url, secret: h.secret });
            refresh();
          }}
        />
      )}
      <ErrorNote error={hooks.error} />
      {hooks.isPending ? (
        <div className="glass h-24 animate-pulse rounded-2xl" />
      ) : !hooks.data?.items.length ? (
        !adding && (
          <EmptyState title="No endpoints yet">
            Add an https URL that should receive extraction events.
          </EmptyState>
        )
      ) : (
        <div className="space-y-4">
          {hooks.data.items.map((h) => (
            <Endpoint
              key={h.id}
              hook={h}
              events={events.data ?? ALL_EVENTS}
              isAdmin={isAdmin}
              onChanged={refresh}
              onSecret={(s) => setSecret({ url: h.url, secret: s })}
            />
          ))}
        </div>
      )}
    </AppShell>
  );
}

function EventPicker({
  value,
  onChange,
  events,
}: {
  value: WebhookEvent[];
  onChange: (v: WebhookEvent[]) => void;
  events: WebhookEvent[];
}) {
  return (
    <div className="flex flex-wrap gap-4 text-sm">
      {events.map((ev) => (
        <label key={ev} className="flex items-center gap-2 font-mono">
          <input
            type="checkbox"
            checked={value.includes(ev)}
            onChange={(e) =>
              onChange(
                e.target.checked
                  ? [...value, ev]
                  : value.filter((x) => x !== ev),
              )
            }
          />
          {ev}
        </label>
      ))}
    </div>
  );
}

function NewEndpoint({
  events,
  onCancel,
  onCreated,
}: {
  events: WebhookEvent[];
  onCancel: () => void;
  onCreated: (h: Webhook & { secret: string }) => void;
}) {
  const [url, setUrl] = useState("");
  const [description, setDescription] = useState("");
  const [picked, setPicked] = useState<WebhookEvent[]>(events);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onCreated(
        await api.webhooks.create({
          url: url.trim(),
          events: picked,
          description: description.trim(),
        }),
      );
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };
  return (
    <GlassCard className="mb-6 hover:translate-y-0">
      <form onSubmit={submit} className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <input
            required
            type="url"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://example.com/webhooks/fieldiq"
            aria-label="Endpoint URL"
            className={inputClass}
          />
          <input
            maxLength={200}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Description (optional)"
            aria-label="Description"
            className={inputClass}
          />
        </div>
        <EventPicker value={picked} onChange={setPicked} events={events} />
        <p className="text-xs text-muted-foreground">
          Private, loopback and link-local addresses are refused, and production
          requires https.
        </p>
        <ErrorNote error={error} />
        <div className="flex justify-end gap-2">
          <GhostButton type="button" className="py-2" onClick={onCancel}>
            Cancel
          </GhostButton>
          <GradientButton
            type="submit"
            className="py-2"
            disabled={busy || !picked.length}
          >
            {busy ? "Adding…" : "Add endpoint"}
          </GradientButton>
        </div>
      </form>
    </GlassCard>
  );
}

function Endpoint({
  hook,
  events,
  isAdmin,
  onChanged,
  onSecret,
}: {
  hook: Webhook;
  events: WebhookEvent[];
  isAdmin: boolean;
  onChanged: () => void;
  onSecret: (s: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const deliveries = useQuery({
    queryKey: ["deliveries", hook.id],
    queryFn: () => api.webhooks.deliveries(hook.id),
    enabled: open,
    refetchInterval: open ? 5000 : false,
  });

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try {
      await fn();
      toast.success(ok);
      onChanged();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const rotate = () => {
    if (
      !window.confirm(
        "Rotate the signing secret? The old secret stops working at once.",
      )
    )
      return;
    void run(
      async () => onSecret((await api.webhooks.rotateSecret(hook.id)).secret),
      "Secret rotated",
    );
  };
  const remove = () =>
    window.confirm(`Delete the endpoint ${hook.url}?`) &&
    run(() => api.webhooks.remove(hook.id), "Endpoint deleted");

  return (
    <GlassCard className="hover:translate-y-0">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="break-all font-mono font-semibold">{hook.url}</p>
          <p className="mt-1 text-sm text-muted-foreground">
            {hook.description || "No description"} · secret {hook.secret_hint} ·
            added {formatDate(hook.created_at)}
          </p>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={hook.active}
            disabled={!isAdmin || busy}
            onChange={(e) =>
              run(
                () =>
                  api.webhooks.update(hook.id, { active: e.target.checked }),
                e.target.checked ? "Endpoint enabled" : "Endpoint paused",
              )
            }
          />
          {hook.active ? "Active" : "Paused"}
        </label>
      </div>
      <div className="mt-4">
        <EventPickerSaved
          hook={hook}
          events={events}
          disabled={!isAdmin || busy}
          onSave={(ev) =>
            run(
              () => api.webhooks.update(hook.id, { events: ev }),
              "Events updated",
            )
          }
        />
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <GhostButton
          className="py-2"
          disabled={!isAdmin || busy}
          onClick={() =>
            run(async () => {
              await api.webhooks.test(hook.id);
              setOpen(true);
            }, "Test event queued")
          }
        >
          <Send className="h-4 w-4" /> Send test
        </GhostButton>
        <GhostButton
          className="py-2"
          disabled={!isAdmin || busy}
          onClick={rotate}
        >
          <RotateCw className="h-4 w-4" /> Rotate secret
        </GhostButton>
        <GhostButton
          className="py-2"
          disabled={!isAdmin || busy}
          onClick={remove}
        >
          <Trash2 className="h-4 w-4" /> Delete
        </GhostButton>
        <GhostButton
          className="py-2"
          onClick={() => setOpen(!open)}
          aria-expanded={open}
        >
          <ChevronDown
            className={cn("h-4 w-4 transition", open && "rotate-180")}
          />{" "}
          Deliveries
        </GhostButton>
      </div>
      {open && (
        <div className="mt-4">
          <ErrorNote error={deliveries.error} />
          {deliveries.isPending ? (
            <p className="text-sm text-muted-foreground">Loading…</p>
          ) : !deliveries.data?.items.length ? (
            <p className="text-sm text-muted-foreground">No deliveries yet.</p>
          ) : (
            <div className="relative overflow-x-auto">
              <table className="w-full min-w-[560px] text-sm">
                <thead>
                  <tr className="border-b border-border text-left font-mono text-xs uppercase tracking-widest text-muted-foreground">
                    <th className="py-2 pr-3">Event</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 pr-3">Attempts</th>
                    <th className="py-2 pr-3">Last response</th>
                    <th className="py-2">Created</th>
                  </tr>
                </thead>
                <tbody>
                  {deliveries.data.items.map((d) => {
                    const last = d.attempts.at(-1);
                    return (
                      <tr
                        key={d.id}
                        className="border-b border-border/50 last:border-0"
                      >
                        <td className="py-2 pr-3 font-mono">{d.event_type}</td>
                        <td className="py-2 pr-3">
                          <span
                            className={cn(
                              "rounded-full px-2 py-0.5 text-xs font-semibold",
                              d.status === "succeeded"
                                ? "bg-secondary text-secondary-foreground"
                                : d.status === "failed"
                                  ? "bg-destructive text-destructive-foreground"
                                  : "bg-gold text-primary",
                            )}
                          >
                            {d.status}
                          </span>
                          {d.next_attempt_at && (
                            <span className="ml-2 text-xs text-muted-foreground">
                              retry {formatDate(d.next_attempt_at)}
                            </span>
                          )}
                        </td>
                        <td className="py-2 pr-3">{d.attempts.length}</td>
                        <td className="py-2 pr-3 text-muted-foreground">
                          {last
                            ? `${last.status_code ?? last.error ?? "—"} · ${last.duration_ms} ms`
                            : "—"}
                        </td>
                        <td className="py-2 text-muted-foreground">
                          {formatDate(d.created_at)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </GlassCard>
  );
}

function EventPickerSaved({
  hook,
  events,
  disabled,
  onSave,
}: {
  hook: Webhook;
  events: WebhookEvent[];
  disabled: boolean;
  onSave: (ev: WebhookEvent[]) => void;
}) {
  return (
    <fieldset disabled={disabled}>
      <EventPicker
        value={hook.events}
        events={events}
        onChange={(ev) =>
          ev.length ? onSave(ev) : toast.error("Keep at least one event")
        }
      />
    </fieldset>
  );
}
