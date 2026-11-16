import { createFileRoute } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Copy, KeyRound, Trash2 } from "lucide-react";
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
import { GlassCard, GradientButton } from "@/components/fieldiq/ui";
import { API_URL, api, errorMessage, type ApiKey } from "@/lib/api";
import { formatDate } from "@/lib/fields";

export const Route = createFileRoute("/api-keys")({
  head: () => ({
    meta: [
      { title: "API keys — FieldIQ" },
      { name: "description", content: "Keys for the developer API." },
    ],
  }),
  component: ApiKeys,
});

function ApiKeys() {
  const { isAdmin } = useSession();
  const queryClient = useQueryClient();
  const keys = useQuery({ queryKey: ["api-keys"], queryFn: api.apiKeys.list });
  const [name, setName] = useState("");
  const [created, setCreated] = useState<(ApiKey & { key: string }) | null>(
    null,
  );
  const [busy, setBusy] = useState(false);
  const refresh = () =>
    queryClient.invalidateQueries({ queryKey: ["api-keys"] });

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      setCreated(await api.apiKeys.create(name.trim()));
      setName("");
      refresh();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const revoke = async (k: ApiKey) => {
    if (
      !window.confirm(
        `Revoke “${k.name}” (${k.prefix}…)? Requests using it will fail immediately.`,
      )
    )
      return;
    try {
      await api.apiKeys.revoke(k.id);
      toast.success("Key revoked");
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  const copy = (text: string) =>
    navigator.clipboard.writeText(text).then(
      () => toast.success("Copied"),
      () => toast.error("Copy failed; select the key and copy it by hand"),
    );

  const example = `curl -H "X-API-Key: ${created?.key ?? "ep_..."}" \\\n     -F file=@invoice.pdf -F doc_type=invoice \\\n     ${API_URL}/api/public/v1/extractions`;
  return (
    <AppShell>
      <PageHeader
        title="API keys"
        description={
          <>
            Use a key with the developer API: send it as{" "}
            <code className="font-mono">X-API-Key</code>.{" "}
            <a
              href={`${API_URL}/api/public/v1/docs`}
              target="_blank"
              rel="noreferrer"
              className="underline underline-offset-4"
            >
              Read the API docs
            </a>
            .
          </>
        }
      />
      <AdminNote />
      <GlassCard className="mb-6 hover:translate-y-0">
        <form onSubmit={create} className="flex flex-wrap gap-3">
          <input
            required
            maxLength={80}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Key name, e.g. ERP integration"
            aria-label="Key name"
            className={`${inputClass} min-w-48 flex-1`}
            disabled={!isAdmin}
          />
          <GradientButton
            type="submit"
            className="py-2"
            disabled={busy || !isAdmin || !name.trim()}
          >
            <KeyRound className="h-4 w-4" /> Create key
          </GradientButton>
        </form>
        {created && (
          <div className="mt-5 rounded-xl bg-secondary p-4 text-secondary-foreground">
            <p className="text-sm font-semibold">
              Copy “{created.name}” now. It won't be shown again.
            </p>
            <div className="mt-2 flex items-center gap-2">
              <code className="min-w-0 flex-1 break-all rounded-lg bg-background/10 px-3 py-2 font-mono text-sm">
                {created.key}
              </code>
              <button
                onClick={() => copy(created.key)}
                aria-label="Copy key"
                className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-primary text-primary-foreground"
              >
                <Copy className="h-4 w-4" />
              </button>
            </div>
          </div>
        )}
        <pre className="mt-5 overflow-x-auto rounded-xl bg-background/60 p-4 font-mono text-xs leading-6">
          {example}
        </pre>
      </GlassCard>

      <ErrorNote error={keys.error} />
      {keys.isPending ? (
        <div className="glass h-24 animate-pulse rounded-2xl" />
      ) : !keys.data?.items.length ? (
        <EmptyState title="No API keys yet" />
      ) : (
        <div className="relative glass overflow-x-auto rounded-2xl">
          <table className="w-full min-w-[560px] text-sm">
            <thead>
              <tr className="border-b border-border text-left font-mono text-xs uppercase tracking-widest text-muted-foreground">
                <th className="px-4 py-3">Name</th>
                <th className="px-4 py-3">Key</th>
                <th className="px-4 py-3">Created</th>
                <th className="px-4 py-3">Last used</th>
                <th className="px-4 py-3">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {keys.data.items.map((k) => (
                <tr
                  key={k.id}
                  className="border-b border-border/50 last:border-0"
                >
                  <td className="px-4 py-3 font-semibold">{k.name}</td>
                  <td className="px-4 py-3 font-mono">{k.prefix}…</td>
                  <td className="px-4 py-3 text-muted-foreground">
                    {formatDate(k.created_at)}
                  </td>
                  <td className="px-4 py-3 text-muted-foreground">
                    {k.last_used_at ? formatDate(k.last_used_at) : "Never"}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <button
                      disabled={!isAdmin}
                      onClick={() => revoke(k)}
                      aria-label={`Revoke ${k.name}`}
                      className="inline-grid h-8 w-8 place-items-center rounded-full hover:bg-destructive disabled:opacity-40"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </AppShell>
  );
}
