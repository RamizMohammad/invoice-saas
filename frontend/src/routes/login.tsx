import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Logo } from "@/components/fieldiq/Geometric";
import { GlassCard, GradientButton } from "@/components/fieldiq/ui";
import { api, errorMessage, isLoggedIn } from "@/lib/api";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/login")({
  validateSearch: (
    search: Record<string, unknown>,
  ): { redirect?: string; mode?: "login" | "signup" } => ({
    ...(typeof search["redirect"] === "string" &&
    search["redirect"].startsWith("/")
      ? { redirect: search["redirect"] }
      : {}),
    ...(search["mode"] === "signup" ? { mode: "signup" as const } : {}),
  }),
  head: () => ({
    meta: [
      { title: "Log in — FieldIQ" },
      { name: "description", content: "Log in or create a FieldIQ account." },
    ],
  }),
  component: Login,
});

const input =
  "w-full rounded-full border border-input bg-transparent px-4 py-2.5 text-sm outline-none focus:border-ring";

function Login() {
  const search = Route.useSearch();
  const navigate = useNavigate();
  const [mode, setMode] = useState<"login" | "signup">(search.mode ?? "login");
  const [form, setForm] = useState({
    email: "",
    password: "",
    name: "",
    organization_name: "",
  });
  const [busy, setBusy] = useState(false);
  // Already signed in: go straight to the app.
  useEffect(() => {
    if (isLoggedIn())
      navigate({ to: search.redirect ?? "/extract", replace: true });
  }, [navigate, search.redirect]);
  const set =
    (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
      setForm({ ...form, [k]: e.target.value });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      if (mode === "signup") await api.auth.signup(form);
      else await api.auth.login({ email: form.email, password: form.password });
      navigate({ to: search.redirect ?? "/extract" });
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid min-h-screen place-items-center px-4 py-10 grid-lines">
      <div className="w-full max-w-md">
        <Link to="/" className="mb-8 flex justify-center">
          <Logo />
        </Link>
        <GlassCard className="hover:translate-y-0">
          <div className="mb-6 flex gap-2 rounded-full bg-secondary p-1 text-sm">
            {(["login", "signup"] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setMode(m)}
                aria-pressed={mode === m}
                className={cn(
                  "flex-1 rounded-full px-4 py-2 font-semibold transition",
                  mode === m
                    ? "bg-brand text-primary-foreground"
                    : "text-secondary-foreground/70 hover:text-secondary-foreground",
                )}
              >
                {m === "login" ? "Log in" : "Sign up"}
              </button>
            ))}
          </div>
          <form onSubmit={submit} className="space-y-3">
            {mode === "signup" && (
              <>
                <input
                  required
                  value={form.name}
                  onChange={set("name")}
                  placeholder="Your name"
                  aria-label="Your name"
                  autoComplete="name"
                  className={input}
                />
                <input
                  required
                  value={form.organization_name}
                  onChange={set("organization_name")}
                  placeholder="Organization"
                  aria-label="Organization"
                  autoComplete="organization"
                  className={input}
                />
              </>
            )}
            <input
              required
              type="email"
              value={form.email}
              onChange={set("email")}
              placeholder="Email"
              aria-label="Email"
              autoComplete="email"
              className={input}
            />
            <input
              required
              type="password"
              value={form.password}
              onChange={set("password")}
              placeholder="Password"
              aria-label="Password"
              autoComplete={
                mode === "signup" ? "new-password" : "current-password"
              }
              className={input}
            />
            <GradientButton
              type="submit"
              disabled={busy}
              className="mt-2 w-full"
            >
              {busy
                ? "Please wait…"
                : mode === "login"
                  ? "Log in"
                  : "Create account"}
            </GradientButton>
          </form>
        </GlassCard>
      </div>
    </div>
  );
}
