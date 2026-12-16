import { createFileRoute } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Loader2, Trash2 } from "lucide-react";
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
  Button,
  buttonClass,
  Field,
  inputClass,
  NotAllowed,
  PageHeader,
} from "@/components/brand/ui";
import { api, errorMessage, type User } from "@/lib/api";
import { relativeTime } from "@/lib/fields";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/team")({
  head: () => ({ meta: [{ title: "Team · Bear Docs" }] }),
  component: () => (
    <AppShell>
      <Team />
    </AppShell>
  ),
});

const ROLE_LABEL: Record<User["role"], string> = {
  owner: "Owner",
  admin: "Admin",
  member: "Member",
};
const ROLE_NOTE = {
  member: "Uploads, reviews and exports invoices.",
  admin: "Also manages API keys and members.",
} as const;

function Team() {
  const { me, isAdmin } = useSession();
  const queryClient = useQueryClient();
  const members = useQuery({
    queryKey: ["members"],
    queryFn: api.members.list,
    enabled: !!me,
  });
  const [form, setForm] = useState({
    name: "",
    email: "",
    password: "",
    role: "member" as "admin" | "member",
  });
  const [busy, setBusy] = useState(false);
  const isOwner = me?.user.role === "owner";
  const refresh = () =>
    queryClient.invalidateQueries({ queryKey: ["members"] });

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const user = await api.members.add(form);
      toast.success(`${user.name} added. Send them their password privately.`);
      setForm({ name: "", email: "", password: "", role: "member" });
      refresh();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const act = async (fn: () => Promise<unknown>, done: string) => {
    try {
      await fn();
      toast.success(done);
      refresh();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };

  const initials = (name: string) =>
    name
      .split(/\s+/)
      .map((w) => w[0])
      .slice(0, 2)
      .join("")
      .toUpperCase();

  return (
    <>
      <PageHeader
        title="Team"
        subtitle={
          me
            ? `Everyone at ${me.account.name} shares one monthly allowance and one list of documents.`
            : undefined
        }
      />

      <div className="sheet mb-6 flex items-center gap-5 rounded-2xl px-6 py-4">
        <Bear pose="read" glow={false} className="w-16 shrink-0" />
        <p className="max-w-[70ch] text-[14.5px] text-pencil">
          Everyone here sees every invoice in{" "}
          {me?.account.name ?? "this account"}. Members can upload, fix values
          and mark invoices reviewed. Only owners and admins can change the
          plan, people or API keys.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-8 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <section className="sheet self-start overflow-hidden rounded-2xl">
          <header className="border-b border-rule px-6 py-3.5">
            <h2 className="font-display text-[19px] font-bold tracking-[-0.02em]">
              Members{" "}
              {members.data && (
                <span className="tabular font-normal text-pencil">
                  {members.data.items.length}
                </span>
              )}
            </h2>
          </header>
          {members.isLoading ? (
            <div className="space-y-3 p-6">
              {[0, 1, 2].map((i) => (
                <div key={i} className="h-10 animate-pulse rounded bg-ledger" />
              ))}
            </div>
          ) : (
            <ul className="divide-y divide-rule">
              {members.data?.items.map((m) => {
                const removable =
                  isAdmin &&
                  m.role !== "owner" &&
                  m.id !== me?.user.id &&
                  (isOwner || m.role === "member");
                return (
                  <li
                    key={m.id}
                    className="flex flex-wrap items-center gap-4 px-6 py-3.5"
                  >
                    <span
                      className={cn(
                        "grid h-9 w-9 shrink-0 place-items-center rounded-full text-[11px] font-semibold",
                        m.role === "owner"
                          ? "bg-plum-fill text-white"
                          : "bg-plum-wash text-plum-deep",
                      )}
                    >
                      {initials(m.name)}
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[14px] font-medium">
                        {m.name}
                        {m.id === me?.user.id && (
                          <span className="font-normal text-pencil">
                            {" "}
                            (you)
                          </span>
                        )}
                      </p>
                      <p className="truncate text-[13px] text-pencil">
                        {m.email}
                        <span className="hidden sm:inline">
                          {", "}
                          {m.last_login_at
                            ? `last active ${relativeTime(m.last_login_at)}`
                            : "hasn't logged in yet"}
                        </span>
                      </p>
                    </div>
                    {isOwner && m.role !== "owner" ? (
                      <select
                        value={m.role}
                        aria-label={`Role of ${m.name}`}
                        onChange={(e) =>
                          act(
                            () =>
                              api.members.setRole(
                                m.id,
                                e.target.value as "admin" | "member",
                              ),
                            `${m.name} is now ${e.target.value === "admin" ? "an admin" : "a member"}`,
                          )
                        }
                        className={cn(
                          inputClass,
                          "h-8 w-auto pr-8 text-[13px]",
                        )}
                      >
                        <option value="member">Member</option>
                        <option value="admin">Admin</option>
                      </select>
                    ) : (
                      <span className="text-[13px] text-pencil">
                        {ROLE_LABEL[m.role]}
                      </span>
                    )}
                    <div className="w-8">
                      {removable && (
                        <AlertDialog>
                          <AlertDialogTrigger asChild>
                            <button
                              aria-label={`Remove ${m.name}`}
                              title="Remove from team"
                              className="grid h-8 w-8 place-items-center rounded-md text-pencil transition-colors hover:bg-stamp-wash hover:text-stamp"
                            >
                              <Trash2 className="h-4 w-4" />
                            </button>
                          </AlertDialogTrigger>
                          <AlertDialogContent>
                            <AlertDialogHeader>
                              <AlertDialogTitle>
                                Remove {m.name}?
                              </AlertDialogTitle>
                              <AlertDialogDescription>
                                They lose access to {me?.account.name} straight
                                away. Invoices they uploaded stay in the
                                account.
                              </AlertDialogDescription>
                            </AlertDialogHeader>
                            <AlertDialogFooter>
                              <AlertDialogCancel>Keep them</AlertDialogCancel>
                              <AlertDialogAction
                                onClick={() =>
                                  act(
                                    () => api.members.remove(m.id),
                                    `${m.name} removed`,
                                  )
                                }
                                className={buttonClass("danger")}
                              >
                                Remove
                              </AlertDialogAction>
                            </AlertDialogFooter>
                          </AlertDialogContent>
                        </AlertDialog>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        {isAdmin ? (
          <section className="sheet self-start rounded-2xl p-6">
            <h2 className="font-display text-[19px] font-bold tracking-[-0.02em]">
              Add a teammate
            </h2>
            <p className="mt-1 text-[13px] text-pencil">
              You set their first password. Share it with them privately.
            </p>
            <form onSubmit={add} className="mt-5 space-y-4">
              <Field label="Name">
                <input
                  required
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  className={inputClass}
                />
              </Field>
              <Field label="Work email">
                <input
                  required
                  type="email"
                  value={form.email}
                  onChange={(e) => setForm({ ...form, email: e.target.value })}
                  className={inputClass}
                />
              </Field>
              <Field label="First password" hint="At least 10 characters.">
                <input
                  required
                  minLength={10}
                  type="text"
                  autoComplete="off"
                  value={form.password}
                  onChange={(e) =>
                    setForm({ ...form, password: e.target.value })
                  }
                  className={cn(inputClass, "font-mono")}
                />
              </Field>
              {isOwner && (
                <fieldset>
                  <legend className="mb-1.5 text-[13px] font-medium text-ink">
                    Role
                  </legend>
                  <div className="space-y-2">
                    {(["member", "admin"] as const).map((r) => (
                      <label
                        key={r}
                        className={cn(
                          "flex cursor-pointer gap-3 rounded-md border px-3 py-2.5 transition-colors",
                          form.role === r
                            ? "border-plum bg-plum-wash/50"
                            : "border-rule-strong hover:border-ink/35",
                        )}
                      >
                        <input
                          type="radio"
                          name="role"
                          checked={form.role === r}
                          onChange={() => setForm({ ...form, role: r })}
                          className="mt-0.5 accent-[var(--plum)]"
                        />
                        <span>
                          <span className="block text-[14px] font-medium">
                            {ROLE_LABEL[r]}
                          </span>
                          <span className="block text-[12.5px] text-pencil">
                            {ROLE_NOTE[r]}
                          </span>
                        </span>
                      </label>
                    ))}
                  </div>
                </fieldset>
              )}
              <Button type="submit" disabled={busy} className="w-full">
                {busy && <Loader2 className="animate-spin" />}
                Add to team
              </Button>
            </form>
          </section>
        ) : (
          me && <NotAllowed what="add people" account={me.account.name} />
        )}
      </div>
    </>
  );
}
