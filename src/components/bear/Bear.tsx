import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { cn } from "@/lib/utils";
import read from "@/assets/bear/read.webp";
import scan from "@/assets/bear/scan.webp";
import review from "@/assets/bear/review.webp";
import upload from "@/assets/bear/upload.webp";
import done from "@/assets/bear/done.webp";

export type Pose = "read" | "scan" | "review" | "upload" | "done";

const POSES: Record<Pose, { src: string; w: number; h: number; alt: string }> =
  {
    read: { src: read, w: 640, h: 810, alt: "Bear reading an invoice" },
    scan: { src: scan, w: 640, h: 811, alt: "Bear holding a document scanner" },
    review: {
      src: review,
      w: 640,
      h: 824,
      alt: "Bear checking a document with a magnifying glass",
    },
    upload: {
      src: upload,
      w: 640,
      h: 860,
      alt: "Bear holding a stack of papers",
    },
    done: {
      src: done,
      w: 640,
      h: 771,
      alt: "Bear giving a thumbs up with a finished checklist",
    },
  };

/** What the bear says when he's poked, by pose. */
export const QUIPS: Record<Pose, string[]> = {
  read: [
    "Reading it line by line.",
    "Every value gets a confidence score.",
    "The GSTIN check character adds up.",
  ],
  scan: [
    "Reading every page.",
    "Tables take a moment longer.",
    "Almost through.",
  ],
  review: [
    "Taking a closer look at that total.",
    "Low confidence means a person should check.",
    "Lines, tax and total should agree.",
  ],
  upload: [
    "Ready for the next file.",
    "PDFs and photos both work.",
    "Up to 30 MB a file.",
  ],
  done: ["All checks passed.", "Ready to export.", "Done. Nothing to fix."],
};

const CONFETTI_COLORS = [
  "var(--plum)",
  "var(--highlight)",
  "var(--tick)",
  "var(--ink)",
  "var(--plum-wash)",
];

function Typed({ text }: { text: string }) {
  const [n, setN] = useState(0);
  useEffect(() => {
    setN(0);
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setN(text.length);
      return;
    }
    const id = window.setInterval(
      () =>
        setN((v) => {
          if (v >= text.length) window.clearInterval(id);
          return Math.min(text.length, v + 1);
        }),
      28,
    );
    return () => window.clearInterval(id);
  }, [text]);
  return (
    <span className={n < text.length ? "caret" : undefined}>
      {text.slice(0, n)}
    </span>
  );
}

export function SpeechBubble({
  text,
  side = "left",
  className,
}: {
  text: string;
  side?: "left" | "right" | "top";
  className?: string;
}) {
  return (
    <div
      key={text}
      role="status"
      className={cn(
        "animate-bubble pointer-events-none absolute z-20 w-max max-w-[15rem] rounded-lg border border-rule bg-sheet px-3.5 py-2 text-[13px] leading-snug font-medium text-ink shadow-sheet",
        side === "left" && "right-[78%] top-[6%] rounded-br-sm",
        side === "right" && "left-[78%] top-[6%] rounded-bl-sm",
        side === "top" && "inset-x-0 bottom-full mx-auto mb-2",
        className,
      )}
    >
      <Typed text={text} />
    </div>
  );
}

/**
 * The Bear Docs mascot.
 *
 * Each pose has its own moment: the scanner throws a sweeping beam, the
 * magnifier gleams, the paper stack catches flying pages while `catching`,
 * `sleepy` brings out the Z's, and bumping `celebrate` throws confetti once.
 * Poking him makes him hop. Motion respects prefers-reduced-motion.
 */
export function Bear({
  pose = "read",
  say,
  bubble = "left",
  className,
  catching = false,
  sleepy = false,
  celebrate = 0,
  glow = true,
  quips = true,
  priority = false,
}: {
  pose?: Pose;
  /** A line, or lines cycled every few seconds. */
  say?: string | string[];
  bubble?: "left" | "right" | "top" | "none";
  className?: string;
  catching?: boolean;
  sleepy?: boolean;
  /** Bump to fire the confetti again. */
  celebrate?: number;
  glow?: boolean;
  quips?: boolean;
  priority?: boolean;
}) {
  const p = POSES[pose];
  const [hop, setHop] = useState(0);
  const [quip, setQuip] = useState<string | null>(null);
  const [lineIndex, setLineIndex] = useState(0);
  const [burst, setBurst] = useState(0);
  const lines = useMemo(
    () => (say === undefined ? [] : Array.isArray(say) ? say : [say]),
    [say],
  );

  useEffect(() => setLineIndex(0), [lines]);
  useEffect(() => {
    if (lines.length < 2) return;
    const id = window.setInterval(
      () => setLineIndex((i) => (i + 1) % lines.length),
      4200,
    );
    return () => window.clearInterval(id);
  }, [lines]);

  // Confetti only when the page says something finished (celebrate goes up), never on load.
  useEffect(() => {
    if (celebrate > 0) setBurst((b) => b + 1);
  }, [celebrate]);

  useEffect(() => {
    if (!quip) return;
    const id = window.setTimeout(() => setQuip(null), 3200);
    return () => window.clearTimeout(id);
  }, [quip]);

  const poke = () => {
    setHop((h) => h + 1);
    if (quips) {
      const options = QUIPS[pose].filter((q) => q !== quip);
      setQuip(options[Math.floor(Math.random() * options.length)] ?? null);
    }
  };

  const line =
    quip ?? (sleepy ? "Zzz… drop a file to wake me." : lines[lineIndex]);

  return (
    <div className={cn("relative select-none", className)}>
      {glow && (
        // A soft floor shadow, so he sits on the page instead of floating over it.
        <span
          aria-hidden
          className="absolute inset-x-[14%] bottom-[1%] h-[5%] rounded-[50%] bg-ink/15 blur-md"
        />
      )}
      {line && bubble !== "none" && <SpeechBubble text={line} side={bubble} />}

      <button
        type="button"
        onClick={poke}
        aria-label={`${p.alt}. Poke the bear`}
        className="relative block w-full cursor-pointer rounded-lg focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-plum"
      >
        <div
          key={hop}
          className={cn(
            hop ? "animate-hop" : catching ? "animate-lean" : "animate-breathe",
          )}
          onAnimationEnd={(e) => {
            if (e.animationName === "hop") setHop(0);
          }}
        >
          <img
            src={p.src}
            alt=""
            width={p.w}
            height={p.h}
            loading={priority ? "eager" : "lazy"}
            draggable={false}
            className={cn(
              "relative w-full drop-shadow-[0_14px_18px_rgb(34_23_42/0.16)] transition-[filter] duration-700",
              sleepy && "saturate-[.7] brightness-[.85]",
            )}
          />

          {pose === "scan" && (
            <span
              aria-hidden
              className="bear-beam pointer-events-none absolute left-[95%] top-[22%] h-[9%] w-[70%]"
              style={{
                background:
                  "linear-gradient(90deg, oklch(0.85 0.15 300 / 85%), oklch(0.85 0.15 300 / 0%))",
                clipPath: "polygon(0 42%, 100% 0, 100% 100%, 0 58%)",
                filter: "blur(1px)",
              }}
            />
          )}
          {pose === "review" && (
            <span
              aria-hidden
              className="bear-gleam pointer-events-none absolute left-[53%] top-[28%] h-[17%] w-[19%] overflow-hidden rounded-full"
            />
          )}
        </div>
      </button>

      {pose === "done" && burst > 0 && <Confetti key={burst} />}
      {catching && pose === "upload" && <FlyingPapers />}
      {sleepy && <Snooze />}
    </div>
  );
}

function Confetti() {
  const bits = useMemo(
    () =>
      Array.from({ length: 26 }, (_, i) => {
        const angle = (Math.PI * 2 * i) / 26 + Math.random() * 0.4;
        const dist = 90 + Math.random() * 120;
        return {
          cx: `${Math.cos(angle) * dist}px`,
          cy: `${Math.sin(angle) * dist - 60}px`,
          cr: `${Math.random() * 720 - 360}deg`,
          color: CONFETTI_COLORS[i % CONFETTI_COLORS.length],
          delay: Math.random() * 0.15,
          round: i % 3 === 0,
        };
      }),
    [],
  );
  return (
    <div
      aria-hidden
      className="pointer-events-none absolute left-[22%] top-[38%] z-10"
    >
      {bits.map((b, i) => (
        <span
          key={i}
          className={cn(
            "bear-confetti absolute h-2.5 w-1.5",
            b.round && "h-2 w-2 rounded-full",
          )}
          style={
            {
              background: b.color,
              animationDelay: `${b.delay}s`,
              "--cx": b.cx,
              "--cy": b.cy,
              "--cr": b.cr,
            } as CSSProperties
          }
        />
      ))}
    </div>
  );
}

function FlyingPapers() {
  return (
    <div
      aria-hidden
      className="pointer-events-none absolute left-[38%] top-[42%] z-10"
    >
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          className="bear-paper absolute h-9 w-7 rounded-[3px] bg-white shadow-md"
          style={
            {
              animationDelay: `${i * 0.35}s`,
              "--fx": `${(i - 1) * 60}px`,
              "--fr": `${(i - 1) * 25}deg`,
            } as CSSProperties
          }
        >
          <span className="absolute left-1.5 right-1.5 top-2 h-0.5 rounded bg-plum/40" />
          <span className="absolute left-1.5 right-3 top-3.5 h-0.5 rounded bg-plum/25" />
          <span className="absolute left-1.5 right-2 top-5 h-0.5 rounded bg-plum/25" />
        </span>
      ))}
    </div>
  );
}

function Snooze() {
  return (
    <div
      aria-hidden
      className="pointer-events-none absolute right-[18%] top-[8%] z-10 font-display font-bold text-plum"
    >
      {["z", "Z", "Z"].map((z, i) => (
        <span
          key={i}
          className="bear-z absolute"
          style={{ animationDelay: `${i * 0.9}s`, fontSize: `${14 + i * 6}px` }}
        >
          {z}
        </span>
      ))}
    </div>
  );
}

export function useIdle(ms = 45_000) {
  const [idle, setIdle] = useState(false);
  useEffect(() => {
    let id = window.setTimeout(() => setIdle(true), ms);
    const wake = () => {
      setIdle(false);
      window.clearTimeout(id);
      id = window.setTimeout(() => setIdle(true), ms);
    };
    const events = ["pointermove", "keydown", "scroll", "pointerdown"] as const;
    for (const e of events) window.addEventListener(e, wake, { passive: true });
    return () => {
      window.clearTimeout(id);
      for (const e of events) window.removeEventListener(e, wake);
    };
  }, [ms]);
  return idle;
}
