import { createFileRoute } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Crown, Loader2, Trash2, UserPlus } from "lucide-react";
import { toast } from "sonner";
import { Bear } from "@/components/bear/Bear";
import { AppShell, useSession } from "@/components/brand/AppShell";
import { GlassCard, GradientButton, PageHeader } from "@/components/brand/ui";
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

const ROLE_STYLE: Record<User["role"], string> = {
  owner: "bg-gold/15 text-gold ring-gold/30",
  admin: "bg-primary/20 text-accent ring-primary/40",
  member: "bg-white/10 text-muted-foreground ring-white/15",
};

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
      toast.success(`${user.name} added. Share their password with them.`);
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

  const input =
    "w-full rounded-xl border border-white/12 bg-white/[0.05] px-4 py-2.5 outline-none focus:border-accent/60";

  return (
    <>
      <PageHeader
        title="Team"
        subtitle={
          me ? (
            <>
              Everyone at{" "}
              <span className="text-foreground">{me.account.name}</span> shares
              one allowance and one document list.
            </>
          ) : undefined
        }
      />

      <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
        <GlassCard className="p-0">
          <div className="border-b hairline px-6 py-4">
            <h2 className="font-semibold">
              Members {members.data && `(${members.data.items.length})`}
            </h2>
          </div>
          {members.isLoading ? (
            <div className="grid place-items-center py-12">
              <Loader2 className="h-5 w-5 animate-spin text-accent" />
            </div>
          ) : (
            <ul className="divide-y divide-white/[0.06]">
              {members.data?.items.map((m) => (
                <li
                  key={m.id}
                  className="flex flex-wrap items-center gap-4 px-6 py-4"
                >
                  <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-brand text-xs font-bold">
                    {m.name
                      .split(/\s+/)
                      .map((w) => w[0])
                      .slice(0, 2)
                      .join("")
                      .toUpperCase()}
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium">
                      {m.name}{" "}
                      {m.id === me?.user.id && (
                        <span className="text-muted-foreground">(you)</span>
                      )}
                    </p>
                    <p className="truncate text-xs text-muted-foreground">
                      {m.email} ·{" "}
                      {m.last_login_at
                        ? `active ${relativeTime(m.last_login_at)}`
                        : "never logged in"}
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
                      className="rounded-full border border-white/15 bg-white/[0.06] px-3 py-1 text-xs font-semibold outline-none"
                    >
                      <option value="member">Member</option>
                      <option value="admin">Admin</option>
                    </select>
                  ) : (
                    <span
                      className={cn(
                        "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold capitalize ring-1",
                        ROLE_STYLE[m.role],
                      )}
                    >
                      {m.role === "owner" && <Crown className="h-3 w-3" />}
                      {m.role}
                    </span>
                  )}
                  {isAdmin &&
                    m.role !== "owner" &&
                    m.id !== me?.user.id &&
                    (isOwner || m.role === "member") && (
                      <button
                        aria-label={`Remove ${m.name}`}
                        onClick={() => {
                          if (
                            window.confirm(
                              `Remove ${m.name} from ${me?.account.name}?`,
                            )
                          )
                            act(
                              () => api.members.remove(m.id),
                              `${m.name} removed`,
                            );
                        }}
                        className="grid h-8 w-8 place-items-center rounded-full text-muted-foreground transition hover:bg-destructive/20 hover:text-[oklch(0.85_0.1_20)]"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    )}
                </li>
              ))}
            </ul>
          )}
        </GlassCard>

        {isAdmin ? (
          <GlassCard>
            <h2 className="flex items-center gap-2 text-lg font-semibold">
              <UserPlus className="h-5 w-5 text-gold" /> Add a teammate
            </h2>
            <form onSubmit={add} className="mt-5 space-y-3">
              <input
                required
                placeholder="Name"
                aria-label="Name"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                className={input}
              />
              <input
                required
                type="email"
                placeholder="Email"
                aria-label="Email"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
                className={input}
              />
              <input
                required
                minLength={10}
                type="text"
                placeholder="Starting password (10+ characters)"
                aria-label="Starting password"
                value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })}
                className={input}
              />
              {isOwner && (
                <div className="flex rounded-full bg-white/[0.06] p-1 text-sm font-semibold">
                  {(["member", "admin"] as const).map((r) => (
                    <button
                      key={r}
                      type="button"
                      onClick={() => setForm({ ...form, role: r })}
                      className={cn(
                        "flex-1 rounded-full py-1.5 capitalize transition",
                        form.role === r
                          ? "bg-secondary text-secondary-foreground"
                          : "text-muted-foreground",
                      )}
                    >
                      {r}
                    </button>
                  ))}
                </div>
              )}
              <GradientButton type="submit" disabled={busy} className="w-full">
                {busy && <Loader2 className="h-4 w-4 animate-spin" />} Add to
                team
              </GradientButton>
              <p className="text-xs text-muted-foreground">
                Members upload and review documents. Admins also manage API keys
                and members.
              </p>
            </form>
          </GlassCard>
        ) : (
          <GlassCard className="flex flex-col items-center text-center">
            <Bear
              pose="read"
              say="Ask your admin to add people."
              bubble="top"
              glow={false}
              className="w-36"
            />
          </GlassCard>
        )}
      </div>
    </>
  );
}
