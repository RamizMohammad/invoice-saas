import { createFileRoute } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Check, CreditCard, Loader2 } from "lucide-react";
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
import {
  AppShell,
  USAGE_KEY,
  useSession,
  useUsage,
} from "@/components/brand/AppShell";
import { Bear } from "@/components/bear/Bear";
import { Button, buttonClass, PageHeader } from "@/components/brand/ui";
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
  const usage = useUsage();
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
        theme: { color: "#6e2350" },
        handler: async (payment: RazorpayPayment) => {
          try {
            settle(await api.billing.verify(payment));
            toast.success(`You're on the ${title(checkout.plan)} plan`);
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
  const u = usage.data;
  const paid =
    b?.subscription_status === "active" ||
    b?.subscription_status === "authenticated";
  const date = (iso: string) =>
    new Date(iso).toLocaleDateString("en-IN", {
      day: "numeric",
      month: "long",
      year: "numeric",
    });
  const pct = u?.documents_limit
    ? Math.min(100, (u.documents_used / u.documents_limit) * 100)
    : 0;

  return (
    <>
      <PageHeader
        title="Billing and usage"
        subtitle="Your plan sets how many invoices the account can process each month. Payments go through Razorpay."
      />

      {billing.isLoading && (
        <div className="h-40 animate-pulse rounded-2xl bg-sheet" />
      )}
      {billing.isError && (
        <p className="rounded-2xl border border-stamp/30 bg-stamp-wash px-6 py-5 text-sm text-stamp">
          {errorMessage(billing.error)}
        </p>
      )}

      {b && (
        <div className="space-y-10">
          <section className="sheet grid rounded-2xl md:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)] md:divide-x md:divide-rule">
            <div className="p-6">
              <p className="text-[13px] text-pencil">Current plan</p>
              <p className="mt-1 font-display text-[30px] font-bold leading-tight tracking-[-0.02em]">
                {title(b.plan)}
              </p>
              <p className="mt-1.5 text-[13px] text-pencil">
                {b.subscription_status
                  ? `${STATUS[b.subscription_status] ?? b.subscription_status}${
                      b.renews_at
                        ? b.subscription_status === "cancelling"
                          ? `, until ${date(b.renews_at)}`
                          : paid
                            ? `, renews ${date(b.renews_at)}`
                            : ""
                        : ""
                    }`
                  : "No subscription. The free plan doesn't renew or charge."}
              </p>
              {isAdmin && paid && (
                <AlertDialog>
                  <AlertDialogTrigger asChild>
                    <Button
                      variant="secondary"
                      size="sm"
                      className="mt-5"
                      disabled={busy !== null}
                    >
                      {busy === "cancel" && (
                        <Loader2 className="animate-spin" />
                      )}
                      Stop renewal
                    </Button>
                  </AlertDialogTrigger>
                  <AlertDialogContent>
                    <AlertDialogHeader>
                      <AlertDialogTitle>
                        Stop renewing the {title(b.plan)} plan?
                      </AlertDialogTitle>
                      <AlertDialogDescription>
                        You keep the plan until the end of the period you've
                        paid for
                        {b.renews_at ? ` (${date(b.renews_at)})` : ""}. After
                        that the account moves to the free plan.
                      </AlertDialogDescription>
                    </AlertDialogHeader>
                    <AlertDialogFooter>
                      <AlertDialogCancel>Keep renewing</AlertDialogCancel>
                      <AlertDialogAction
                        onClick={cancel}
                        className={buttonClass("danger")}
                      >
                        Stop renewal
                      </AlertDialogAction>
                    </AlertDialogFooter>
                  </AlertDialogContent>
                </AlertDialog>
              )}
            </div>
            <div className="border-t border-rule p-6 md:border-t-0">
              <p className="text-[13px] text-pencil">
                This month
                {u
                  ? `, ${new Date(u.period_start).toLocaleDateString("en-IN", { day: "numeric", month: "short" })} to ${new Date(u.period_end).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}`
                  : ""}
              </p>
              <p className="tabular mt-1 font-display text-[30px] font-bold leading-tight tracking-[-0.02em]">
                {u ? u.documents_used.toLocaleString("en-IN") : "–"}
                {u?.documents_limit != null && (
                  <span className="text-[17px] font-normal text-pencil">
                    {" "}
                    of {u.documents_limit.toLocaleString("en-IN")} invoices
                  </span>
                )}
              </p>
              {u && (
                <>
                  <div className="mt-3 h-2 overflow-hidden rounded-full bg-rule">
                    <div
                      className={cn(
                        "h-full rounded-full bg-plum",
                        pct > 90 && "bg-stamp",
                      )}
                      style={{ width: `${u.documents_limit ? pct : 100}%` }}
                    />
                  </div>
                  <p className="mt-2 text-[13px] text-pencil">
                    {u.documents_remaining === null
                      ? "No monthly limit."
                      : `${u.documents_remaining.toLocaleString("en-IN")} left. ${u.pages_used.toLocaleString("en-IN")} pages read so far.`}
                  </p>
                </>
              )}
            </div>
          </section>

          {u && u.documents_used > 0 && (
            <section className="band flex items-center gap-5 px-6 py-4">
              <Bear pose="done" glow={false} className="-my-3 w-20 shrink-0" />
              <div>
                <p className="font-display text-[19px] font-bold tracking-[-0.02em] text-white">
                  About {Math.max(1, Math.round((u.documents_used * 8) / 60))}{" "}
                  hour
                  {Math.round((u.documents_used * 8) / 60) > 1 ? "s" : ""} of
                  typing saved this month
                </p>
                <p className="mt-1 text-[14px] text-[#cdbfd1]">
                  {u.documents_used.toLocaleString("en-IN")} invoices read, at
                  about 8 minutes each to type by hand.
                </p>
              </div>
            </section>
          )}

          <section>
            <h2 className="font-display text-[22px] font-bold tracking-[-0.02em]">
              Plans
            </h2>
            {!b.enabled ? (
              <p className="mt-1 text-[13px] text-pencil">
                Online payments aren't set up on this server yet. Write to us to
                change your plan.
              </p>
            ) : (
              me &&
              !isAdmin && (
                <p className="mt-1 text-[13px] text-pencil">
                  Only the owner or an admin of {me.account.name} can change the
                  plan.
                </p>
              )
            )}
            <div className="sheet mt-4 grid divide-y divide-rule overflow-hidden rounded-2xl md:grid-cols-3 md:divide-x md:divide-y-0">
              {b.plans.map((p) => {
                const current = p.name === b.plan;
                return (
                  <div
                    key={p.name}
                    className={cn(
                      "relative flex flex-col p-6",
                      current && "bg-plum-wash/40",
                    )}
                  >
                    {current && (
                      <span
                        className="absolute inset-x-0 top-0 h-[3px] bg-plum"
                        aria-hidden
                      />
                    )}
                    <div className="flex items-baseline justify-between gap-3">
                      <h3 className="text-[17px] font-semibold">
                        {title(p.name)}
                      </h3>
                      {current && (
                        <span className="inline-flex items-center gap-1 text-[12.5px] font-medium text-plum-deep">
                          <Check className="h-3.5 w-3.5" /> Your plan
                        </span>
                      )}
                    </div>
                    <p className="tabular mt-3 text-[24px] font-semibold tracking-[-0.01em]">
                      {p.monthly_documents === null
                        ? "Unlimited"
                        : p.monthly_documents.toLocaleString("en-IN")}
                    </p>
                    <p className="text-[13px] text-pencil">invoices a month</p>
                    <div className="mt-6 pt-1">
                      {p.purchasable && !current && isAdmin && b.enabled ? (
                        <Button
                          variant={current ? "secondary" : "primary"}
                          className="w-full"
                          onClick={() => upgrade(p.name)}
                          disabled={busy !== null}
                        >
                          {busy === p.name && (
                            <Loader2 className="animate-spin" />
                          )}
                          Switch to {title(p.name)}
                        </Button>
                      ) : (
                        <span className="block h-10" aria-hidden />
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
            <p className="mt-4 flex items-center gap-2 text-[12.5px] text-pencil">
              <CreditCard className="h-3.5 w-3.5" /> Cards, UPI AutoPay and
              netbanking mandates through Razorpay. Your card details never
              reach Bear Docs.
            </p>
          </section>
        </div>
      )}
    </>
  );
}
