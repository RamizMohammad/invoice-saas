import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Check, Eye, EyeOff, Loader2, TriangleAlert } from "lucide-react";
import { toast } from "sonner";
import { Bear } from "@/components/bear/Bear";
import {
  Button,
  Field,
  inputClass,
  Logo,
  ThemeToggle,
} from "@/components/brand/ui";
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
  head: () => ({ meta: [{ title: "Log in to Bear Docs" }] }),
  component: Login,
});

const POINTS = {
  login: [
    "Your queue, reviews and exports are where you left them.",
    "Every value comes with the page it was read from.",
  ],
  signup: [
    "50 invoices a month on the free plan, no card needed.",
    "Invite your team and share one set of API keys.",
  ],
} as const;

function Login() {
  const { redirect, mode: initialMode } = Route.useSearch();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [mode, setMode] = useState<"login" | "signup">(initialMode ?? "login");
  const [busy, setBusy] = useState(false);
  const [show, setShow] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [caps, setCaps] = useState(false);
  const [form, setForm] = useState({
    email: "",
    password: "",
    name: "",
    organization_name: "",
  });
  const set =
    (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => {
      setError(null);
      setForm((f) => ({ ...f, [k]: e.target.value }));
    };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      if (mode === "signup") await api.auth.signup(form);
      else await api.auth.login(form.email, form.password);
      queryClient.clear();
      if (mode === "signup") toast.success("Account created");
      navigate({
        to: redirect ?? (mode === "signup" ? "/extract" : "/dashboard"),
      });
    } catch (err) {
      // Shown above the button, where the eye already is; a toast disappears before it's read.
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const signup = mode === "signup";

  return (
    <div className="grid min-h-screen bg-ledger lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      <aside className="ruled relative hidden flex-col justify-between overflow-hidden border-r border-rule bg-sheet px-12 py-10 [--rule-tint:rgb(255_255_255/3.5%)] lg:flex xl:px-16">
        <Link to="/" className="w-fit">
          <Logo />
        </Link>

        <div
          className="theme-paper relative mx-auto w-full max-w-sm bg-transparent py-12"
          aria-hidden
        >
          <div className="absolute inset-x-6 bottom-10 top-20 rotate-[-4deg] rounded-[3px] border border-rule bg-sheet shadow-sheet" />
          <div className="absolute inset-x-3 bottom-6 top-16 rotate-[2.5deg] rounded-[3px] border border-rule bg-sheet shadow-sheet" />
          <div className="relative mx-auto mt-16 rounded-[3px] border border-rule bg-sheet px-7 pb-8 pt-6 shadow-lift">
            <div className="flex items-baseline justify-between border-b border-rule pb-3">
              <span className="text-[13px] font-semibold text-ink">
                Tax invoice
              </span>
              <span className="font-mono text-[11px] text-pencil">
                SE/25-26/1741
              </span>
            </div>
            {[78, 62, 70, 48].map((w, i) => (
              <div
                key={i}
                className="mt-3.5 flex items-center justify-between gap-6"
              >
                <span
                  className="h-1.5 rounded-full bg-rule"
                  style={{ width: `${w}%` }}
                />
                <span className="h-1.5 w-10 rounded-full bg-rule-strong/70" />
              </div>
            ))}
            <div className="mt-5 flex items-center justify-between border-t border-rule pt-3">
              <span className="text-[12px] text-pencil">Total</span>
              <span className="tabular rounded-sm bg-highlight-wash px-1.5 font-mono text-[13px] font-medium text-ink">
                ₹11,800.00
              </span>
            </div>
          </div>
          <div className="absolute -right-12 top-0 w-36">
            <Bear
              pose={signup ? "upload" : "read"}

              glow={false}
            />
          </div>
        </div>

        <div>
          <h2 className="max-w-sm text-[28px] font-semibold leading-[1.15] tracking-[-0.015em] text-ink">
            {signup
              ? "Start with this month's pile."
              : "Back to your invoices."}
          </h2>
          <ul className="mt-5 space-y-2.5">
            {POINTS[mode].map((p) => (
              <li
                key={p}
                className="flex gap-2.5 text-[14px] leading-snug text-pencil"
              >
                <Check
                  className="mt-0.5 h-4 w-4 shrink-0 text-tick"
                  strokeWidth={2}
                />
                {p}
              </li>
            ))}
          </ul>
        </div>
      </aside>

      <main className="flex flex-col px-6 py-8 sm:px-10">
        <div className="flex items-center justify-between gap-3 lg:justify-end">
          <Link to="/" className="lg:hidden">
            <Logo />
          </Link>
          <p className="text-[13px] text-pencil">
            {signup ? "Have an account? " : "New to Bear Docs? "}
            <button
              type="button"
              onClick={() => {
                setError(null);
                setMode(signup ? "login" : "signup");
              }}
              className="font-medium text-plum underline-offset-4 hover:underline"
            >
              {signup ? "Log in" : "Create an account"}
            </button>
          </p>
          <ThemeToggle className="max-lg:hidden" />
        </div>

        <div className="flex flex-1 items-center justify-center py-12">
          <form onSubmit={submit} className="w-full max-w-[380px]">
            <h1 className="text-[28px] font-semibold tracking-[-0.015em] text-ink">
              {signup ? "Create your account" : "Log in"}
            </h1>
            <p className="mt-1.5 text-[14px] text-pencil">
              {signup
                ? "One account for your whole firm or finance team."
                : "Use the email you signed up with."}
            </p>

            <div className="mt-8 space-y-4">
              {signup && (
                <>
                  <Field label="Your name">
                    <input
                      className={inputClass}
                      required
                      value={form.name}
                      onChange={set("name")}
                      autoComplete="name"
                    />
                  </Field>
                  <Field label="Firm or company">
                    <input
                      className={inputClass}
                      required
                      value={form.organization_name}
                      onChange={set("organization_name")}
                      autoComplete="organization"
                      placeholder="Sharma & Associates"
                    />
                  </Field>
                </>
              )}
              <Field label="Work email">
                <input
                  className={inputClass}
                  type="email"
                  required
                  value={form.email}
                  onChange={set("email")}
                  autoComplete="email"
                  placeholder="you@company.in"
                />
              </Field>
              <Field
                label="Password"
                hint={signup ? "At least 10 characters." : undefined}
              >
                <div className="relative">
                  <input
                    className={cn(inputClass, "pr-10")}
                    type={show ? "text" : "password"}
                    required
                    minLength={signup ? 10 : undefined}
                    value={form.password}
                    onChange={set("password")}
                    onKeyUp={(e) => setCaps(e.getModifierState("CapsLock"))}
                    onBlur={() => setCaps(false)}
                    autoComplete={signup ? "new-password" : "current-password"}
                  />
                  <button
                    type="button"
                    onClick={() => setShow((v) => !v)}
                    aria-label={show ? "Hide password" : "Show password"}
                    className="absolute inset-y-0 right-0 grid w-10 place-items-center text-pencil hover:text-ink"
                  >
                    {show ? (
                      <EyeOff className="h-4 w-4" />
                    ) : (
                      <Eye className="h-4 w-4" />
                    )}
                  </button>
                </div>
              </Field>
              {caps && (
                <p className="-mt-2 text-[12.5px] text-pencil">
                  Caps Lock is on.
                </p>
              )}
            </div>

            {error && (
              <p
                role="alert"
                className="mt-5 flex items-start gap-2 rounded-md border border-stamp/30 bg-stamp-wash px-3 py-2.5 text-[13px] leading-snug text-ink"
              >
                <TriangleAlert className="mt-px h-4 w-4 shrink-0 text-stamp" />
                {error}
              </p>
            )}

            <Button
              type="submit"
              size="lg"
              disabled={busy}
              className="mt-7 w-full"
            >
              {busy && <Loader2 className="animate-spin" />}
              {signup ? "Create account" : "Log in"}
            </Button>
            {signup && (
              <p className="mt-4 text-center text-xs text-pencil">
                Free plan: 50 invoices a month. Upgrade any time.
              </p>
            )}
          </form>
        </div>
      </main>
    </div>
  );
}
