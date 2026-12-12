import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, BookOpenText, KeyRound, Upload } from "lucide-react";
import { Bear } from "@/components/bear/Bear";
import { AppShell, useSession, useUsage } from "@/components/brand/AppShell";
import { ActivityChart } from "@/components/brand/ActivityChart";
import { InvoiceTable } from "@/components/brand/InvoiceTable";
import { buttonClass } from "@/components/brand/ui";
import { api } from "@/lib/api";
import {
  headline,
  fieldLabel,
  lowFields,
  needsReview,
  relativeTime,
} from "@/lib/fields";
import { cn } from "@/lib/utils";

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
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

const n = (v: number) => v.toLocaleString("en-IN");

function Figure({
  label,
  value,
  note,
  tone,
}: {
  label: string;
  value: string;
  note?: string | undefined;
  tone?: "highlight" | undefined;
}) {
  return (
    <div className="px-6 py-5">
      <p className="text-[13px] text-pencil">{label}</p>
      <p
        className={cn(
          "tabular mt-1.5 w-fit text-[30px] font-semibold leading-none tracking-[-0.02em] text-ink",
          tone === "highlight" && "rounded-sm bg-highlight-wash px-1.5 -mx-1.5",
        )}
      >
        {value}
      </p>
      {note && <p className="mt-2 text-xs text-pencil">{note}</p>}
    </div>
  );
}

function Dashboard() {
  const { me } = useSession();
  const usage = useUsage();
  const activity = useQuery({
    queryKey: ["extractions", "activity"],
    queryFn: () => api.extractions.list({ limit: 100 }),
    staleTime: 60_000,
  });
  const recent = useQuery({
    queryKey: ["extractions", "recent"],
    queryFn: () => api.extractions.list({ limit: 10 }),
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
  const toReview = items.filter(needsReview);
  const failed = items.filter((e) => e.status === "failed");
  const working = items.filter(
    (e) =>
      e.status === "queued" ||
      e.status === "processing" ||
      e.status === "pending",
  ).length;
  const u = usage.data;
  const firstName = me?.user.name.split(" ")[0];
  const attention = [...toReview, ...failed];

  return (
    <>
      <div className="mb-8 flex flex-wrap items-end justify-between gap-6">
        <div>
          <p className="text-[14px] text-pencil">{me?.account.name ?? " "}</p>
          <h1 className="mt-1 text-[30px] font-semibold leading-tight tracking-[-0.015em] md:text-[34px]">
            {greeting()}
            {firstName ? `, ${firstName}` : ""}
          </h1>
        </div>
        <div className="flex gap-2">
          <Link to="/developers" className={buttonClass("secondary")}>
            Connect your software
          </Link>
          <Link to="/extract" className={buttonClass("primary")}>
            <Upload /> Upload invoices
          </Link>
        </div>
      </div>

      <div className="sheet grid grid-cols-2 divide-rule rounded-[10px] max-lg:[&>*:nth-child(-n+2)]:border-b max-lg:[&>*]:border-rule lg:grid-cols-4 lg:divide-x [&>*:nth-child(odd)]:max-lg:border-r">
        <Figure
          label="Invoices this month"
          value={u ? n(u.documents_used) : "–"}
          note={
            u?.documents_limit
              ? `of ${n(u.documents_limit)} on the ${u.plan} plan`
              : u
                ? `${u.plan} plan`
                : undefined
          }
        />
        <Figure
          label="Pages read"
          value={u ? n(u.pages_used) : "–"}
          note="this month"
        />
        <Figure
          label="In progress"
          value={recent.data ? n(working) : "–"}
          note={working ? "Updates every few seconds" : "Nothing in the queue"}
        />
        <Figure
          label="Waiting on you"
          value={recent.data ? n(attention.length) : "–"}
          note={
            attention.length ? "Low-confidence values or failures" : "All clear"
          }
          tone={attention.length ? "highlight" : undefined}
        />
      </div>

      <div className="mt-8 grid grid-cols-1 gap-8 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <section className="sheet overflow-hidden rounded-[10px]">
          <header className="flex items-center justify-between border-b border-rule px-6 py-4">
            <h2 className="text-[15px] font-semibold">Recent invoices</h2>
            <Link
              to="/documents"
              className="inline-flex items-center gap-1 text-[13px] font-medium text-plum hover:underline underline-offset-4"
            >
              All documents <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </header>
          {recent.isLoading ? (
            <div className="space-y-3 p-6">
              {[0, 1, 2, 3].map((i) => (
                <div key={i} className="h-9 animate-pulse rounded bg-ledger" />
              ))}
            </div>
          ) : items.length === 0 ? (
            <div className="flex flex-col items-center px-6 py-14 text-center">
              <Bear pose="upload" glow={false} className="w-28" />
              <p className="mt-5 font-medium">No invoices yet</p>
              <p className="mt-1 max-w-xs text-sm text-pencil">
                Upload a PDF or a photo of an invoice and the values show up
                here, checked.
              </p>
              <Link
                to="/extract"
                className={buttonClass("primary", "md", "mt-5")}
              >
                Upload your first invoice
              </Link>
            </div>
          ) : (
            <InvoiceTable items={items} />
          )}
        </section>

        <aside className="space-y-8">
          {activity.data && (
            <ActivityChart
              items={activity.data.items}
              capped={activity.data.next_cursor !== null}
            />
          )}
          <section>
            <h2 className="text-[15px] font-semibold">Waiting on you</h2>
            {attention.length === 0 ? (
              <div className="mt-3 flex items-center gap-4 rounded-[10px] border border-dashed border-rule-strong px-5 py-4">
                <Bear
                  pose="done"

                  glow={false}
                  className="w-14 shrink-0"
                />
                <p className="text-sm text-pencil">
                  Nothing to check. Every recent invoice passed or was reviewed.
                </p>
              </div>
            ) : (
              <ul className="mt-3 space-y-2">
                {attention.slice(0, 5).map((e) => {
                  const low = lowFields(e);
                  return (
                    <li key={e.id}>
                      <Link
                        to="/documents/$id"
                        params={{ id: e.id }}
                        className="block rounded-[10px] border border-rule bg-sheet px-4 py-3 transition-[border-color,box-shadow,transform] duration-200 hover:-translate-y-px hover:border-rule-strong hover:shadow-sheet"
                      >
                        <div className="flex items-baseline justify-between gap-3">
                          <span className="truncate text-[14px] font-medium">
                            {headline(e.result?.fields) ?? e.file.filename}
                          </span>
                          <span className="shrink-0 text-xs text-pencil">
                            {relativeTime(e.created_at)}
                          </span>
                        </div>
                        <p
                          className={cn(
                            "mt-1 truncate text-[13px]",
                            e.status === "failed"
                              ? "text-stamp"
                              : "text-pencil",
                          )}
                        >
                          {e.status === "failed"
                            ? (e.error?.message ?? "Couldn't read this file")
                            : `To check: ${low
                                .slice(0, 2)
                                .map(fieldLabel)
                                .join(
                                  ", ",
                                )}${low.length > 2 ? `, and ${low.length - 2} more` : ""}`}
                        </p>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          <section>
            <h2 className="text-[15px] font-semibold">
              Send invoices from your software
            </h2>
            <div className="mt-3 divide-y divide-rule rounded-[10px] border border-rule bg-sheet">
              {[
                {
                  to: "/api-keys",
                  icon: KeyRound,
                  title: "Create an API key",
                  body: "One key per system you connect.",
                },
                {
                  to: "/developers",
                  icon: BookOpenText,
                  title: "Read the integration guide",
                  body: "Upload, wait, fetch. Examples in curl, Python and Node.",
                },
              ].map((a) => (
                <Link
                  key={a.to}
                  to={a.to}
                  className="flex items-start gap-3 px-4 py-3.5 transition-colors first:rounded-t-[10px] last:rounded-b-[10px] hover:bg-ledger/70"
                >
                  <a.icon
                    className="mt-0.5 h-4 w-4 shrink-0 text-plum"
                    strokeWidth={1.75}
                  />
                  <span>
                    <span className="block text-[14px] font-medium">
                      {a.title}
                    </span>
                    <span className="block text-[13px] text-pencil">
                      {a.body}
                    </span>
                  </span>
                </Link>
              ))}
            </div>
          </section>
        </aside>
      </div>
    </>
  );
}
