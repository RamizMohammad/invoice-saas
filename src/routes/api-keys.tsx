import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  Check,
  Copy,
  KeyRound,
  Loader2,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Bear } from "@/components/bear/Bear";
import { AppShell, useSession } from "@/components/brand/AppShell";
import {
  CodeBlock,
  GlassCard,
  GradientButton,
  PageHeader,
} from "@/components/brand/ui";
import { API_URL, api, errorMessage, type ApiKey } from "@/lib/api";
import { relativeTime } from "@/lib/fields";

export const Route = createFileRoute("/api-keys")({
  head: () => ({ meta: [{ title: "API keys · Bear Docs" }] }),
  component: () => (
    <AppShell>
      <ApiKeys />
    </AppShell>
  ),
});

function ApiKeys() {
  const { me, isAdmin } = useSession();
  const queryClient = useQueryClient();
  const keys = useQuery({
    queryKey: ["api-keys"],
    queryFn: api.apiKeys.list,
    enabled: isAdmin,
  });
  const [name, setName] = useState("");
  const [created, setCreated] = useState<(ApiKey & { key: string }) | null>(
    null,
  );
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const refresh = () =>
    queryClient.invalidateQueries({ queryKey: ["api-keys"] });

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      setCreated(await api.apiKeys.create(name.trim()));
      setCopied(false);
      setName("");
      refresh();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const revoke = async (k: ApiKey) => {
    try {
      await api.apiKeys.revoke(k.id);
      toast.success(`"${k.name}" revoked`);
      if (created?.id === k.id) setCreated(null);
      refresh();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };

  const copy = (text: string) =>
    navigator.clipboard.writeText(text).then(
      () => {
        setCopied(true);
        toast.success("Key copied");
      },
      () => toast.error("Copy failed; select the key and copy it by hand"),
    );

  if (me && !isAdmin)
    return (
      <>
        <PageHeader title="API keys" />
        <GlassCard className="flex flex-col items-center py-14 text-center">
          <Bear
            pose="review"
            say="Owners and admins only, sorry!"
            bubble="right"
            glow={false}
            className="w-36"
          />
          <p className="mt-6 max-w-md text-muted-foreground">
            Ask the owner or an admin of {me.account.name} to create a key for
            your integration.
          </p>
        </GlassCard>
      </>
    );

  return (
    <>
      <PageHeader
        title="API keys"
        subtitle="Each key lets one system send documents to your account. Give every integration its own key so you can revoke it alone."
      />

      <div className="grid gap-6 lg:grid-cols-[1fr_1fr]">
        <GlassCard>
          <h2 className="text-lg font-semibold">New key</h2>
          <form
            onSubmit={create}
            className="mt-4 flex flex-col gap-3 sm:flex-row"
          >
            <input
              required
              maxLength={80}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Tally sync, ERP, Ops script"
              aria-label="Key name"
              className="flex-1 rounded-full border border-white/12 bg-white/[0.05] px-5 py-3 outline-none focus:border-accent/60"
            />
            <GradientButton type="submit" disabled={busy || !name.trim()}>
              {busy ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <KeyRound className="h-4 w-4" />
              )}{" "}
              Create key
            </GradientButton>
          </form>

          {created && (
            <div className="mt-6 rounded-2xl border border-gold/40 bg-gold/[0.07] p-5 animate-rise">
              <p className="flex items-center gap-2 font-semibold text-gold">
                <ShieldAlert className="h-4 w-4" /> Copy it now. You won't see
                it again.
              </p>
              <div className="mt-3 flex items-center gap-2">
                <code className="flex-1 break-all rounded-xl bg-[oklch(0.14_0.04_285)] px-4 py-3 font-mono text-sm">
                  {created.key}
                </code>
                <button
                  onClick={() => copy(created.key)}
                  aria-label="Copy key"
                  className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-white/10 hover:bg-white/15"
                >
                  {copied ? (
                    <Check className="h-4 w-4 text-mint" />
                  ) : (
                    <Copy className="h-4 w-4" />
                  )}
                </button>
              </div>
              <p className="mt-4 mb-2 text-xs text-muted-foreground">Try it:</p>
              <CodeBlock
                className="text-xs"
                code={`curl ${API_URL}/v1/extractions \\\n  -H "X-API-Key: ${created.key}" \\\n  -F file=@invoice.pdf -F doc_type=invoice`}
              />
            </div>
          )}
        </GlassCard>

        <GlassCard className="flex items-center gap-6">
          <Bear
            pose="scan"
            bubble="none"
            glow={false}
            className="w-28 shrink-0"
          />
          <div className="text-sm text-muted-foreground">
            <p className="font-semibold text-foreground">
              Keep keys on servers.
            </p>
            <p className="mt-2">
              A key acts for the whole account. Don't put one in a mobile app or
              browser code. Documents sent with a key count toward your monthly
              allowance.
            </p>
            <Link
              to="/developers"
              className="mt-3 inline-block font-semibold text-gold hover:underline"
            >
              Read the integration guide
            </Link>
          </div>
        </GlassCard>
      </div>

      <GlassCard className="mt-8 p-0">
        <div className="border-b hairline px-6 py-4">
          <h2 className="font-semibold">Active keys</h2>
        </div>
        {keys.isLoading ? (
          <div className="grid place-items-center py-12">
            <Loader2 className="h-5 w-5 animate-spin text-accent" />
          </div>
        ) : !keys.data?.items.length ? (
          <p className="px-6 py-10 text-center text-muted-foreground">
            No keys yet. Create one above.
          </p>
        ) : (
          <ul className="divide-y divide-white/[0.06]">
            {keys.data.items.map((k) => (
              <li key={k.id} className="flex items-center gap-4 px-6 py-4">
                <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-white/[0.06]">
                  <KeyRound className="h-4 w-4 text-gold" />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium">{k.name}</p>
                  <p className="truncate font-mono text-xs text-muted-foreground">
                    {k.prefix}_••••••••
                  </p>
                </div>
                <div className="hidden text-right text-xs text-muted-foreground sm:block">
                  <p>Created {relativeTime(k.created_at)}</p>
                  <p>
                    {k.last_used_at
                      ? `Last used ${relativeTime(k.last_used_at)}`
                      : "Never used"}
                  </p>
                </div>
                <AlertDialog>
                  <AlertDialogTrigger asChild>
                    <button
                      aria-label={`Revoke ${k.name}`}
                      className="grid h-9 w-9 place-items-center rounded-full text-muted-foreground transition hover:bg-destructive/20 hover:text-[oklch(0.85_0.1_20)]"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </AlertDialogTrigger>
                  <AlertDialogContent className="border-white/10 bg-popover">
                    <AlertDialogHeader>
                      <AlertDialogTitle>Revoke "{k.name}"?</AlertDialogTitle>
                      <AlertDialogDescription>
                        Requests using this key fail immediately. This can't be
                        undone; you'd create a new key instead.
                      </AlertDialogDescription>
                    </AlertDialogHeader>
                    <AlertDialogFooter>
                      <AlertDialogCancel>Keep it</AlertDialogCancel>
                      <AlertDialogAction
                        onClick={() => revoke(k)}
                        className="bg-destructive text-destructive-foreground"
                      >
                        Revoke
                      </AlertDialogAction>
                    </AlertDialogFooter>
                  </AlertDialogContent>
                </AlertDialog>
              </li>
            ))}
          </ul>
        )}
      </GlassCard>
    </>
  );
}
