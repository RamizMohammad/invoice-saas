import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
} from "react";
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

const CONFETTI_COLORS = [
  "var(--plum)",
  "var(--highlight)",
  "var(--tick)",
  "var(--ink)",
  "var(--plum-wash)",
];

/**
 * The Bear Docs mascot. He is not a toy: he only changes when something real
 * happens in the product.
 *
 * - A new `pose` crossfades from the old one on a shared baseline, so it reads
 *   as the same bear moving, not a picture being swapped.
 * - `catching` (a file is dragged over) makes him lean in and catch pages.
 * - `sleepy` (the person has been idle) dims him and brings out the Z's.
 * - Bumping `celebrate` (a batch finished) gives one small hop and confetti.
 * - The scanner beam and magnifier gleam run only in those poses.
 *
 * Decorative: hidden from screen readers, the page says what happened in words.
 * Motion respects prefers-reduced-motion.
 */
export function Bear({
  pose = "read",
  className,
  catching = false,
  sleepy = false,
  celebrate = 0,
  glow = true,
  priority = false,
}: {
  pose?: Pose;
  className?: string | undefined;
  catching?: boolean;
  sleepy?: boolean;
  /** Bump to celebrate once (a hop and confetti). */
  celebrate?: number;
  /** A soft floor shadow under his feet. */
  glow?: boolean;
  priority?: boolean;
}) {
  const p = POSES[pose];
  const [leaving, setLeaving] = useState<Pose | null>(null);
  const shown = useRef(pose);
  const hopRef = useRef<HTMLDivElement>(null);
  const [burst, setBurst] = useState(0);

  // Crossfade: keep the outgoing pose on top while it fades away.
  useEffect(() => {
    if (shown.current === pose) return;
    setLeaving(shown.current);
    shown.current = pose;
  }, [pose]);

  // Only when the page says something finished, never on load.
  useEffect(() => {
    if (celebrate > 0) {
      setBurst((b) => b + 1);
      if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        hopRef.current?.animate?.(
          [
            { transform: "translateY(0) scale(1)" },
            { transform: "translateY(0) scale(1.06, 0.92)", offset: 0.2 },
            {
              transform: "translateY(-28px) rotate(-4deg) scale(0.97, 1.04)",
              offset: 0.5,
            },
            {
              transform: "translateY(0) rotate(3deg) scale(1.04, 0.96)",
              offset: 0.75,
            },
            { transform: "translateY(0) scale(1)" },
          ],
          { duration: 700, easing: "cubic-bezier(0.3, 0.7, 0.3, 1)" },
        );
      }
    }
  }, [celebrate]);

  const img = (k: Pose, extra?: string) => (
    <img
      src={POSES[k].src}
      alt=""
      width={POSES[k].w}
      height={POSES[k].h}
      loading={priority ? "eager" : "lazy"}
      draggable={false}
      className={cn(
        "w-full drop-shadow-[0_14px_18px_rgb(34_23_42/0.16)] transition-[filter] duration-700",
        sleepy && "saturate-[.7] brightness-[.88]",
        extra,
      )}
    />
  );

  return (
    <div
      aria-hidden
      className={cn("pointer-events-none relative select-none", className)}
    >
      {glow && (
        <span className="absolute inset-x-[14%] bottom-[1%] h-[5%] rounded-[50%] bg-ink/15 blur-md" />
      )}
      <div ref={hopRef} className="origin-bottom">
        <div className={catching ? "animate-lean" : "animate-breathe"}>
          <div
            key={pose}
            className={cn("relative", leaving && "animate-pose-in")}
          >
            {img(pose)}
            {pose === "scan" && (
              <span
                className="bear-beam absolute left-[95%] top-[22%] h-[9%] w-[70%]"
                style={{
                  background:
                    "linear-gradient(90deg, oklch(0.85 0.15 300 / 85%), oklch(0.85 0.15 300 / 0%))",
                  clipPath: "polygon(0 42%, 100% 0, 100% 100%, 0 58%)",
                  filter: "blur(1px)",
                }}
              />
            )}
            {pose === "review" && (
              <span className="bear-gleam absolute left-[53%] top-[28%] h-[17%] w-[19%] overflow-hidden rounded-full" />
            )}
          </div>
          {leaving && (
            <div
              className="animate-pose-out absolute inset-x-0 bottom-0"
              onAnimationEnd={() => setLeaving(null)}
            >
              {img(leaving)}
            </div>
          )}
        </div>
      </div>

      {burst > 0 && <Confetti key={burst} />}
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
