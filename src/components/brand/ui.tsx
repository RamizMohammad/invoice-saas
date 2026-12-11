import { useEffect, useRef, type ReactNode } from "react";
import type { ExtractionStatus } from "@/lib/api";
import { cn } from "@/lib/utils";

export function GlassCard({
  className,
  children,
  lift = false,
}: {
  className?: string;
  children: ReactNode;
  lift?: boolean;
}) {
  return (
    <div
      className={cn(
        "glass-strong rounded-3xl p-6",
        lift &&
          "transition duration-300 hover:-translate-y-1 hover:border-white/20",
        className,
      )}
    >
      {children}
    </div>
  );
}

export function GradientButton({
  className,
  children,
  ...p
}: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      {...p}
      className={cn(
        "shine inline-flex items-center justify-center gap-2 rounded-full bg-brand px-6 py-3 text-sm font-semibold text-primary-foreground glow transition hover:brightness-110 active:scale-[.98] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:pointer-events-none disabled:opacity-50",
        className,
      )}
    >
      {children}
    </button>
  );
}

export function GhostButton({
  className,
  children,
  ...p
}: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      {...p}
      className={cn(
        "inline-flex items-center justify-center gap-2 rounded-full border border-white/15 bg-white/5 px-6 py-3 text-sm font-semibold backdrop-blur transition hover:bg-white/10 active:scale-[.98] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:pointer-events-none disabled:opacity-50",
        className,
      )}
    >
      {children}
    </button>
  );
}

export function Reveal({
  children,
  className,
  delay = 0,
}: {
  children: ReactNode;
  className?: string;
  delay?: number;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(
      ([e]) => {
        if (e?.isIntersecting) {
          el.classList.add("in");
          io.disconnect();
        }
      },
      { threshold: 0.15 },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);
  return (
    <div
      ref={ref}
      className={cn("reveal", className)}
      style={delay ? { transitionDelay: `${delay}ms` } : undefined}
    >
      {children}
    </div>
  );
}

export function Eyebrow({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <p
      className={cn(
        "mb-4 inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-3 py-1 font-mono text-[11px] uppercase tracking-[0.22em] text-accent",
        className,
      )}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-gold" />
      {children}
    </p>
  );
}

/** Bear head over a folded page. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 36 36" className={cn("h-8 w-8", className)} aria-hidden>
      <defs>
        <linearGradient id="bd-fur" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="oklch(0.55 0.16 345)" />
          <stop offset="1" stopColor="oklch(0.4 0.13 340)" />
        </linearGradient>
      </defs>
      <rect
        x="7"
        y="13"
        width="22"
        height="20"
        rx="4"
        fill="oklch(0.97 0.01 290)"
      />
      <path
        d="M11 24h14M11 28h9"
        stroke="oklch(0.62 0.2 290)"
        strokeWidth="2"
        strokeLinecap="round"
      />
      <circle cx="9.5" cy="7.5" r="4" fill="url(#bd-fur)" />
      <circle cx="26.5" cy="7.5" r="4" fill="url(#bd-fur)" />
      <ellipse cx="18" cy="12" rx="10" ry="8.5" fill="url(#bd-fur)" />
      <ellipse cx="18" cy="15" rx="4.6" ry="3.4" fill="oklch(0.9 0.04 70)" />
      <ellipse cx="18" cy="13.6" rx="1.8" ry="1.3" fill="oklch(0.3 0.09 340)" />
      <circle cx="14" cy="10.4" r="1.2" fill="oklch(0.2 0.03 285)" />
      <circle cx="22" cy="10.4" r="1.2" fill="oklch(0.2 0.03 285)" />
    </svg>
  );
}

export function Logo({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "flex items-center gap-2.5 text-lg font-bold tracking-tight",
        className,
      )}
    >
      <LogoMark />
      <span>
        Bear<span className="text-gold"> Docs</span>
      </span>
    </span>
  );
}

export const STATUS_LABEL: Record<ExtractionStatus, string> = {
  pending: "Pending",
  queued: "Queued",
  processing: "Reading",
  completed: "Done",
  failed: "Failed",
};

export function StatusBadge({
  status,
  reviewed,
}: {
  status: ExtractionStatus;
  reviewed?: boolean | undefined;
}) {
  const tone =
    status === "failed"
      ? "bg-destructive/20 text-[oklch(0.85_0.1_20)] ring-destructive/40"
      : status === "completed"
        ? "bg-[oklch(0.82_0.13_165/0.15)] text-mint ring-[oklch(0.82_0.13_165/0.35)]"
        : "bg-gold/15 text-gold ring-gold/30";
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1",
        tone,
      )}
    >
      <span
        className={cn(
          "h-1.5 w-1.5 rounded-full bg-current",
          (status === "queued" ||
            status === "processing" ||
            status === "pending") &&
            "animate-pulse",
        )}
      />
      {status === "completed" && reviewed ? "Reviewed" : STATUS_LABEL[status]}
    </span>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="font-display text-3xl font-semibold md:text-4xl">
          {title}
        </h1>
        {subtitle && (
          <p className="mt-2 max-w-2xl text-muted-foreground">{subtitle}</p>
        )}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function CodeBlock({
  code,
  className,
}: {
  code: string;
  className?: string;
}) {
  return (
    <pre
      className={cn(
        "overflow-x-auto rounded-2xl border border-white/10 bg-[oklch(0.14_0.04_285)] p-5 font-mono text-[13px] leading-relaxed text-[oklch(0.9_0.03_290)]",
        className,
      )}
    >
      <code>{code}</code>
    </pre>
  );
}
