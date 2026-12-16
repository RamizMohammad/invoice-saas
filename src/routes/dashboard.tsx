import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { ArrowRight, Download, Upload } from "lucide-react";
import { Bear } from "@/components/bear/Bear";
import { AppShell, useSession, useUsage } from "@/components/brand/AppShell";
import { ActivityChart } from "@/components/brand/ActivityChart";
import { InvoiceTable } from "@/components/brand/InvoiceTable";
import { buttonClass } from "@/components/brand/ui";
import { api, type Extraction } from "@/lib/api";
import {
  checkLabel,
  fieldLabel,
  gstOf,
  headline,
  inr,
  inrShort,
  lowFields,
  needsReview,
  passedEveryCheck,
  relativeTime,
  supplierOf,
  supplierState,
  totalOf,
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

/** Minutes it takes to type one invoice into a ledger by hand: the basis of "time saved". */
const MINUTES_BY_HAND = 8;

function Figure({
  label,
  value,
  note,
}: {
  label: string;
  value: string;
  note?: string | undefined;
}) {
  return (
    <div className="sheet rounded-2xl px-5 py-4">
      <p className="text-[13px] text-pencil">{label}</p>
      <p className="tabular mt-1.5 font-display text-[30px] font-bold leading-none tracking-[-0.02em] text-ink">
        {value}
      </p>
      {note && <p className="mt-2 text-xs text-pencil">{note}</p>}
    </div>
  );
}

const busy = (e: Extraction) =>
  e.status === "queued" || e.status === "processing" || e.status === "pending";

/** What a person needs to know about this month, worked out from the latest invoices. */
function useMonth(items: Extraction[], since: string | undefined) {
  return useMemo(() => {
    const from = since
      ? new Date(since)
      : new Date(new Date().getFullYear(), new Date().getMonth(), 1);
    const month = items.filter((e) => new Date(e.created_at) >= from);
    const done = month.filter((e) => e.status === "completed" && e.result);
    let value = 0;
    let gst = 0;
    let gstSeen = 0;
    const suppliers = new Map<
      string,
      { name: string; state: string | null; count: number; value: number }
    >();
    const failedChecks = new Map<string, number>();
    for (const e of done) {
      const total = totalOf(e.result?.fields);
      if (total !== null) value += total;
      const tax = gstOf(e);
      if (tax !== null) {
        gst += tax;
        gstSeen += 1;
      }
      const name = supplierOf(e.result?.fields);
      if (name) {
        const key = name.toLowerCase();
        const row = suppliers.get(key) ?? {
          name,
          state: supplierState(e.result?.fields),
          count: 0,
          value: 0,
        };
        row.count += 1;
        row.value += total ?? 0;
        suppliers.set(key, row);
      }
      for (const c of e.result?.checks ?? [])
        if (!c.passed)
          failedChecks.set(c.code, (failedChecks.get(c.code) ?? 0) + 1);
    }
    return {
      count: month.length,
      done: done.length,
      value,
      gst,
      gstSeen,
      passed: done.filter(passedEveryCheck).length,
      checked: done.filter((e) => e.result?.checks?.length).length,
      suppliers: [...suppliers.values()]
        .sort((a, b) => b.value - a.value || b.count - a.count)
        .slice(0, 5),
      failedChecks: [...failedChecks.entries()]
        .sort((a, b) => b[1] - a[1])
        .slice(0, 5),
    };
  }, [items, since]);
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
    refetchInterval: (q) => (q.state.data?.items.some(busy) ? 2500 : false),
  });

  const all = activity.data?.items ?? [];
  const items = recent.data?.items ?? [];
  const u = usage.data;
  const month = useMonth(all, u?.period_start);
  const toReview = all.filter(needsReview);
  const failed = all.filter((e) => e.status === "failed");
  const attention = [...toReview, ...failed];
  const firstName = me?.user.name.split(" ")[0];
  const hours = (month.done * MINUTES_BY_HAND) / 60;
  const capped = activity.data?.next_cursor !== null && !!activity.data;
  const maxFail = Math.max(1, ...month.failedChecks.map(([, c]) => c));

  return (
    <>
      <div className="mb-6 flex flex-wrap items-end justify-between gap-6">
        <div>
          <p className="text-[14px] text-pencil">
            {me?.account.name ?? " "}
            {me &&
              `, ${new Date().toLocaleDateString("en-IN", { month: "long", year: "numeric" })}`}
          </p>
          <h1 className="mt-1 text-[34px] font-extrabold leading-none tracking-[-0.035em] md:text-[40px]">
            {greeting()}
            {firstName ? `, ${firstName}` : ""}
          </h1>
        </div>
        <div className="flex gap-2">
          <Link to="/documents" className={buttonClass("secondary")}>
            <Download /> Export this month
          </Link>
          <Link to="/extract" className={buttonClass("primary")}>
            <Upload /> Upload invoices
          </Link>
        </div>
      </div>

      {/* The bear's one ask of you: what is waiting, and where to start. */}
      <section className="band relative flex items-center gap-6 overflow-hidden px-7 py-6 md:px-9">
        <div className="min-w-0 flex-1">
          <h2 className="font-display text-[24px] font-bold leading-tight tracking-[-0.02em] text-white md:text-[28px]">
            {activity.isLoading
              ? "Checking your invoices…"
              : attention.length
                ? `${n(attention.length)} invoice${attention.length === 1 ? " is" : "s are"} waiting on you`
                : "Nothing is waiting on you"}
          </h2>
          <p className="mt-2 max-w-[62ch] text-[15px] leading-relaxed text-[#cdbfd1]">
            {attention.length
              ? [
                  toReview.length &&
                    `${n(toReview.length)} ha${toReview.length === 1 ? "s a value" : "ve values"} the bear wasn't sure about`,
                  failed.length && `${n(failed.length)} couldn't be read`,
                ]
                  .filter(Boolean)
                  .join(", and ") +
                `. ${month.passed ? `${n(month.passed)} this month passed every check.` : ""}`
              : month.done
                ? `Every invoice read this month passed its checks or was reviewed. ${n(month.done)} ready to export.`
                : "Upload this month's invoices and the bear reads and checks them for you."}
          </p>
          {attention[0] ? (
            <Link
              to="/documents/$id"
              params={{ id: attention[0].id }}
              className="mt-5 inline-flex h-10 items-center gap-2 rounded-full bg-highlight px-5 text-[14.5px] font-semibold text-[#1c1020] transition-transform hover:-translate-y-px"
            >
              Start with{" "}
              {headline(attention[0].result?.fields) ??
                attention[0].file.filename}
              <ArrowRight className="h-4 w-4" />
            </Link>
          ) : (
            <Link
              to="/extract"
              className="mt-5 inline-flex h-10 items-center gap-2 rounded-full bg-highlight px-5 text-[14.5px] font-semibold text-[#1c1020]"
            >
              Upload invoices
            </Link>
          )}
        </div>
        <Bear
          pose={attention.length ? "review" : "done"}
          glow={false}
          className="-my-4 hidden w-36 shrink-0 sm:block md:w-40"
        />
      </section>

      <div className="mt-4 grid grid-cols-2 gap-4 lg:grid-cols-5">
        <Figure
          label="Invoices read"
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
          label="Value of those invoices"
          value={activity.data ? inrShort(month.value) : "–"}
          note={capped ? "From the latest 100" : "Sum of invoice totals"}
        />
        <Figure
          label="GST on them"
          value={activity.data ? inrShort(month.gst) : "–"}
          note={
            month.gstSeen
              ? `From the line rates of ${n(month.gstSeen)} invoices`
              : "No line rates read yet"
          }
        />
        <Figure
          label="Passed every check"
          value={activity.data ? n(month.passed) : "–"}
          note={
            month.checked
              ? `${Math.round((month.passed / month.checked) * 100)}% of what was checked`
              : "Checks run on every invoice"
          }
        />
        <Figure
          label="Typing saved"
          value={
            activity.data
              ? hours >= 1
                ? `about ${Math.round(hours)} h`
                : `${Math.round(hours * 60)} min`
              : "–"
          }
          note={`At ${MINUTES_BY_HAND} minutes an invoice by hand`}
        />
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
        {activity.data ? (
          <ActivityChart items={all} capped={capped} />
        ) : (
          <div className="sheet h-[300px] animate-pulse rounded-2xl" />
        )}

        <section className="sheet overflow-hidden rounded-2xl">
          <header className="flex items-center justify-between px-6 pb-2 pt-5">
            <h2 className="font-display text-[19px] font-bold tracking-[-0.02em]">
              Waiting on you
            </h2>
            <Link
              to="/documents"
              className="text-[13px] font-medium text-plum underline-offset-4 hover:underline"
            >
              See all
            </Link>
          </header>
          {attention.length === 0 ? (
            <div className="flex items-center gap-4 px-6 pb-6 pt-2">
              <Bear pose="done" glow={false} className="w-16 shrink-0" />
              <p className="text-sm text-pencil">
                Nothing to check. Every recent invoice passed or was reviewed.
              </p>
            </div>
          ) : (
            <ul>
              {attention.slice(0, 5).map((e) => {
                const low = lowFields(e);
                const total = totalOf(e.result?.fields);
                return (
                  <li key={e.id} className="border-t border-rule">
                    <Link
                      to="/documents/$id"
                      params={{ id: e.id }}
                      className="flex items-start justify-between gap-4 px-6 py-3.5 transition-colors hover:bg-plum-wash/50"
                    >
                      <span className="min-w-0">
                        <span className="block truncate text-[14.5px] font-semibold">
                          {headline(e.result?.fields) ?? e.file.filename}
                          {supplierOf(e.result?.fields) && (
                            <span className="font-normal text-pencil">
                              {" "}
                              {supplierOf(e.result?.fields)}
                            </span>
                          )}
                        </span>
                        <span
                          className={cn(
                            "mt-0.5 block truncate text-[13px]",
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
                        </span>
                      </span>
                      <span className="shrink-0 text-right">
                        {total !== null && (
                          <span className="tabular block text-[14.5px] font-semibold">
                            {inr(total)}
                          </span>
                        )}
                        <span
                          className={cn(
                            "mt-1 inline-block rounded-full px-2.5 py-0.5 text-[12px] font-semibold",
                            e.status === "failed"
                              ? "bg-stamp-wash text-stamp"
                              : "bg-highlight text-[#1c1020]",
                          )}
                        >
                          {e.status === "failed"
                            ? "Couldn't read"
                            : `${low.length} to check`}
                        </span>
                        <span className="mt-1 block text-[12px] text-pencil">
                          {relativeTime(e.created_at)}
                        </span>
                      </span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <section className="sheet overflow-hidden rounded-2xl">
          <h2 className="px-6 pb-3 pt-5 font-display text-[19px] font-bold tracking-[-0.02em]">
            Top suppliers this month
          </h2>
          {month.suppliers.length === 0 ? (
            <p className="px-6 pb-6 text-sm text-pencil">
              Suppliers show up here once invoices are read.
            </p>
          ) : (
            <table className="w-full text-[14px]">
              <thead>
                <tr className="text-[12.5px] text-pencil">
                  <th scope="col" className="px-6 py-2 text-left font-medium">
                    Supplier
                  </th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">
                    Invoices
                  </th>
                  <th scope="col" className="px-6 py-2 text-right font-medium">
                    Value
                  </th>
                </tr>
              </thead>
              <tbody>
                {month.suppliers.map((r) => (
                  <tr key={r.name} className="border-t border-rule">
                    <td className="px-6 py-3">
                      <span className="block font-semibold">{r.name}</span>
                      {r.state && (
                        <span className="block text-[12.5px] text-pencil">
                          {r.state}
                        </span>
                      )}
                    </td>
                    <td className="tabular px-3 py-3 text-right">{r.count}</td>
                    <td className="tabular px-6 py-3 text-right font-semibold">
                      {inr(r.value)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>

        <section className="sheet rounded-2xl px-6 pb-6 pt-5">
          <h2 className="font-display text-[19px] font-bold tracking-[-0.02em]">
            Checks that failed most
          </h2>
          <p className="mt-0.5 text-[13px] text-pencil">
            Across {n(month.done)} invoices read this month
          </p>
          {month.failedChecks.length === 0 ? (
            <div className="mt-4 flex items-center gap-4">
              <Bear pose="done" glow={false} className="w-14 shrink-0" />
              <p className="text-sm text-pencil">
                No check has failed this month.
              </p>
            </div>
          ) : (
            <ul className="mt-4 space-y-3">
              {month.failedChecks.map(([code, count]) => (
                <li
                  key={code}
                  className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_2rem] items-center gap-3 text-[14px]"
                >
                  <span className="truncate">{checkLabel(code)}</span>
                  <span className="h-2 rounded-full bg-ledger">
                    <span
                      className="block h-2 rounded-full bg-stamp"
                      style={{ width: `${(count / maxFail) * 100}%` }}
                    />
                  </span>
                  <span className="tabular text-right font-semibold">
                    {count}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section className="sheet mt-4 overflow-hidden rounded-2xl">
        <header className="flex items-center justify-between px-6 py-4">
          <h2 className="font-display text-[19px] font-bold tracking-[-0.02em]">
            Recent invoices
          </h2>
          <Link
            to="/documents"
            className="inline-flex items-center gap-1 text-[13px] font-medium text-plum underline-offset-4 hover:underline"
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
              Upload a PDF or a photo of an invoice and the values show up here,
              checked.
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
    </>
  );
}
