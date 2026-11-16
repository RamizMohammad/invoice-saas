import { createFileRoute } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Check, ExternalLink } from "lucide-react";
import { toast } from "sonner";
import {
  AdminNote,
  AppShell,
  ErrorNote,
  PageHeader,
  UsageBar,
  useSession,
} from "@/components/fieldiq/AppShell";
import {
  GhostButton,
  GlassCard,
  GradientButton,
} from "@/components/fieldiq/ui";
import { api, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/fields";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/billing/")({
  head: () => ({
    meta: [
      { title: "Billing — FieldIQ" },
      { name: "description", content: "Your plan, upgrades and invoices." },
    ],
  }),
  component: Billing,
});

function Billing() {
  const { me, isAdmin } = useSession();
  const plans = useQuery({ queryKey: ["plans"], queryFn: api.billing.plans });
  const [busy, setBusy] = useState<string | null>(null);

  // Both return a Stripe-hosted URL; Stripe sends the user back to /billing/success or /billing/cancel.
  const go = async (what: string, fn: () => Promise<{ url: string }>) => {
    setBusy(what);
    try {
      window.location.assign((await fn()).url);
    } catch (e) {
      toast.error(errorMessage(e));
      setBusy(null);
    }
  };

  const u = me?.usage;
  return (
    <AppShell>
      <PageHeader
        title="Billing"
        description="Billing counts extraction requests, not pages: one run that returns data is one request. Failed runs and repeat uploads of the same file are free."
        actions={
          me?.plan.subscription_status && (
            <GhostButton
              className="py-2"
              disabled={!isAdmin || busy !== null}
              onClick={() => go("portal", api.billing.portal)}
            >
              <ExternalLink className="h-4 w-4" />{" "}
              {busy === "portal" ? "Opening…" : "Manage subscription"}
            </GhostButton>
          )
        }
      />
      <AdminNote />
      {me && u && (
        <GlassCard className="mb-8 hover:translate-y-0">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-sm text-muted-foreground">Current plan</p>
              <p className="text-2xl font-bold">{me.plan.display_name}</p>
              {me.plan.subscription_status && (
                <p className="mt-1 text-sm text-muted-foreground">
                  Subscription {me.plan.subscription_status}
                  {me.plan.cancel_at_period_end
                    ? " · cancels at period end"
                    : ""}
                </p>
              )}
            </div>
            <p className="text-sm text-muted-foreground">
              Period {formatDate(u.period_start)} – {formatDate(u.period_end)}
            </p>
          </div>
          <UsageBar
            used={u.requests_processed + u.requests_in_progress}
            limit={u.requests_limit}
            className="mt-5"
          />
        </GlassCard>
      )}
      <ErrorNote error={plans.error} />
      <div className="grid gap-4 md:grid-cols-3">
        {(plans.data?.items ?? []).map((p) => (
          <GlassCard
            key={p.name}
            className={cn(
              "flex flex-col hover:translate-y-0",
              p.current && "gradient-border",
            )}
          >
            <p className="text-lg font-semibold">{p.display_name}</p>
            <p className="mt-2 text-3xl font-bold">
              {p.monthly_requests === null
                ? "Unlimited"
                : p.monthly_requests.toLocaleString()}
            </p>
            <p className="text-sm text-muted-foreground">requests per month</p>
            <div className="mt-6 flex-1" />
            {p.current ? (
              <p className="flex items-center gap-2 text-sm font-semibold">
                <Check className="h-4 w-4" /> Your plan
              </p>
            ) : p.purchasable ? (
              <GradientButton
                disabled={!isAdmin || busy !== null}
                onClick={() => go(p.name, () => api.billing.checkout(p.name))}
              >
                {busy === p.name
                  ? "Opening checkout…"
                  : `Upgrade to ${p.display_name}`}
              </GradientButton>
            ) : (
              <p className="text-sm text-muted-foreground">
                Not available online. Contact us to switch.
              </p>
            )}
          </GlassCard>
        ))}
      </div>
      {plans.data && !plans.data.items.some((p) => p.purchasable) && (
        <p className="mt-6 text-sm text-muted-foreground">
          No plan can be bought online yet: the server has no Stripe prices
          configured (<code className="font-mono">BILLING__PLANS</code> with{" "}
          <code className="font-mono">stripe_price_id</code>, plus{" "}
          <code className="font-mono">BILLING__STRIPE_SECRET_KEY</code>).
        </p>
      )}
    </AppShell>
  );
}
