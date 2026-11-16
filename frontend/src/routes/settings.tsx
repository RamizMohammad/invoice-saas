import { createFileRoute, Link } from "@tanstack/react-router";
import {
  AppShell,
  PageHeader,
  UsageBar,
  useSession,
} from "@/components/fieldiq/AppShell";
import { GhostButton, GlassCard } from "@/components/fieldiq/ui";
import { formatDate, humanize } from "@/lib/fields";

export const Route = createFileRoute("/settings")({
  head: () => ({
    meta: [
      { title: "Settings — FieldIQ" },
      { name: "description", content: "Your profile, organization and plan." },
    ],
  }),
  component: Settings,
});

function Settings() {
  const { me } = useSession();
  return (
    <AppShell>
      <PageHeader
        title="Settings"
        description="Your account as the API sees it. Changing your name, email or password, and inviting teammates, are not available yet: the backend has no routes for them."
      />
      {!me ? (
        <div className="glass h-40 animate-pulse rounded-2xl" />
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          <GlassCard className="hover:translate-y-0">
            <p className="mb-4 font-semibold">Profile</p>
            <dl className="space-y-3 text-sm">
              <Item k="Name" v={me.user.name} />
              <Item k="Email" v={me.user.email} />
              <Item k="Role" v={humanize(me.user.role)} />
              <Item k="User ID" v={me.user.id} mono />
            </dl>
          </GlassCard>
          <GlassCard className="hover:translate-y-0">
            <p className="mb-4 font-semibold">Organization</p>
            <dl className="space-y-3 text-sm">
              <Item k="Name" v={me.tenant.name} />
              <Item k="Status" v={humanize(me.tenant.status)} />
              <Item k="Tenant ID" v={me.tenant.id} mono />
            </dl>
          </GlassCard>
          <GlassCard className="hover:translate-y-0 md:col-span-2">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <p className="font-semibold">Plan: {me.plan.display_name}</p>
                <p className="mt-1 text-sm text-muted-foreground">
                  {me.plan.monthly_requests === null
                    ? "Unlimited requests"
                    : `${me.plan.monthly_requests.toLocaleString()} requests per month`}
                  {me.plan.subscription_status
                    ? ` · subscription ${me.plan.subscription_status}`
                    : ""}
                </p>
                <p className="mt-1 text-sm text-muted-foreground">
                  Period {formatDate(me.usage.period_start)} –{" "}
                  {formatDate(me.usage.period_end)}
                </p>
              </div>
              <div className="flex gap-2">
                <Link to="/billing">
                  <GhostButton className="py-2">Billing</GhostButton>
                </Link>
                <Link to="/usage">
                  <GhostButton className="py-2">Usage</GhostButton>
                </Link>
              </div>
            </div>
            <UsageBar
              used={me.usage.requests_processed + me.usage.requests_in_progress}
              limit={me.usage.requests_limit}
              className="mt-5"
            />
          </GlassCard>
        </div>
      )}
    </AppShell>
  );
}

function Item({ k, v, mono }: { k: string; v: string; mono?: boolean }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="text-muted-foreground">{k}</dt>
      <dd
        className={
          mono ? "break-all text-right font-mono text-xs" : "text-right"
        }
      >
        {v}
      </dd>
    </div>
  );
}
