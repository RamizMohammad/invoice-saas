import { forwardRef, type ReactNode } from "react";
import type { ExtractionStatus } from "@/lib/api";
import { cn } from "@/lib/utils";
import { REVIEW_THRESHOLD } from "@/lib/fields";
import { useTheme } from "@/lib/theme";
import { Monitor, Moon, Sun } from "lucide-react";

// -- buttons --------------------------------------------------------------------
//
// One button, four jobs. Plum is reserved for the single most important action on a
// screen; everything else is a sheet button or plain text.

type Variant = "primary" | "secondary" | "quiet" | "danger" | "inverse";
type Size = "sm" | "md" | "lg";

const VARIANT: Record<Variant, string> = {
  primary:
    "bg-plum-fill text-white shadow-control hover:bg-plum-fill-hover hover:shadow-[0_8px_22px_-8px_rgb(212_138_181/45%)] active:bg-plum-fill active:shadow-control",
  secondary:
    "border border-rule-strong bg-sheet text-ink shadow-control hover:border-ink/35 hover:bg-ledger",
  quiet: "text-ink hover:bg-ink/[0.05]",
  danger:
    "border border-stamp/30 bg-sheet text-stamp hover:border-stamp/60 hover:bg-stamp-wash",
  inverse: "bg-ink text-ledger hover:bg-ink/90",
};

const SIZE: Record<Size, string> = {
  sm: "h-8 gap-1.5 px-3.5 text-[13px]",
  md: "h-10 gap-2 px-[18px] text-[14.5px]",
  lg: "h-12 gap-2 px-6 text-[15.5px]",
};

/** Class string for a button, for when the clickable thing is a Link or an <a>. */
export function buttonClass(
  variant: Variant = "primary",
  size: Size = "md",
  className?: string,
) {
  return cn(
    "inline-flex shrink-0 items-center justify-center rounded-full font-semibold whitespace-nowrap transition-[color,background-color,border-color,box-shadow,transform] duration-150 select-none active:translate-y-px",
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-plum",
    "disabled:pointer-events-none disabled:opacity-45 [&_svg]:size-4 [&_svg]:shrink-0",
    VARIANT[variant],
    SIZE[size],
    className,
  );
}

export const Button = forwardRef<
  HTMLButtonElement,
  React.ButtonHTMLAttributes<HTMLButtonElement> & {
    variant?: Variant;
    size?: Size;
  }
>(function Button(
  { variant = "primary", size = "md", className, type = "button", ...p },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      {...p}
      className={buttonClass(variant, size, className)}
    />
  );
});

// -- surfaces -------------------------------------------------------------------

/** A white sheet on the ledger background: the one container for grouped content. */
export function Panel({
  className,
  children,
  as: Tag = "div",
}: {
  className?: string | undefined;
  children: ReactNode;
  as?: "div" | "section" | "article";
}) {
  return (
    <Tag className={cn("sheet rounded-2xl p-6", className)}>{children}</Tag>
  );
}

/** A panel with a title row and ruled body, for lists and settings groups. */
export function Section({
  title,
  description,
  actions,
  children,
  className,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string | undefined;
}) {
  return (
    <section className={cn("sheet overflow-hidden rounded-2xl", className)}>
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-rule px-6 py-4">
        <div>
          <h2 className="font-display text-[19px] font-bold tracking-[-0.02em]">
            {title}
          </h2>
          {description && (
            <p className="mt-0.5 text-sm text-pencil">{description}</p>
          )}
        </div>
        {actions && <div className="flex items-center gap-2">{actions}</div>}
      </header>
      {children}
    </section>
  );
}

// -- form controls ---------------------------------------------------------------

export const inputClass =
  "block h-10 w-full rounded-md border border-rule-strong bg-sheet px-3 text-sm text-ink shadow-[inset_0_1px_1px_rgb(34_23_42/4%)] transition-colors placeholder:text-pencil/70 hover:border-ink/35 focus:border-plum focus:outline-none focus:ring-3 focus:ring-plum/15 disabled:opacity-50";

export function Field({
  label,
  hint,
  children,
  className,
}: {
  label: ReactNode;
  hint?: ReactNode;
  children: ReactNode;
  className?: string | undefined;
}) {
  return (
    <label className={cn("block", className)}>
      <span className="mb-1.5 block text-[13px] font-medium text-ink">
        {label}
      </span>
      {children}
      {hint && <span className="mt-1.5 block text-xs text-pencil">{hint}</span>}
    </label>
  );
}

// -- brand ------------------------------------------------------------------------

/**
 * The paw mark: four toes over a main pad that is a document with a folded corner
 * and a tick. Plum on paper; the light plum on the dark chrome.
 */
export function LogoMark({
  className,
  tone = "plum",
}: {
  className?: string | undefined;
  tone?: "plum" | "light";
}) {
  const fill = tone === "light" ? "#D7A3C2" : "#6E2350";
  const fold = tone === "light" ? "#9C5A80" : "#4F1739";
  const tick = tone === "light" ? "#1C1020" : "#FBFAF7";
  return (
    <svg viewBox="0 0 64 64" className={cn("h-7 w-7", className)} aria-hidden>
      <g fill={fill}>
        <ellipse
          cx="11.6"
          cy="27.5"
          rx="5"
          ry="6.3"
          transform="rotate(-30 11.6 27.5)"
        />
        <ellipse
          cx="24.2"
          cy="15.4"
          rx="5.4"
          ry="6.9"
          transform="rotate(-10 24.2 15.4)"
        />
        <ellipse
          cx="39.8"
          cy="15.4"
          rx="5.4"
          ry="6.9"
          transform="rotate(10 39.8 15.4)"
        />
        <ellipse
          cx="52.4"
          cy="27.5"
          rx="5"
          ry="6.3"
          transform="rotate(30 52.4 27.5)"
        />
        <path d="M24 28h12.5l9 9v13.5a5.5 5.5 0 0 1-5.5 5.5H24a5.5 5.5 0 0 1-5.5-5.5v-17A5.5 5.5 0 0 1 24 28z" />
      </g>
      <path d="M36.5 28v6a3 3 0 0 0 3 3h6z" fill={fold} />
      <path
        d="M25.2 43l4.6 4.6 9-9.4"
        fill="none"
        stroke={tick}
        strokeWidth="3.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/** The wordmark: lowercase "beardocs", with "docs" in plum. */
export function Logo({
  className,
  tone = "ink",
}: {
  className?: string | undefined;
  tone?: "ink" | "white";
}) {
  const light = tone === "white";
  return (
    <span
      className={cn(
        "flex items-center gap-2 font-display text-[20px] font-extrabold tracking-[-0.03em]",
        light ? "text-white" : "text-ink",
        className,
      )}
    >
      <LogoMark tone={light ? "light" : "plum"} />
      <span>
        bear<span className={light ? "text-[#D7A3C2]" : "text-plum"}>docs</span>
      </span>
    </span>
  );
}

// -- status -------------------------------------------------------------------------

export const STATUS_LABEL: Record<ExtractionStatus, string> = {
  pending: "Waiting",
  queued: "Queued",
  processing: "Reading",
  completed: "Done",
  failed: "Failed",
};

const STATUS_TONE: Record<ExtractionStatus | "reviewed", string> = {
  pending: "bg-ink/[0.06] text-pencil",
  queued: "bg-ink/[0.06] text-pencil",
  processing: "bg-plum-wash text-plum-deep",
  completed: "bg-tick-wash text-tick",
  reviewed: "bg-tick text-sheet",
  failed: "bg-stamp-wash text-stamp",
};

export function StatusBadge({
  status,
  reviewed,
}: {
  status: ExtractionStatus;
  reviewed?: boolean | undefined;
}) {
  const key = status === "completed" && reviewed ? "reviewed" : status;
  const busy =
    status === "queued" || status === "processing" || status === "pending";
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center gap-1.5 rounded-full px-2.5 text-xs font-medium whitespace-nowrap",
        STATUS_TONE[key],
      )}
    >
      <span
        aria-hidden
        className={cn(
          "h-1.5 w-1.5 rounded-full bg-current",
          busy && "animate-pulse",
        )}
      />
      {key === "reviewed" ? "Reviewed" : STATUS_LABEL[status]}
    </span>
  );
}

/** Confidence as a figure with a tone: green when sure, highlighter when it needs a look. */
export function Confidence({
  value,
  threshold = REVIEW_THRESHOLD,
  className,
}: {
  value: number;
  threshold?: number;
  className?: string | undefined;
}) {
  const low = value < threshold;
  return (
    <span
      title={`${Math.round(value * 100)}% confident`}
      className={cn(
        "tabular inline-flex h-5 items-center rounded-sm px-1.5 font-mono text-[11px] font-medium",
        low ? "bg-highlight text-[#1a1220]" : "bg-tick-wash text-tick",
        className,
      )}
    >
      {Math.round(value * 100)}%
    </span>
  );
}

// -- page furniture -------------------------------------------------------------------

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
    <div className="mb-8 flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
      <div className="min-w-0">
        <h1 className="text-[32px] leading-none font-extrabold tracking-[-0.035em] md:text-[40px]">
          {title}
        </h1>
        {subtitle && (
          <p className="mt-2.5 max-w-[68ch] text-[15.5px] text-pencil">
            {subtitle}
          </p>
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
  className?: string | undefined;
}) {
  return (
    <pre
      className={cn(
        "overflow-x-auto rounded-lg bg-night p-5 font-mono text-[12.5px] leading-[1.7] text-[#e9e1ec]",
        className,
      )}
    >
      <code>{code}</code>
    </pre>
  );
}

/** Small key-value line used on document and settings pages. */
export function Meta({
  label,
  children,
}: {
  label: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b border-rule py-2.5 text-sm last:border-0">
      <span className="text-pencil">{label}</span>
      <span className="min-w-0 truncate text-right">{children}</span>
    </div>
  );
}

/** Shown to members on pages only owners and admins can use. */
export function NotAllowed({
  what,
  account,
}: {
  what: string;
  account: string;
}) {
  return (
    <div className="sheet flex max-w-xl items-start gap-4 rounded-2xl p-6">
      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-ledger text-pencil">
        <svg
          viewBox="0 0 24 24"
          className="h-4 w-4"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.75"
          aria-hidden
        >
          <rect x="5" y="11" width="14" height="9" rx="1.5" />
          <path d="M8 11V8a4 4 0 0 1 8 0v3" />
        </svg>
      </span>
      <div>
        <p className="text-[15px] font-semibold">
          Only owners and admins can {what}
        </p>
        <p className="mt-1 text-[14px] text-pencil">
          Ask the owner or an admin of {account} to do this for you, or to
          change your role.
        </p>
      </div>
    </div>
  );
}

// -- theme ---------------------------------------------------------------------------

/** One button that flips between light and dark. */
export function ThemeToggle({ className }: { className?: string | undefined }) {
  const { dark, choose } = useTheme();
  return (
    <button
      type="button"
      onClick={() => choose(dark ? "light" : "dark")}
      aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}
      title={dark ? "Light mode" : "Dark mode"}
      className={cn(
        "grid h-9 w-9 place-items-center rounded-md text-pencil transition-colors hover:bg-ink/[0.06] hover:text-ink",
        className,
      )}
    >
      {dark ? (
        <Sun className="h-4 w-4" strokeWidth={1.75} />
      ) : (
        <Moon className="h-4 w-4" strokeWidth={1.75} />
      )}
    </button>
  );
}

/** Light, dark, or follow the system: the full choice, for settings-like places. */
export function ThemeSwitch({ className }: { className?: string | undefined }) {
  const { pref, choose } = useTheme();
  const opts = [
    ["light", Sun, "Light"],
    ["dark", Moon, "Dark"],
    ["system", Monitor, "Match system"],
  ] as const;
  return (
    <div
      role="radiogroup"
      aria-label="Theme"
      className={cn(
        "inline-flex rounded-md border border-rule p-0.5",
        className,
      )}
    >
      {opts.map(([k, Icon, label]) => (
        <button
          key={k}
          type="button"
          role="radio"
          aria-checked={pref === k}
          aria-label={label}
          title={label}
          onClick={() => choose(k)}
          className={cn(
            "grid h-7 w-8 place-items-center rounded-[4px] text-pencil transition-colors hover:text-ink",
            pref === k && "bg-ink/[0.09] text-ink",
          )}
        >
          <Icon className="h-3.5 w-3.5" strokeWidth={1.75} />
        </button>
      ))}
    </div>
  );
}
