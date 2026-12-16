import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Check, Copy, Loader2, ShieldAlert, Trash2 } from "lucide-react";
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
import { AppShell, useSession } from "@/components/brand/AppShell";
import {
  Button,
  buttonClass,
  CodeBlock,
  Field,
  inputClass,
  NotAllowed,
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
        <NotAllowed what="create API keys" account={me.account.name} />
      </>
    );

  return (
    <>
      <PageHeader
        title="API keys"
        subtitle="A key lets one of your systems send invoices to this account. Give each integration its own key, so you can revoke one without breaking the others."
      />

      <div className="grid grid-cols-1 gap-8 xl:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0 space-y-8">
          <section className="sheet rounded-2xl p-6">
            <h2 className="font-display text-[19px] font-bold tracking-[-0.02em]">
              Create a key
            </h2>
            <form
              onSubmit={create}
              className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-end"
            >
              <Field
                label="Name it after the system that will use it"
                className="flex-1"
              >
                <input
                  required
                  maxLength={80}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Tally sync"
                  className={inputClass}
                />
              </Field>
              <Button type="submit" disabled={busy || !name.trim()}>
                {busy && <Loader2 className="animate-spin" />}
                Create key
              </Button>
            </form>

            {created && (
              <div className="mt-6 animate-rise rounded-2xl border border-highlight bg-highlight-wash/70 p-5">
                <p className="flex items-center gap-2 text-[14px] font-semibold text-ink">
                  <ShieldAlert className="h-4 w-4 text-ink" /> Copy this key
                  now. It won't be shown again.
                </p>
                <div className="mt-3 flex items-stretch gap-2">
                  <code className="flex flex-1 items-center break-all rounded-md border border-rule bg-sheet px-3 py-2.5 font-mono text-[13px] text-ink">
                    {created.key}
                  </code>
                  <Button
                    variant="secondary"
                    onClick={() => copy(created.key)}
                    className="h-auto"
                  >
                    {copied ? <Check className="text-tick" /> : <Copy />}
                    {copied ? "Copied" : "Copy"}
                  </Button>
                </div>
                <p className="mb-2 mt-5 text-[13px] text-pencil">
                  Send a test invoice with it:
                </p>
                <CodeBlock
                  className="text-xs"
                  code={`curl ${API_URL}/v1/extractions \\\n  -H "X-API-Key: ${created.key}" \\\n  -F file=@invoice.pdf -F doc_type=invoice`}
                />
              </div>
            )}
          </section>

          <section className="sheet overflow-hidden rounded-2xl">
            <header className="border-b border-rule px-6 py-3.5">
              <h2 className="font-display text-[19px] font-bold tracking-[-0.02em]">
                Active keys{" "}
                {keys.data && (
                  <span className="tabular font-normal text-pencil">
                    {keys.data.items.length}
                  </span>
                )}
              </h2>
            </header>
            {keys.isLoading ? (
              <div className="space-y-3 p-6">
                {[0, 1].map((i) => (
                  <div
                    key={i}
                    className="h-10 animate-pulse rounded bg-ledger"
                  />
                ))}
              </div>
            ) : !keys.data?.items.length ? (
              <p className="px-6 py-10 text-center text-sm text-pencil">
                No keys yet. Create one above when you're ready to connect a
                system.
              </p>
            ) : (
              <table className="w-full text-[14px]">
                <thead>
                  <tr className="border-b border-rule text-left text-[12px] text-pencil">
                    <th className="px-6 py-2.5 font-medium">Name</th>
                    <th className="hidden px-3 py-2.5 font-medium sm:table-cell">
                      Key
                    </th>
                    <th className="hidden px-3 py-2.5 font-medium md:table-cell">
                      Created
                    </th>
                    <th className="px-3 py-2.5 font-medium">Last used</th>
                    <th className="w-14 px-6 py-2.5">
                      <span className="sr-only">Revoke</span>
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-rule">
                  {keys.data.items.map((k) => (
                    <tr key={k.id}>
                      <td className="px-6 py-3 font-medium">{k.name}</td>
                      <td className="hidden px-3 py-3 font-mono text-[12.5px] text-pencil sm:table-cell">
                        {k.prefix}_••••••••
                      </td>
                      <td className="hidden px-3 py-3 text-[13px] text-pencil md:table-cell">
                        {relativeTime(k.created_at)}
                      </td>
                      <td className="px-3 py-3 text-[13px] text-pencil">
                        {k.last_used_at
                          ? relativeTime(k.last_used_at)
                          : "Never"}
                      </td>
                      <td className="px-6 py-2 text-right">
                        <AlertDialog>
                          <AlertDialogTrigger asChild>
                            <button
                              aria-label={`Revoke ${k.name}`}
                              title="Revoke"
                              className="grid h-8 w-8 place-items-center rounded-md text-pencil transition-colors hover:bg-stamp-wash hover:text-stamp"
                            >
                              <Trash2 className="h-4 w-4" />
                            </button>
                          </AlertDialogTrigger>
                          <AlertDialogContent>
                            <AlertDialogHeader>
                              <AlertDialogTitle>
                                Revoke "{k.name}"?
                              </AlertDialogTitle>
                              <AlertDialogDescription>
                                Requests that use this key start failing
                                straight away. A revoked key can't be restored;
                                you'd create a new one.
                              </AlertDialogDescription>
                            </AlertDialogHeader>
                            <AlertDialogFooter>
                              <AlertDialogCancel>Keep it</AlertDialogCancel>
                              <AlertDialogAction
                                onClick={() => revoke(k)}
                                className={buttonClass("danger")}
                              >
                                Revoke key
                              </AlertDialogAction>
                            </AlertDialogFooter>
                          </AlertDialogContent>
                        </AlertDialog>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        </div>

        <aside className="space-y-4 text-[13px] leading-snug text-pencil">
          <h2 className="text-[13px] font-semibold text-ink">
            Keeping keys safe
          </h2>
          <p>
            A key acts for the whole account. Keep it on your servers, never in
            a mobile app or in browser code.
          </p>
          <p>
            Invoices sent with a key count toward this month's allowance, the
            same as uploads.
          </p>
          <p>
            Revoke a key the moment you think it has leaked, then create a new
            one for that system.
          </p>
          <Link
            to="/developers"
            className="inline-block font-medium text-plum underline-offset-4 hover:underline"
          >
            Read the integration guide
          </Link>
        </aside>
      </div>
    </>
  );
}
