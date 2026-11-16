import { createFileRoute, Link } from "@tanstack/react-router";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { CheckCircle2 } from "lucide-react";
import { AppShell, ME_KEY } from "@/components/fieldiq/AppShell";
import { GlassCard, GradientButton } from "@/components/fieldiq/ui";

// Stripe Checkout returns here (BILLING__CHECKOUT_SUCCESS_URL). The plan itself changes
// when Stripe's webhook reaches the backend, which can take a few seconds.
export const Route = createFileRoute("/billing/success")({
  validateSearch: (s: Record<string, unknown>): { session_id?: string } =>
    typeof s["session_id"] === "string" ? { session_id: s["session_id"] } : {},
  head: () => ({
    meta: [
      { title: "Payment received — FieldIQ" },
      { name: "description", content: "Your subscription is being activated." },
    ],
  }),
  component: Success,
});

function Success() {
  const queryClient = useQueryClient();
  useEffect(() => {
    const timers = [2000, 6000, 15000].map((ms) =>
      setTimeout(() => queryClient.invalidateQueries({ queryKey: ME_KEY }), ms),
    );
    return () => timers.forEach(clearTimeout);
  }, [queryClient]);
  return (
    <AppShell>
      <GlassCard className="mx-auto max-w-lg text-center hover:translate-y-0">
        <CheckCircle2 className="mx-auto h-12 w-12 text-accent" />
        <h1 className="mt-4 text-2xl font-bold">Payment received</h1>
        <p className="mt-2 text-muted-foreground">
          Thanks! Your new plan shows up as soon as Stripe confirms it, usually
          within a few seconds.
        </p>
        <Link to="/billing" className="mt-6 inline-block">
          <GradientButton>Back to billing</GradientButton>
        </Link>
      </GlassCard>
    </AppShell>
  );
}
