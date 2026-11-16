import { createFileRoute, Link } from "@tanstack/react-router";
import { XCircle } from "lucide-react";
import { AppShell } from "@/components/fieldiq/AppShell";
import { GlassCard, GradientButton } from "@/components/fieldiq/ui";

// Stripe Checkout returns here when the user backs out (BILLING__CHECKOUT_CANCEL_URL).
export const Route = createFileRoute("/billing/cancel")({
  head: () => ({
    meta: [
      { title: "Checkout cancelled — FieldIQ" },
      { name: "description", content: "No change was made to your plan." },
    ],
  }),
  component: Cancelled,
});

function Cancelled() {
  return (
    <AppShell>
      <GlassCard className="mx-auto max-w-lg text-center hover:translate-y-0">
        <XCircle className="mx-auto h-12 w-12 text-accent" />
        <h1 className="mt-4 text-2xl font-bold">Checkout cancelled</h1>
        <p className="mt-2 text-muted-foreground">
          Nothing was charged and your plan is unchanged.
        </p>
        <Link to="/billing" className="mt-6 inline-block">
          <GradientButton>Back to billing</GradientButton>
        </Link>
      </GlassCard>
    </AppShell>
  );
}
