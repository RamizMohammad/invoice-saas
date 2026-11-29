import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Eye, EyeOff, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Bear, PeekingBear } from "@/components/bear/Bear";
import { GradientButton, Logo } from "@/components/brand/ui";
import { api, errorMessage } from "@/lib/api";
import { cn } from "@/lib/utils";

type Search = {
  redirect?: string | undefined;
  mode?: "login" | "signup" | undefined;
};

export const Route = createFileRoute("/login")({
  validateSearch: (s: Record<string, unknown>): Search => ({
    redirect:
      typeof s["redirect"] === "string" && s["redirect"].startsWith("/")
        ? s["redirect"]
        : undefined,
    mode: s["mode"] === "signup" ? "signup" : undefined,
  }),
  head: () => ({ meta: [{ title: "Log in · Bear Docs" }] }),
  component: Login,
});

function Field({
  label,
  hint,
  ...input
}: React.InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  hint?: string | undefined;
}) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-sm font-medium">{label}</span>
      <input
        {...input}
        className="w-full rounded-xl border border-white/12 bg-white/[0.05] px-4 py-3 outline-none transition placeholder:text-muted-foreground/60 focus:border-accent/60 focus:bg-white/[0.08] focus:ring-4 focus:ring-primary/20"
      />
      {hint && (
        <span className="mt-1 block text-xs text-muted-foreground">{hint}</span>
      )}
    </label>
  );
}

function Login() {
  const { redirect, mode: initialMode } = Route.useSearch();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [mode, setMode] = useState<"login" | "signup">(initialMode ?? "login");
  const [busy, setBusy] = useState(false);
  const [show, setShow] = useState(false);
  const [form, setForm] = useState({
    email: "",
    password: "",
    name: "",
    organization_name: "",
  });
  const set =
    (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
      setForm((f) => ({ ...f, [k]: e.target.value }));

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      if (mode === "signup") await api.auth.signup(form);
      else await api.auth.login(form.email, form.password);
      queryClient.clear();
      toast.success(
        mode === "signup"
          ? "Account created. The bear is ready."
          : "Welcome back!",
      );
      navigate({
        to: redirect ?? (mode === "signup" ? "/extract" : "/dashboard"),
      });
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grain relative grid min-h-screen lg:grid-cols-[1fr_1.1fr]">
      <div className="relative hidden overflow-hidden border-r hairline lg:flex lg:flex-col lg:justify-between lg:p-12">
        <div
          aria-hidden
          className="animate-aurora absolute -left-20 top-20 h-[30rem] w-[30rem] rounded-full bg-primary/30 blur-[120px]"
        />
        <Link to="/" className="relative">
          <Logo />
        </Link>
        <div className="relative">
          <Bear
            pose={mode === "signup" ? "upload" : "read"}
            say={
              mode === "signup"
                ? "A new desk! Where do I put these?"
                : "Your documents missed you."
            }
            bubble="right"
            className="w-72"
          />
          <h2 className="mt-10 max-w-md font-display text-4xl font-semibold leading-tight">
            {mode === "signup" ? (
              <>
                Fifty documents free,{" "}
                <span className="text-gold">every month.</span>
              </>
            ) : (
              <>
                Back to the <span className="text-gold">pile.</span>
              </>
            )}
          </h2>
        </div>
        <p className="relative text-sm text-muted-foreground">
          GST invoices · Bank statements · Payment advice
        </p>
      </div>

      <div className="relative z-10 flex items-center justify-center px-6 py-16">
        <div className="w-full max-w-md">
          <Link to="/" className="mb-10 inline-block lg:hidden">
            <Logo />
          </Link>
          <div className="relative">
            <PeekingBear className="-top-[4.1rem] right-8 h-[4.4rem] w-28" />
            <form
              onSubmit={submit}
              className="glass-strong relative space-y-5 rounded-3xl p-8"
            >
              <div className="flex rounded-full bg-white/[0.06] p-1 text-sm font-semibold">
                {(["login", "signup"] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => setMode(m)}
                    className={cn(
                      "flex-1 rounded-full py-2 transition",
                      mode === m
                        ? "bg-secondary text-secondary-foreground shadow"
                        : "text-muted-foreground",
                    )}
                  >
                    {m === "login" ? "Log in" : "Create account"}
                  </button>
                ))}
              </div>
              <div>
                <h1 className="font-display text-3xl font-semibold">
                  {mode === "login" ? "Welcome back" : "Set up your desk"}
                </h1>
                <p className="mt-1 text-sm text-muted-foreground">
                  {mode === "login"
                    ? "Log in to your Bear Docs account."
                    : "One account for your whole team."}
                </p>
              </div>
              {mode === "signup" && (
                <>
                  <Field
                    label="Your name"
                    required
                    value={form.name}
                    onChange={set("name")}
                    autoComplete="name"
                  />
                  <Field
                    label="Firm or company"
                    required
                    value={form.organization_name}
                    onChange={set("organization_name")}
                    autoComplete="organization"
                    placeholder="Sharma & Associates"
                  />
                </>
              )}
              <Field
                label="Email"
                type="email"
                required
                value={form.email}
                onChange={set("email")}
                autoComplete="email"
                placeholder="you@company.in"
              />
              <div className="relative">
                <Field
                  label="Password"
                  type={show ? "text" : "password"}
                  required
                  minLength={mode === "signup" ? 10 : undefined}
                  value={form.password}
                  onChange={set("password")}
                  autoComplete={
                    mode === "signup" ? "new-password" : "current-password"
                  }
                  hint={
                    mode === "signup" ? "At least 10 characters." : undefined
                  }
                />
                <button
                  type="button"
                  onClick={() => setShow((v) => !v)}
                  aria-label={show ? "Hide password" : "Show password"}
                  className="absolute right-3 top-[2.35rem] grid h-7 w-7 place-items-center rounded-full text-muted-foreground hover:text-foreground"
                >
                  {show ? (
                    <EyeOff className="h-4 w-4" />
                  ) : (
                    <Eye className="h-4 w-4" />
                  )}
                </button>
              </div>
              <GradientButton
                type="submit"
                disabled={busy}
                className="w-full py-3.5 text-base"
              >
                {busy && <Loader2 className="h-4 w-4 animate-spin" />}
                {mode === "login" ? "Log in" : "Create account"}
              </GradientButton>
            </form>
          </div>
        </div>
      </div>
    </div>
  );
}
