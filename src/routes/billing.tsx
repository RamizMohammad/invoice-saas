import { createFileRoute } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Check, CreditCard, Loader2, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { Bear } from "@/components/bear/Bear";
import { AppShell, USAGE_KEY, useSession } from "@/components/brand/AppShell";
import {
  GhostButton,
  GlassCard,
  GradientButton,
  PageHeader,
} from "@/components/brand/ui";
import {
  api,
  errorMessage,
  type Billing,
  type RazorpayPayment,
  type SubscriptionCheckout,
} from "@/lib/api";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/billing")({
  head: () => ({ meta: [{ title: "Billing · Bear Docs" }] }),
  component: () => (
    <AppShell>
      <BillingPage />
    </AppShell>
  ),
});

const BILLING_KEY = ["billing"] as const;
const CHECKOUT_JS = "https://checkout.razorpay.com/v1/checkout.js";

type RazorpayCtor = new (options: Record<string, unknown>) => {
  open: () => void;
  on: (
    event: string,
    fn: (r: { error?: { description?: string } }) => void,
  ) => void;
};

/** Loads Razorpay Checkout once, on the first upgrade click. */
function loadCheckout(): Promise<RazorpayCtor> {
  const w = window as unknown as { Razorpay?: RazorpayCtor };
  if (w.Razorpay) return Promise.resolve(w.Razorpay);
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = CHECKOUT_JS;
    script.async = true;
    script.onload = () =>
      w.Razorpay
        ? resolve(w.Razorpay)
        : reject(new Error("Checkout failed to load"));
    script.onerror = () =>
      reject(
        new Error("Could not load Razorpay Checkout. Check your connection."),
      );
    document.body.appendChild(script);
  });
}

const title = (plan: string) => plan.charAt(0).toUpperCase() + plan.slice(1);
const docs = (n: number | null) =>
  n === null
    ? "Unlimited documents"
    : `${n.toLocaleString("en-IN")} documents / month`;

const STATUS: Record<string, string> = {
  active: "Active",
  authenticated: "Active",
  cancelling: "Ends at period end",
  pending: "Payment retrying",
  halted: "Payment failed",
  cancelled: "Cancelled",
  completed: "Ended",
  expired: "Expired",
};

function BillingPage() {
  const { me, isAdmin } = useSession();
  const queryClient = useQueryClient();
  const billing = useQuery({ queryKey: BILLING_KEY, queryFn: api.billing.get });
  const [busy, setBusy] = useState<string | null>(null);

  const settle = (next: Billing) => {
    queryClient.setQueryData(BILLING_KEY, next);
    queryClient.invalidateQueries({ queryKey: USAGE_KEY });
  };

  const openCheckout = (
    checkout: SubscriptionCheckout,
    Razorpay: RazorpayCtor,
  ) =>
    new Promise<void>((resolve) => {
      const rzp = new Razorpay({
        key: checkout.key_id,
        subscription_id: checkout.subscription_id,
        name: "Bear Docs",
        description: `${title(checkout.plan)} plan`,
        prefill: { name: me?.user.name, email: me?.user.email },
        notes: { plan: checkout.plan },
        theme: { color: "#f5b942" },
        handler: async (payment: RazorpayPayment) => {
          try {
            settle(await api.billing.verify(payment));
            toast.success(
              `You're on ${title(checkout.plan)} now. The bear approves.`,
            );
          } catch (err) {
            // The webhook still applies the payment; refresh shortly after.
            toast.error(errorMessage(err));
            setTimeout(
              () => queryClient.invalidateQueries({ queryKey: BILLING_KEY }),
              4000,
            );
          } finally {
            resolve();
          }
        },
        modal: { ondismiss: () => resolve() },
      });
      rzp.on("payment.failed", (r) => {
        toast.error(r.error?.description ?? "The payment did not go through.");
      });
      rzp.open();
    });

  const upgrade = async (plan: string) => {
    setBusy(plan);
    try {
      const [checkout, Razorpay] = await Promise.all([
        api.billing.subscribe(plan),
        loadCheckout(),
      ]);
      await openCheckout(checkout, Razorpay);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const cancel = async () => {
    if (
      !window.confirm(
        "Stop renewing? Your plan stays until the end of the period you paid for.",
      )
    )
      return;
    setBusy("cancel");
    try {
      settle(await api.billing.cancel());
      toast.success("Renewal stopped.");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const b = billing.data;
  const paid =
    b?.subscription_status === "active" ||
    b?.subscription_status === "authenticated";

  return (
    <>
      <PageHeader
        title="Billing"
        subtitle="Plans set how many documents your account can send each month. Payments are handled by Razorpay."
      />

      {billing.isLoading && (
        <GlassCard className="grid place-items-center py-16">
          <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
        </GlassCard>
      )}
      {billing.isError && (
        <GlassCard className="py-10 text-center text-muted-foreground">
          {errorMessage(billing.error)}
        </GlassCard>
      )}

      {b && (
        <div className="flex flex-col gap-6">
          <GlassCard className="flex flex-wrap items-center gap-6">
            <Bear
              pose={paid ? "done" : "read"}
              bubble="none"
              glow={paid}
              className="w-24 shrink-0"
            />
            <div className="min-w-0 flex-1">
              <p className="text-sm text-muted-foreground">Current plan</p>
              <p className="font-display text-3xl font-semibold">
                {title(b.plan)}
              </p>
              {b.subscription_status && (
                <p className="mt-1 text-sm text-muted-foreground">
                  {STATUS[b.subscription_status] ?? b.subscription_status}
                  {b.renews_at &&
                    (b.subscription_status === "cancelling"
                      ? ` · until ${new Date(b.renews_at).toLocaleDateString("en-IN")}`
                      : paid
                        ? ` · renews ${new Date(b.renews_at).toLocaleDateString("en-IN")}`
                        : "")}
                </p>
              )}
            </div>
            {isAdmin && paid && (
              <GhostButton onClick={cancel} disabled={busy !== null}>
                {busy === "cancel" && (
                  <Loader2 className="h-4 w-4 animate-spin" />
                )}
                Stop renewal
              </GhostButton>
            )}
          </GlassCard>

          {!b.enabled && (
            <GlassCard className="text-sm text-muted-foreground">
              Online payments are not set up on this server yet. Contact us to
              change your plan.
            </GlassCard>
          )}
          {b.enabled && me && !isAdmin && (
            <GlassCard className="text-sm text-muted-foreground">
              Only the owner or an admin of {me.account.name} can change the
              plan.
            </GlassCard>
          )}

          <div className="grid gap-4 md:grid-cols-3">
            {b.plans.map((p) => {
              const current = p.name === b.plan;
              return (
                <GlassCard
                  key={p.name}
                  className={cn(
                    "flex flex-col gap-4",
                    current && "border-gold/50 bg-gold/[0.05]",
                  )}
                >
                  <div className="flex items-center justify-between">
                    <h2 className="text-lg font-semibold">{title(p.name)}</h2>
                    {current && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-gold/15 px-3 py-1 text-xs font-semibold text-gold">
                        <Check className="h-3 w-3" /> Current
                      </span>
                    )}
                  </div>
                  <p className="text-muted-foreground">
                    {docs(p.monthly_documents)}
                  </p>
                  <div className="mt-auto">
                    {p.purchasable && !current && isAdmin && b.enabled && (
                      <GradientButton
                        className="w-full"
                        onClick={() => upgrade(p.name)}
                        disabled={busy !== null}
                      >
                        {busy === p.name ? (
                          <Loader2 className="h-4 w-4 animate-spin" />
                        ) : (
                          <Sparkles className="h-4 w-4" />
                        )}
                        Choose {title(p.name)}
                      </GradientButton>
                    )}
                  </div>
                </GlassCard>
              );
            })}
          </div>

          <p className="flex items-center gap-2 text-xs text-muted-foreground">
            <CreditCard className="h-3.5 w-3.5" /> Cards, UPI AutoPay and
            netbanking mandates through Razorpay. Bear Docs never sees your card
            details.
          </p>
        </div>
      )}
    </>
  );
}
