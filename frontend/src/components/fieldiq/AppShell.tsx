import { Link, useNavigate, useRouterState } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import {
  BarChart3,
  CreditCard,
  FileStack,
  KeyRound,
  LayoutTemplate,
  LogOut,
  ScanLine,
  Settings,
  Webhook,
} from "lucide-react";
import { toast } from "sonner";
import { Logo } from "@/components/fieldiq/Geometric";
import {
  api,
  errorMessage,
  isLoggedIn,
  setUnauthorizedHandler,
  type Me,
} from "@/lib/api";
import { cn } from "@/lib/utils";

const NAV = [
  { to: "/extract", label: "New extraction", icon: ScanLine },
  { to: "/documents", label: "Documents", icon: FileStack },
  { to: "/templates", label: "Templates", icon: LayoutTemplate },
  { to: "/usage", label: "Usage", icon: BarChart3 },
  { to: "/billing", label: "Billing", icon: CreditCard },
  { to: "/api-keys", label: "API keys", icon: KeyRound },
  { to: "/webhooks", label: "Webhooks", icon: Webhook },
  { to: "/settings", label: "Settings", icon: Settings },
] as const;

export const ME_KEY = ["me"] as const;

type Session = { me: Me | null; isAdmin: boolean; refresh: () => void };

/** The signed-in user (GET /api/me). Works in any component; React Query shares one request. */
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

/** Signed-in page frame: header, sidebar navigation and the session (GET /api/me). Redirects to /login without a session. */
export function AppShell({
  children,
  header,
}: {
  children: ReactNode;
  header?: ReactNode;
}) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const [ready, setReady] = useState(false);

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

  return (
    <>
      <div className="min-h-screen grid-lines">
        <header className="sticky top-0 z-30 border-b border-border bg-background/70 backdrop-blur-xl">
          <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-6 py-4">
            <Link to="/">
              <Logo />
            </Link>
            {header}
            <div className="flex items-center gap-3 text-sm">
              {data && (
                <Link
                  to="/settings"
                  className="hidden text-muted-foreground transition hover:text-foreground sm:inline"
                  title={data.tenant.name}
                >
                  {data.user.email}
                  {data.usage.requests_remaining !== null &&
                    ` · ${data.usage.requests_remaining} left`}
                </Link>
              )}
              <button
                onClick={logout}
                aria-label="Log out"
                title="Log out"
                className="grid h-8 w-8 place-items-center rounded-full bg-secondary text-secondary-foreground"
              >
                <LogOut className="h-4 w-4" />
              </button>
            </div>
          </div>
          <nav
            aria-label="App"
            className="flex gap-2 overflow-x-auto px-6 pb-3 lg:hidden"
          >
            {NAV.map(({ to, label, icon: Icon }) => (
              <Link
                key={to}
                to={to}
                className="flex shrink-0 items-center gap-1.5 rounded-full border border-border px-3 py-1.5 text-sm text-muted-foreground"
                activeProps={{
                  className:
                    "!border-transparent bg-secondary !text-secondary-foreground",
                }}
              >
                <Icon className="h-4 w-4" />
                {label}
              </Link>
            ))}
          </nav>
        </header>

        <div className="mx-auto flex max-w-7xl gap-8 px-6">
          <aside className="sticky top-[73px] hidden h-[calc(100vh-73px)] w-56 shrink-0 py-10 lg:block">
            <nav aria-label="App" className="flex flex-col gap-1">
              {NAV.map(({ to, label, icon: Icon }) => (
                <Link
                  key={to}
                  to={to}
                  className="flex items-center gap-3 rounded-full px-4 py-2.5 text-sm text-muted-foreground transition hover:bg-foreground/10 hover:text-foreground"
                  activeProps={{
                    className:
                      "bg-secondary !text-secondary-foreground font-semibold",
                  }}
                >
                  <Icon className="h-4 w-4" />
                  {label}
                </Link>
              ))}
            </nav>
            {data && (
              <div className="glass mt-8 rounded-2xl p-4 text-sm">
                <p className="font-semibold">{data.plan.display_name} plan</p>
                <UsageBar
                  used={
                    data.usage.requests_processed +
                    data.usage.requests_in_progress
                  }
                  limit={data.usage.requests_limit}
                  className="mt-3"
                />
                <Link
                  to="/billing"
                  className="mt-3 inline-block text-xs text-muted-foreground underline-offset-4 hover:underline"
                >
                  Manage plan
                </Link>
              </div>
            )}
          </aside>
          <main className={cn("min-w-0 flex-1 py-10", !ready && "opacity-0")}>
            {children}
          </main>
        </div>
      </div>
    </>
  );
}

export function UsageBar({
  used,
  limit,
  className,
}: {
  used: number;
  limit: number | null;
  className?: string;
}) {
  const share = limit ? Math.min(1, used / limit) : 0;
  return (
    <div className={className}>
      <div
        className="h-2 overflow-hidden rounded-full bg-foreground/20"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={limit ?? undefined}
        aria-valuenow={used}
      >
        <div
          className={cn(
            "h-full rounded-full",
            share > 0.9 ? "bg-destructive" : "bg-secondary",
          )}
          style={{ width: `${limit ? share * 100 : 0}%` }}
        />
      </div>
      <p className="mt-1.5 text-xs text-muted-foreground">
        {limit === null
          ? `${used} requests · unlimited`
          : `${used} of ${limit} requests used`}
      </p>
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-3xl font-bold md:text-4xl">{title}</h1>
        {description && (
          <p className="mt-2 max-w-2xl text-muted-foreground">{description}</p>
        )}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function EmptyState({
  title,
  children,
}: {
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="glass rounded-2xl px-6 py-14 text-center">
      <p className="font-semibold">{title}</p>
      {children && (
        <div className="mt-2 text-sm text-muted-foreground">{children}</div>
      )}
    </div>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p
      role="alert"
      className="rounded-xl bg-destructive px-4 py-3 text-sm text-destructive-foreground"
    >
      {errorMessage(error)}
    </p>
  );
}

export function AdminNote() {
  const { me, isAdmin } = useSession();
  if (!me || isAdmin) return null;
  return (
    <p className="mb-6 rounded-xl bg-gold px-4 py-3 text-sm text-primary">
      Your role is “{me.user.role}”. Only owners and admins can make changes
      here.
    </p>
  );
}

export const inputClass =
  "w-full rounded-full border border-input bg-transparent px-4 py-2 text-sm outline-none placeholder:text-muted-foreground focus:border-ring";
export const selectClass =
  "rounded-full border border-input bg-transparent px-4 py-2 text-sm outline-none focus:border-ring [&>option]:text-primary";
