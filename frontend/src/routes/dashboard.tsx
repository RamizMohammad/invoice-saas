import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  BookOpenText,
  FileStack,
  KeyRound,
  ScanLine,
} from "lucide-react";
import { Bear } from "@/components/bear/Bear";
import { AppShell, useSession, useUsage } from "@/components/brand/AppShell";
import { GlassCard, GradientButton, StatusBadge } from "@/components/brand/ui";
import { api } from "@/lib/api";
import {
  headline,
  inr,
  needsReview,
  relativeTime,
  totalOf,
} from "@/lib/fields";
import { useDocTypes } from "@/lib/queries";

export const Route = createFileRoute("/dashboard")({
  head: () => ({ meta: [{ title: "Overview · Bear Docs" }] }),
  component: () => (
    <AppShell>
      <Dashboard />
    </AppShell>
  ),
});

function greeting() {
  const h = new Date().getHours();
  return h < 5
    ? "Burning the midnight oil"
    : h < 12
      ? "Good morning"
      : h < 17
        ? "Good afternoon"
        : "Good evening";
}

function Stat({
  label,
  value,
  sub,
}: {
  label: string;
  value: React.ReactNode;
  sub?: string | undefined;
}) {
  return (
    <GlassCard className="p-5">
      <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-muted-foreground">
        {label}
      </p>
      <p className="mt-3 font-display text-4xl font-semibold">{value}</p>
      {sub && <p className="mt-1 text-sm text-muted-foreground">{sub}</p>}
    </GlassCard>
  );
}

function Dashboard() {
  const { me } = useSession();
  const usage = useUsage();
  const types = useDocTypes();
  const recent = useQuery({
    queryKey: ["extractions", "recent"],
    queryFn: () => api.extractions.list({ limit: 8 }),
    refetchInterval: (q) =>
      q.state.data?.items.some(
        (e) =>
          e.status === "queued" ||
          e.status === "processing" ||
          e.status === "pending",
      )
        ? 2500
        : false,
  });

  const items = recent.data?.items ?? [];
  const review = items.filter(needsReview).length;
  const working = items.filter(
    (e) => e.status === "queued" || e.status === "processing",
  ).length;
  const u = usage.data;
  const firstName = me?.user.name.split(" ")[0];

  const bearLine =
    working > 0
      ? `Reading ${working} document${working > 1 ? "s" : ""} right now…`
      : review > 0
        ? `${review} need${review === 1 ? "s" : ""} a second look.`
        : items.length === 0
          ? "My desk is empty. Feed me?"
          : "All caught up. Honey break?";

  return (
    <>
      <div className="relative mb-10 grid items-center gap-6 overflow-hidden rounded-[2rem] border border-white/10 bg-gradient-to-br from-primary/25 via-white/[0.04] to-plum/25 p-8 md:grid-cols-[1fr_12rem] md:p-10">
        <div>
          <p className="font-mono text-xs uppercase tracking-[0.25em] text-gold">
            {me?.account.name ?? " "}
          </p>
          <h1 className="mt-2 font-display text-4xl font-semibold md:text-5xl">
            {greeting()}
            {firstName ? `, ${firstName}` : ""}.
          </h1>
          <p className="mt-3 max-w-lg text-muted-foreground">
            Upload a document, or let your systems send them over the API. The
            bear handles the rest.
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            <Link to="/extract">
              <GradientButton>
                <ScanLine className="h-4 w-4" /> New extraction
              </GradientButton>
            </Link>
            <Link
              to="/developers"
              className="inline-flex items-center gap-2 rounded-full px-4 py-3 text-sm font-semibold text-muted-foreground transition hover:text-foreground"
            >
              Connect your software <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>
        <Bear
          pose={
            working
              ? "scan"
              : review
                ? "review"
                : items.length
                  ? "done"
                  : "upload"
          }
          say={bearLine}
          bubble="left"
          glow={false}
          className="mx-auto hidden w-44 md:block"
        />
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat
          label="This month"
          value={u ? u.documents_used : "–"}
          sub={
            u?.documents_limit
              ? `of ${u.documents_limit} documents`
              : "documents"
          }
        />
        <Stat
          label="Pages read"
          value={u ? u.pages_used : "–"}
          sub="this month"
        />
        <Stat
          label="Left this month"
          value={u ? (u.documents_remaining ?? "∞") : "–"}
          sub={u ? `${u.plan} plan` : undefined}
        />
        <Stat label="Needs review" value={review} sub="in recent documents" />
      </div>

      <div className="mt-10 grid gap-6 lg:grid-cols-[1.6fr_1fr]">
        <GlassCard className="p-0">
          <div className="flex items-center justify-between border-b hairline px-6 py-4">
            <h2 className="text-lg font-semibold">Recent documents</h2>
            <Link
              to="/documents"
              className="text-sm text-accent hover:underline"
            >
              View all
            </Link>
          </div>
          {items.length === 0 ? (
            <div className="flex flex-col items-center px-6 py-12 text-center">
              <Bear pose="upload" bubble="none" glow={false} className="w-28" />
              <p className="mt-4 font-semibold">No documents yet</p>
              <p className="mt-1 text-sm text-muted-foreground">
                Your first extraction takes about ten seconds.
              </p>
            </div>
          ) : (
            <ul className="divide-y divide-white/[0.06]">
              {items.map((e) => {
                const total = totalOf(e.result?.fields);
                return (
                  <li key={e.id}>
                    <Link
                      to="/documents/$id"
                      params={{ id: e.id }}
                      className="flex items-center gap-4 px-6 py-3.5 transition hover:bg-white/[0.03]"
                    >
                      <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-white/[0.06]">
                        <FileStack className="h-4 w-4 text-accent" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="truncate font-medium">
                          {headline(e.result?.fields) ?? e.file.filename}
                        </p>
                        <p className="truncate text-xs text-muted-foreground">
                          {types.byName(e.doc_type)?.label ?? e.doc_type} ·{" "}
                          {relativeTime(e.created_at)}
                        </p>
                      </div>
                      {total !== null && (
                        <span className="hidden font-mono text-sm sm:block">
                          {inr(total)}
                        </span>
                      )}
                      {needsReview(e) ? (
                        <span className="rounded-full bg-gold/15 px-2.5 py-0.5 text-xs font-semibold text-gold ring-1 ring-gold/30">
                          Review
                        </span>
                      ) : (
                        <StatusBadge
                          status={e.status}
                          reviewed={e.result?.reviewed}
                        />
                      )}
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </GlassCard>

        <div className="space-y-4">
          {[
            {
              to: "/extract",
              icon: ScanLine,
              title: "Upload documents",
              body: "Invoices, statements, payment advice.",
            },
            {
              to: "/api-keys",
              icon: KeyRound,
              title: "Create an API key",
              body: "Let your software send documents.",
            },
            {
              to: "/developers",
              icon: BookOpenText,
              title: "Integration guide",
              body: "Copy-paste examples for your stack.",
            },
          ].map((a) => (
            <Link key={a.to} to={a.to} className="block">
              <GlassCard lift className="flex items-center gap-4 p-5">
                <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-primary/20 text-accent ring-1 ring-primary/30">
                  <a.icon className="h-5 w-5" />
                </span>
                <div className="flex-1">
                  <p className="font-semibold">{a.title}</p>
                  <p className="text-sm text-muted-foreground">{a.body}</p>
                </div>
                <ArrowRight className="h-4 w-4 text-muted-foreground" />
              </GlassCard>
            </Link>
          ))}
        </div>
      </div>
    </>
  );
}
