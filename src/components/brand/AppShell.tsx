import { Link, useNavigate, useRouterState } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import {
  BookOpenText,
  FileStack,
  Gauge,
  CreditCard,
  KeyRound,
  LogOut,
  Menu,
  ScanLine,
  Users,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { Bear, useIdle } from "@/components/bear/Bear";
import { Logo } from "@/components/brand/ui";
import {
  api,
  errorMessage,
  isLoggedIn,
  setUnauthorizedHandler,
  type Me,
} from "@/lib/api";
import { cn } from "@/lib/utils";

const NAV = [
  { to: "/dashboard", label: "Overview", icon: Gauge },
  { to: "/extract", label: "New extraction", icon: ScanLine },
  { to: "/documents", label: "Documents", icon: FileStack },
  { to: "/developers", label: "Developers", icon: BookOpenText },
  { to: "/api-keys", label: "API keys", icon: KeyRound },
  { to: "/team", label: "Team", icon: Users },
  { to: "/billing", label: "Billing", icon: CreditCard },
] as const;

export const ME_KEY = ["me"] as const;
export const USAGE_KEY = ["usage"] as const;

type Session = { me: Me | null; isAdmin: boolean; refresh: () => void };

/** The signed-in user (GET /api/me). React Query shares one request across components. */
export function useSession(): Session {
  const queryClient = useQueryClient();
  const [enabled, setEnabled] = useState(false);
  useEffect(() => setEnabled(isLoggedIn()), []);
  const me = useQuery({ queryKey: ME_KEY, queryFn: api.me, enabled });
  const data = me.data ?? null;
  return {
    me: data,
    isAdmin: data
      ? data.user.role === "owner" || data.user.role === "admin"
      : false,
    refresh: () => queryClient.invalidateQueries({ queryKey: ME_KEY }),
  };
}

export function useUsage(enabled = true) {
  return useQuery({ queryKey: USAGE_KEY, queryFn: api.usage, enabled });
}

function UsageMeter() {
  const usage = useUsage();
  const u = usage.data;
  if (!u) return null;
  const pct = u.documents_limit
    ? Math.min(100, (u.documents_used / u.documents_limit) * 100)
    : 0;
  return (
    <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4">
      <div className="flex items-center justify-between text-xs">
        <span className="font-mono uppercase tracking-widest text-muted-foreground">
          {u.plan} plan
        </span>
        <span className="text-muted-foreground">
          {u.documents_used}
          {u.documents_limit !== null && ` / ${u.documents_limit}`}
        </span>
      </div>
      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-white/10">
        <div
          className={cn(
            "h-full rounded-full bg-gold-grad transition-[width] duration-700",
            pct > 90 && "bg-destructive",
          )}
          style={{ width: `${u.documents_limit ? pct : 8}%` }}
        />
      </div>
      <p className="mt-2 text-xs text-muted-foreground">
        {u.documents_remaining === null
          ? "No monthly limit"
          : `${u.documents_remaining} documents left this month`}
      </p>
    </div>
  );
}

/** Signed-in frame: sidebar, session (GET /api/me) and the sidebar bear. Redirects to /login without a session. */
export function AppShell({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const [ready, setReady] = useState(false);
  const [open, setOpen] = useState(false);
  const idle = useIdle(45_000);

  useEffect(() => {
    const toLogin = () =>
      navigate({ to: "/login", search: { redirect: pathname } });
    if (!isLoggedIn()) {
      toLogin();
      return;
    }
    setReady(true);
    setUnauthorizedHandler(toLogin);
    return () => setUnauthorizedHandler(null);
  }, [navigate, pathname]);

  useEffect(() => setOpen(false), [pathname]);

  const me = useQuery({ queryKey: ME_KEY, queryFn: api.me, enabled: ready });
  useEffect(() => {
    if (me.error) toast.error(errorMessage(me.error));
  }, [me.error]);

  const logout = async () => {
    await api.auth.logout();
    queryClient.clear();
    navigate({ to: "/login" });
  };

  const data = me.data ?? null;
  const initials = (data?.user.name ?? "?")
    .split(/\s+/)
    .map((w) => w[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();

  const sidebar = (
    <div className="flex h-full flex-col gap-6 p-5">
      <Link to="/dashboard" className="px-2">
        <Logo />
      </Link>
      <nav className="flex flex-col gap-1" aria-label="Main">
        {NAV.map(({ to, label, icon: Icon }) => {
          const active = pathname === to || pathname.startsWith(`${to}/`);
          return (
            <Link
              key={to}
              to={to}
              className={cn(
                "group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium text-muted-foreground transition hover:bg-white/5 hover:text-foreground",
                active && "bg-white/[0.08] text-foreground",
              )}
            >
              {active && (
                <span className="absolute left-0 top-2 bottom-2 w-0.5 rounded-full bg-gold" />
              )}
              <Icon className={cn("h-4 w-4", active && "text-gold")} />
              {label}
            </Link>
          );
        })}
      </nav>
      <div className="mt-auto space-y-4">
        <div className="relative mx-auto w-28">
          <Bear
            pose={
              idle
                ? "read"
                : pathname.startsWith("/extract")
                  ? "upload"
                  : "read"
            }
            sleepy={idle}
            bubble="none"
            glow={false}
          />
        </div>
        <UsageMeter />
        {data && (
          <div className="flex items-center gap-3 rounded-2xl border border-white/10 bg-white/[0.04] p-3">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-brand text-xs font-bold">
              {initials}
            </span>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-semibold">{data.user.name}</p>
              <p className="truncate text-xs text-muted-foreground">
                {data.account.name}
              </p>
            </div>
            <button
              onClick={logout}
              aria-label="Log out"
              title="Log out"
              className="grid h-8 w-8 place-items-center rounded-full text-muted-foreground transition hover:bg-white/10 hover:text-foreground"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        )}
      </div>
    </div>
  );

  return (
    <div className="grain min-h-screen">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r hairline bg-sidebar/70 backdrop-blur-xl lg:block">
        {sidebar}
      </aside>

      <header className="sticky top-0 z-30 flex items-center justify-between border-b hairline bg-background/70 px-4 py-3 backdrop-blur-xl lg:hidden">
        <Link to="/dashboard">
          <Logo />
        </Link>
        <button
          onClick={() => setOpen(true)}
          aria-label="Open menu"
          className="grid h-9 w-9 place-items-center rounded-full bg-white/10"
        >
          <Menu className="h-4 w-4" />
        </button>
      </header>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button
            aria-label="Close menu"
            className="absolute inset-0 bg-black/50"
            onClick={() => setOpen(false)}
          />
          <aside className="absolute inset-y-0 left-0 w-72 bg-sidebar shadow-2xl">
            <button
              onClick={() => setOpen(false)}
              aria-label="Close menu"
              className="absolute right-3 top-3 grid h-8 w-8 place-items-center rounded-full bg-white/10"
            >
              <X className="h-4 w-4" />
            </button>
            {sidebar}
          </aside>
        </div>
      )}

      <main className="relative z-10 px-5 py-8 md:px-10 lg:ml-64 lg:py-12">
        <div className="mx-auto max-w-6xl animate-rise">
          {ready ? children : null}
        </div>
      </main>
    </div>
  );
}
