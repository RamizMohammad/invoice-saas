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
  sm: "h-8 gap-1.5 px-3 text-[13px]",
  md: "h-10 gap-2 px-4 text-sm",
  lg: "h-12 gap-2 px-6 text-[15px]",
};

/** Class string for a button, for when the clickable thing is a Link or an <a>. */
export function buttonClass(
  variant: Variant = "primary",
  size: Size = "md",
  className?: string,
) {
  return cn(
    "inline-flex shrink-0 items-center justify-center rounded-md font-medium whitespace-nowrap transition-[color,background-color,border-color,box-shadow,transform] duration-150 select-none active:translate-y-px",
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
    <Tag className={cn("sheet rounded-lg p-6", className)}>{children}</Tag>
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
    <section className={cn("sheet overflow-hidden rounded-lg", className)}>
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-rule px-6 py-4">
        <div>
          <h2 className="text-[15px] font-semibold tracking-tight">{title}</h2>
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

/** The bear's head over a folded sheet, in his own plum. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 32 32"
      className={cn("h-7 w-7", className)}
      aria-hidden
      fill="none"
    >
      <rect
        x="6"
        y="12"
        width="20"
        height="18"
        rx="2"
        fill="#fbfaf7"
        stroke="#1a1220"
        strokeWidth="1.5"
      />
      <path
        d="M10 21.5h12M10 25.5h8"
        stroke="#6e2350"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
      <circle cx="9" cy="6.5" r="3.4" fill="#6e2350" />
      <circle cx="23" cy="6.5" r="3.4" fill="#6e2350" />
      <ellipse cx="16" cy="10.5" rx="8.6" ry="7" fill="#6e2350" />
      <ellipse cx="16" cy="13" rx="3.6" ry="2.6" fill="#efe3d3" />
      <ellipse cx="16" cy="11.9" rx="1.4" ry="1" fill="#1a1220" />
      <circle cx="12.6" cy="9.2" r="1" fill="#1a1220" />
      <circle cx="19.4" cy="9.2" r="1" fill="#1a1220" />
    </svg>
  );
}

export function Logo({
  className,
  tone = "ink",
}: {
  className?: string | undefined;
  tone?: "ink" | "white";
}) {
  return (
    <span
      className={cn(
        "flex items-center gap-2 text-[17px] font-semibold tracking-[-0.02em]",
        tone === "white" ? "text-white" : "text-ink",
        className,
      )}
    >
      <LogoMark />
      Bear Docs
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
    <div className="mb-8 flex flex-wrap items-end justify-between gap-x-6 gap-y-4 border-b border-rule pb-6">
      <div className="min-w-0">
        <h1 className="text-[28px] leading-tight font-semibold md:text-[32px]">
          {title}
        </h1>
        {subtitle && (
          <p className="mt-1.5 max-w-[68ch] text-[15px] text-pencil">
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
    <div className="sheet flex max-w-xl items-start gap-4 rounded-[10px] p-6">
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
