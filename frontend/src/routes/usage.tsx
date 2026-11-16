import { createFileRoute } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AppShell,
  EmptyState,
  ErrorNote,
  PageHeader,
  UsageBar,
} from "@/components/fieldiq/AppShell";
import { GlassCard } from "@/components/fieldiq/ui";
import { api } from "@/lib/api";
import { formatDate, humanize } from "@/lib/fields";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/usage")({
  head: () => ({
    meta: [
      { title: "Usage — FieldIQ" },
      {
        name: "description",
        content: "Extraction requests, pages and cost over time.",
      },
    ],
  }),
  component: UsagePage,
});

const RANGES = [7, 30, 90] as const;
const SERIES_COLORS = [
  "var(--secondary)",
  "var(--gold)",
  "var(--accent)",
  "var(--primary)",
];

function UsagePage() {
  const [days, setDays] = useState<(typeof RANGES)[number]>(30);
  const range = useMemo(() => {
    const end = new Date();
    return {
      start: new Date(end.getTime() - days * 86_400_000).toISOString(),
      end: end.toISOString(),
    };
  }, [days]);
  const usage = useQuery({
    queryKey: ["usage", days],
    queryFn: () => api.usage(range),
  });
  const rows = usage.data?.breakdown ?? [];

  // One bar per day, stacked by document type.
  const types = [...new Set(rows.map((r) => r.doc_type ?? "other"))];
  const chart = useMemo(() => {
    const byDay = new Map<string, Record<string, number | string>>();
    for (const r of rows) {
      const d = byDay.get(r.day) ?? { day: r.day };
      const k = r.doc_type ?? "other";
      d[k] = ((d[k] as number | undefined) ?? 0) + r.runs;
      byDay.set(r.day, d);
    }
    return [...byDay.values()].sort((a, b) =>
      String(a["day"]).localeCompare(String(b["day"])),
    );
  }, [rows]);
  const totals = rows.reduce(
    (t, r) => ({
      runs: t.runs + r.runs,
      pages: t.pages + r.pages,
      tokens: t.tokens + r.input_tokens + r.output_tokens,
      cost: t.cost + r.cost_usd,
    }),
    { runs: 0, pages: 0, tokens: 0, cost: 0 },
  );
  const p = usage.data?.current_period;

  return (
    <AppShell>
      <PageHeader
        title="Usage"
        description="Runs that reached an engine, by day, engine and document type."
        actions={
          <div className="glass flex gap-1 rounded-full p-1">
            {RANGES.map((r) => (
              <button
                key={r}
                aria-pressed={r === days}
                onClick={() => setDays(r)}
                className={cn(
                  "rounded-full px-4 py-1.5 text-sm",
                  r === days
                    ? "bg-secondary font-semibold text-secondary-foreground"
                    : "text-muted-foreground",
                )}
              >
                {r} days
              </button>
            ))}
          </div>
        }
      />
      <ErrorNote error={usage.error} />
      {p && (
        <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Stat
            label="Requests this period"
            value={p.requests_processed}
            note={`${p.requests_in_progress} in progress`}
          />
          <Stat
            label="Remaining"
            value={p.requests_remaining ?? "∞"}
            note={
              p.requests_limit === null ? "no limit" : `of ${p.requests_limit}`
            }
          />
          <Stat
            label="Documents"
            value={p.documents_processed}
            note="this period"
          />
          <Stat
            label="Pages"
            value={p.pages_processed}
            note="for reference; billing counts requests"
          />
        </div>
      )}
      {p && (
        <GlassCard className="mb-6 hover:translate-y-0">
          <p className="text-sm text-muted-foreground">
            Billing period {formatDate(p.period_start)} –{" "}
            {formatDate(p.period_end)}
          </p>
          <UsageBar
            used={p.requests_processed + p.requests_in_progress}
            limit={p.requests_limit}
            className="mt-3"
          />
        </GlassCard>
      )}

      {usage.isPending ? (
        <div className="glass h-72 animate-pulse rounded-2xl" />
      ) : !rows.length ? (
        <EmptyState title={`No runs in the last ${days} days`}>
          Runs appear here once an extraction reaches an engine.
        </EmptyState>
      ) : (
        <>
          <GlassCard className="mb-6 hover:translate-y-0">
            <p className="mb-4 font-semibold">Runs per day</p>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chart}>
                  <CartesianGrid
                    strokeDasharray="3 3"
                    stroke="var(--border)"
                    vertical={false}
                  />
                  <XAxis
                    dataKey="day"
                    stroke="var(--muted-foreground)"
                    fontSize={12}
                    tickLine={false}
                  />
                  <YAxis
                    allowDecimals={false}
                    stroke="var(--muted-foreground)"
                    fontSize={12}
                    tickLine={false}
                    width={32}
                  />
                  <Tooltip
                    contentStyle={{
                      background: "var(--popover)",
                      color: "var(--popover-foreground)",
                      borderRadius: 12,
                      border: "none",
                    }}
                  />
                  {types.map((t, i) => (
                    <Bar
                      key={t}
                      dataKey={t}
                      name={humanize(t)}
                      stackId="runs"
                      fill={SERIES_COLORS[i % SERIES_COLORS.length]}
                      radius={i === types.length - 1 ? [6, 6, 0, 0] : 0}
                    />
                  ))}
                </BarChart>
              </ResponsiveContainer>
            </div>
          </GlassCard>
          <div className="relative glass overflow-x-auto rounded-2xl">
            <table className="w-full min-w-[640px] text-sm">
              <thead>
                <tr className="border-b border-border text-left font-mono text-xs uppercase tracking-widest text-muted-foreground">
                  <th className="px-4 py-3">Day</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Engine</th>
                  <th className="px-4 py-3 text-right">Runs</th>
                  <th className="px-4 py-3 text-right">Pages</th>
                  <th className="px-4 py-3 text-right">Tokens</th>
                  <th className="px-4 py-3 text-right">Cost (USD)</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={i} className="border-b border-border/50">
                    <td className="px-4 py-2">{r.day}</td>
                    <td className="px-4 py-2">{humanize(r.doc_type ?? "—")}</td>
                    <td className="px-4 py-2 font-mono">{r.engine ?? "—"}</td>
                    <td className="px-4 py-2 text-right">{r.runs}</td>
                    <td className="px-4 py-2 text-right">{r.pages}</td>
                    <td className="px-4 py-2 text-right">
                      {(r.input_tokens + r.output_tokens).toLocaleString()}
                    </td>
                    <td className="px-4 py-2 text-right">
                      {r.cost_usd.toFixed(4)}
                    </td>
                  </tr>
                ))}
                <tr className="font-semibold">
                  <td className="px-4 py-3" colSpan={3}>
                    Total
                  </td>
                  <td className="px-4 py-3 text-right">{totals.runs}</td>
                  <td className="px-4 py-3 text-right">{totals.pages}</td>
                  <td className="px-4 py-3 text-right">
                    {totals.tokens.toLocaleString()}
                  </td>
                  <td className="px-4 py-3 text-right">
                    {totals.cost.toFixed(4)}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </>
      )}
    </AppShell>
  );
}

function Stat({
  label,
  value,
  note,
}: {
  label: string;
  value: number | string;
  note: string;
}) {
  return (
    <GlassCard className="hover:translate-y-0">
      <p className="text-sm text-muted-foreground">{label}</p>
      <p className="mt-1 text-3xl font-bold">
        {typeof value === "number" ? value.toLocaleString() : value}
      </p>
      <p className="mt-1 text-xs text-muted-foreground">{note}</p>
    </GlassCard>
  );
}
