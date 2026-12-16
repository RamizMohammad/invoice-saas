import { Link, useNavigate, useRouterState } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  BookOpenText,
  FileStack,
  Gauge,
  CreditCard,
  KeyRound,
  LogOut,
  Menu,
  Search,
  Upload,
  Users,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { Bear, useIdle } from "@/components/bear/Bear";
import { CommandPalette, isMac } from "@/components/brand/CommandPalette";
import { Logo, ThemeSwitch, ThemeToggle } from "@/components/brand/ui";
import { UploadTray } from "@/components/brand/UploadTray";
import {
  api,
  errorMessage,
  isLoggedIn,
  setUnauthorizedHandler,
  type Me,
} from "@/lib/api";
import { needsReview } from "@/lib/fields";
import { cn } from "@/lib/utils";

const NAV = [
  { to: "/dashboard", label: "Overview", icon: Gauge },
  { to: "/extract", label: "Upload", icon: Upload },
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
  if (!u) return <div className="h-[74px]" aria-hidden />;
  const pct = u.documents_limit
    ? Math.min(100, (u.documents_used / u.documents_limit) * 100)
    : 0;
  return (
    <div className="px-3">
      <div className="flex items-baseline justify-between text-[13px]">
        <span className="font-semibold text-white">
          {u.plan.charAt(0).toUpperCase() + u.plan.slice(1)} plan
        </span>
        <span className="tabular text-pencil">
          {u.documents_used.toLocaleString("en-IN")}
          {u.documents_limit !== null &&
            ` of ${u.documents_limit.toLocaleString("en-IN")}`}
        </span>
      </div>
      <div
        className="mt-2 h-1 overflow-hidden rounded-full bg-rule"
        role="meter"
        aria-label="Invoices used this month"
        aria-valuenow={u.documents_used}
        aria-valuemin={0}
        aria-valuemax={u.documents_limit ?? undefined}
      >
        <div
          className={cn(
            "h-full rounded-full bg-[#D7A3C2] transition-[width] duration-700",
            pct > 90 && "bg-stamp",
          )}
          style={{ width: `${u.documents_limit ? pct : 100}%` }}
        />
      </div>
      <p className="mt-2 text-xs text-pencil">
        {u.documents_remaining === null
          ? "No monthly limit"
          : `${u.documents_remaining.toLocaleString("en-IN")} invoices left this month`}
      </p>
    </div>
  );
}

/**
 * The sidebar bear mirrors the account's queue: scanning while invoices are being
 * read, a thumbs-up for a few seconds when the queue empties, dozing when idle.
 * Shares the dashboard's "recent" query, so it costs no extra requests there.
 */
function SidebarBear({ idle }: { idle: boolean }) {
  const recent = useQuery({
    queryKey: ["extractions", "recent"],
    queryFn: () => api.extractions.list({ limit: 10 }),
    refetchInterval: (q) =>
      q.state.data?.items.some((e) =>
        ["queued", "processing", "pending"].includes(e.status),
      )
        ? 2500
        : false,
  });
  const working =
    recent.data?.items.filter((e) =>
      ["queued", "processing", "pending"].includes(e.status),
    ).length ?? 0;
  const [justDone, setJustDone] = useState(false);
  const was = useRef(working);
  useEffect(() => {
    if (was.current > 0 && working === 0) {
      setJustDone(true);
      const id = window.setTimeout(() => setJustDone(false), 6000);
      was.current = working;
      return () => window.clearTimeout(id);
    }
    was.current = working;
    return undefined;
  }, [working]);

  const pose = working ? "scan" : justDone ? "done" : "read";
  const caption = working
    ? `Reading ${working} invoice${working === 1 ? "" : "s"}`
    : justDone
      ? "Queue cleared"
      : idle
        ? "Waiting for the next invoice"
        : "Nothing in the queue";

  return (
    <div className="flex items-end gap-2.5 px-3 pb-2">
      <div className="w-16 shrink-0">
        <Bear pose={pose} sleepy={idle && !working} glow={false} />
      </div>
      <p
        className="mb-2 flex items-start gap-1.5 text-[13px] leading-snug text-pencil"
        aria-live="polite"
      >
        {working > 0 && (
          <span className="mt-1.5 h-1.5 w-1.5 shrink-0 animate-pulse rounded-full bg-highlight" />
        )}
        <span>
          {caption}
          {working > 0 && ". You can keep working."}
        </span>
      </p>
    </div>
  );
}

/** How many finished invoices still have a value the bear wasn't sure about (from the latest 100). */
function useToCheck(enabled: boolean) {
  const activity = useQuery({
    queryKey: ["extractions", "activity"],
    queryFn: () => api.extractions.list({ limit: 100 }),
    staleTime: 60_000,
    enabled,
  });
  return activity.data?.items.filter(needsReview).length ?? 0;
}

/** Signed-in frame: sidebar, session (GET /api/me) and the sidebar bear. Redirects to /login without a session. */
export function AppShell({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const [ready, setReady] = useState(false);
  const [open, setOpen] = useState(false);
  const [palette, setPalette] = useState(false);
  const [mac, setMac] = useState(false);
  useEffect(() => setMac(isMac()), []);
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
  const toCheck = useToCheck(ready);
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
    <div className="flex h-full flex-col">
      <Link to="/dashboard" className="flex h-[72px] items-center px-5">
        <Logo tone="white" />
      </Link>
      <div className="px-3 pb-3">
        <button
          type="button"
          onClick={() => setPalette(true)}
          className="flex h-10 w-full items-center gap-2.5 rounded-xl border border-rule px-3 text-[13.5px] text-pencil/80 transition-colors hover:border-rule-strong hover:text-white"
        >
          <Search className="h-3.5 w-3.5" />
          Find an invoice
          <kbd className="ml-auto rounded border border-rule px-1.5 font-mono text-[10.5px]">
            {mac ? "⌘K" : "Ctrl K"}
          </kbd>
        </button>
      </div>
      <nav className="flex flex-col gap-0.5 px-3" aria-label="Main">
        {NAV.map(({ to, label, icon: Icon }, i) => {
          const active = pathname === to || pathname.startsWith(`${to}/`);
          return (
            <Link
              key={to}
              to={to}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-[14.5px] text-pencil transition-colors hover:bg-ledger hover:text-white",
                active &&
                  "bg-ledger font-medium text-white shadow-[inset_3px_0_0_var(--highlight)] hover:text-white",
                i === 3 && "mt-5",
              )}
            >
              <Icon
                className={cn(
                  "h-4 w-4",
                  active ? "text-highlight" : "text-pencil/70",
                )}
                strokeWidth={1.75}
              />
              {label}
              {to === "/documents" && toCheck > 0 && (
                <span
                  className="tabular ml-auto rounded-full bg-highlight px-2 text-[12px] font-bold text-[#1c1020]"
                  title={`${toCheck} to check`}
                >
                  {toCheck}
                </span>
              )}
            </Link>
          );
        })}
      </nav>
      <div className="mt-auto">
        {/* Pages with a bear of their own (upload, an invoice) don't get a second one here. */}
        <SidebarBear idle={idle} />
        <div className="pb-4 pt-2">
          <div className="mx-3 rounded-xl border border-rule py-3.5">
            <UsageMeter />
          </div>
          <div className="mx-3 mt-4 flex items-center justify-between">
            <span className="text-[12px] text-pencil">Theme</span>
            <ThemeSwitch />
          </div>
          {data && (
            <div className="mx-3 mt-5 flex items-center gap-3 border-t border-rule pt-4">
              <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-[#D7A3C2] text-[11px] font-bold text-[#1c1020]">
                {initials}
              </span>
              <div className="min-w-0 flex-1 leading-tight">
                <p className="truncate text-[13.5px] font-medium text-white">
                  {data.user.name}
                </p>
                <p className="truncate text-xs text-pencil">
                  {data.user.role.charAt(0).toUpperCase() +
                    data.user.role.slice(1)}
                  , {data.account.name}
                </p>
              </div>
              <button
                onClick={logout}
                aria-label="Log out"
                title="Log out"
                className="grid h-8 w-8 place-items-center rounded-md text-pencil transition-colors hover:bg-ledger hover:text-ink"
              >
                <LogOut className="h-4 w-4" strokeWidth={1.75} />
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-ledger">
      <aside className="theme-night fixed inset-y-0 left-0 z-30 hidden w-60 overflow-y-auto lg:block">
        {sidebar}
      </aside>

      <header className="theme-night sticky top-0 z-30 flex h-14 items-center justify-between px-4 lg:hidden">
        <Link to="/dashboard">
          <Logo tone="white" />
        </Link>
        <div className="flex items-center gap-1">
          <ThemeToggle />
          <button
            onClick={() => setOpen(true)}
            aria-label="Open menu"
            className="grid h-9 w-9 place-items-center rounded-md text-ink hover:bg-ledger"
          >
            <Menu className="h-5 w-5" strokeWidth={1.75} />
          </button>
        </div>
      </header>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button
            aria-label="Close menu"
            className="absolute inset-0 bg-night/50"
            onClick={() => setOpen(false)}
          />
          <aside className="theme-night absolute inset-y-0 left-0 w-72 border-r border-rule shadow-lift">
            <button
              onClick={() => setOpen(false)}
              aria-label="Close menu"
              className="absolute right-3 top-4 grid h-8 w-8 place-items-center rounded-md text-pencil hover:bg-ledger"
            >
              <X className="h-4 w-4" />
            </button>
            {sidebar}
          </aside>
        </div>
      )}

      <CommandPalette open={palette} onOpenChange={setPalette} />

      <main className="px-5 py-8 md:px-10 lg:ml-60 lg:py-10 xl:px-14">
        {ready ? children : null}
      </main>
      {ready && <UploadTray />}
    </div>
  );
}
