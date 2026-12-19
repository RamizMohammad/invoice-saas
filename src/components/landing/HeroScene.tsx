import {
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import { Bear, type Pose } from "@/components/bear/Bear";
import { cn } from "@/lib/utils";

/**
 * The website hero: the bear reads a real-looking invoice in front of you.
 *
 * One loop, about ten seconds: he catches the invoice as it lands, scans it while
 * the highlighter marks each value and the matching result row lands, spots the
 * line that doesn't add up with his magnifier, then gives a thumbs-up with
 * confetti once the total checks out. A speech bubble says what he is doing.
 *
 * The scene leans toward the pointer (a few degrees, eased), pauses when it is
 * off screen or the tab is hidden, and with reduced motion shows the finished
 * read, still.
 */

type Beat = {
  at: number;
  pose: Pose;
  /** How many values are marked so far (0 to 5). */
  marked: number;
  say: string;
  sheet?: boolean;
  catching?: boolean;
  cheer?: boolean;
};

const BEATS: Beat[] = [
  { at: 0, pose: "upload", marked: 0, say: "New invoice in.", catching: true },
  { at: 700, pose: "upload", marked: 0, say: "New invoice in.", sheet: true },
  { at: 1500, pose: "scan", marked: 0, say: "Reading it…", sheet: true },
  {
    at: 2100,
    pose: "scan",
    marked: 1,
    say: "GSTIN is valid.",
    sheet: true,
  },
  {
    at: 2900,
    pose: "scan",
    marked: 2,
    say: "Invoice number, from the QR.",
    sheet: true,
  },
  { at: 3700, pose: "scan", marked: 3, say: "Date looks right.", sheet: true },
  {
    at: 4700,
    pose: "review",
    marked: 4,
    say: "Hmm. 6 × 720 is 4,320, not 4,400.",
    sheet: true,
  },
  {
    at: 7000,
    pose: "done",
    marked: 5,
    say: "Total adds up. One line to check.",
    sheet: true,
    cheer: true,
  },
];
const LOOP = 10_800;
const FINAL = BEATS[BEATS.length - 1]!;

function useReducedMotion() {
  const [reduce, setReduce] = useState(false);
  useEffect(() => {
    const m = window.matchMedia("(prefers-reduced-motion: reduce)");
    const f = () => setReduce(m.matches);
    f();
    m.addEventListener("change", f);
    return () => m.removeEventListener("change", f);
  }, []);
  return reduce;
}

/** Plays the beats while the scene is on screen and the tab is visible. */
function useBeats(target: React.RefObject<HTMLElement | null>, still: boolean) {
  const [i, setI] = useState(0);
  const [cheer, setCheer] = useState(0);
  const [running, setRunning] = useState(false);

  useEffect(() => {
    const el = target.current;
    if (!el || still) return;
    let seen = false;
    const sync = () =>
      setRunning(seen && document.visibilityState === "visible");
    const io = new IntersectionObserver(
      ([e]) => {
        seen = !!e?.isIntersecting;
        sync();
      },
      { threshold: 0.2 },
    );
    io.observe(el);
    document.addEventListener("visibilitychange", sync);
    return () => {
      io.disconnect();
      document.removeEventListener("visibilitychange", sync);
    };
  }, [target, still]);

  useEffect(() => {
    if (!running) return;
    const timers: number[] = [];
    const play = () => {
      BEATS.forEach((b, k) =>
        timers.push(
          window.setTimeout(() => {
            setI(k);
            if (b.cheer) setCheer((c) => c + 1);
          }, b.at),
        ),
      );
      timers.push(window.setTimeout(play, LOOP));
    };
    play();
    return () => timers.forEach((t) => window.clearTimeout(t));
  }, [running]);

  return { beat: still ? FINAL : BEATS[i]!, cheer: still ? 0 : cheer };
}

/** Pointer position over the scene, -0.5 to 0.5 on each axis, eased by CSS. */
function useTilt(still: boolean) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || still) return;
    const host = el.closest("section") ?? el;
    let frame = 0;
    const move = (e: PointerEvent) => {
      if (e.pointerType !== "mouse") return;
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const r = el.getBoundingClientRect();
        const x = (e.clientX - (r.left + r.width / 2)) / window.innerWidth;
        const y = (e.clientY - (r.top + r.height / 2)) / window.innerHeight;
        el.style.setProperty(
          "--px",
          Math.max(-0.5, Math.min(0.5, x)).toFixed(3),
        );
        el.style.setProperty(
          "--py",
          Math.max(-0.5, Math.min(0.5, y)).toFixed(3),
        );
      });
    };
    const leave = () => {
      el.style.setProperty("--px", "0");
      el.style.setProperty("--py", "0");
    };
    host.addEventListener("pointermove", move as EventListener);
    host.addEventListener("pointerleave", leave);
    return () => {
      cancelAnimationFrame(frame);
      host.removeEventListener("pointermove", move as EventListener);
      host.removeEventListener("pointerleave", leave);
    };
  }, [still]);
  return ref;
}

function Mark({
  on,
  children,
  className,
}: {
  on: boolean;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "hero-mark rounded-[2px] px-[3px]",
        on && "is-on",
        className,
      )}
    >
      {children}
    </span>
  );
}

function Row({
  on,
  label,
  children,
}: {
  on: boolean;
  label: string;
  children: ReactNode;
}) {
  return (
    <div
      className={cn(
        "grid grid-cols-[110px_1fr] gap-3 border-b border-[#3a2840] py-[7px] transition-[opacity,transform] duration-500 last:border-0",
        on ? "translate-x-0 opacity-100" : "-translate-x-1.5 opacity-20",
      )}
    >
      <span className="text-[#a796ad]">{label}</span>
      <span>{children}</span>
    </div>
  );
}

export function HeroScene({ className }: { className?: string }) {
  const still = useReducedMotion();
  const tilt = useTilt(still);
  const { beat, cheer } = useBeats(tilt, still);
  const m = beat.marked;
  const sheet = still || !!beat.sheet;

  const layer = (depth: number): CSSProperties => ({
    transform: `translate3d(calc(var(--px, 0) * ${depth}px), calc(var(--py, 0) * ${depth}px), 0)`,
  });

  return (
    <div
      ref={tilt}
      aria-hidden
      className={cn(
        "hero-scene relative min-h-[600px] [perspective:1400px]",
        className,
      )}
    >
      {/* the desk sheet behind */}
      <div
        className="hero-ease absolute left-[4%] top-[18px] h-[540px] w-[78%]"
        style={layer(-10)}
      >
        <div className="h-full w-full -rotate-6 rounded-[4px] bg-[#3a2840]" />
      </div>

      {/* the invoice */}
      <div
        className="hero-ease relative w-[min(470px,88%)]"
        style={{
          transform:
            "rotateY(calc(var(--px, 0) * 10deg)) rotateX(calc(var(--py, 0) * -8deg))",
        }}
      >
        <div
          className={cn(
            "theme-paper hero-float relative -rotate-[1.6deg] rounded-[4px] bg-[#fbfaf7] px-8 pb-[34px] pt-[30px] text-[13px] leading-[1.5] text-[#2a2230] shadow-[0_40px_80px_-30px_rgba(0,0,0,.7),0_2px_0_rgba(0,0,0,.2)] transition-[opacity,translate] duration-700 ease-[cubic-bezier(.2,.8,.2,1)]",
            sheet ? "translate-y-0 opacity-100" : "-translate-y-6 opacity-0",
          )}
        >
          <div className="flex items-start justify-between gap-4 border-b-[1.5px] border-[#2a2230] pb-3.5">
            <div>
              <div className="text-[15px] font-bold">
                Shree Electricals Pvt Ltd
              </div>
              <div className="text-[#6a6170]">Plot 14, MIDC Bhosari, Pune</div>
              <div className="mt-1">
                GSTIN{" "}
                <Mark on={m >= 1} className="font-mono">
                  27AABCS1429B1ZB
                </Mark>
              </div>
            </div>
            <div className="text-right">
              <div className="text-[12px] font-bold tracking-[.06em]">
                TAX INVOICE
              </div>
              <div className="mt-1.5">
                No. <Mark on={m >= 2}>SE/25-26/1741</Mark>
              </div>
              <div>
                Date <Mark on={m >= 3}>04-12-2026</Mark>
              </div>
            </div>
          </div>
          <div className="mt-4 grid grid-cols-[1fr_40px_70px_80px] gap-x-2.5 gap-y-1.5 text-[12.5px]">
            <span className="text-[#6a6170]">Description</span>
            <span className="text-right text-[#6a6170]">Qty</span>
            <span className="text-right text-[#6a6170]">Rate</span>
            <span className="text-right text-[#6a6170]">Amount</span>
            <span>Copper cable 2.5 sq mm</span>
            <span className="text-right">4</span>
            <span className="text-right">2,450.00</span>
            <span className="text-right">9,800.00</span>
            <span>MCB 32A double pole</span>
            <span className="text-right">10</span>
            <span className="text-right">385.00</span>
            <span className="text-right">3,850.00</span>
            <span>Cable tray 100 mm</span>
            <span className="text-right">6</span>
            <span className="text-right">720.00</span>
            <span className="text-right">
              <Mark
                on={m >= 4}
                className={cn(
                  "transition-shadow duration-500",
                  m >= 4 && "shadow-[inset_0_-2px_0_#b42318]",
                )}
              >
                4,400.00
              </Mark>
            </span>
          </div>
          <div className="mt-[18px] grid grid-cols-[1fr_auto] justify-items-end gap-x-4 gap-y-1 border-t border-[#d9d2c6] pt-3">
            <span className="justify-self-start text-[#6a6170]">
              Taxable value
            </span>
            <span>18,050.00</span>
            <span className="justify-self-start text-[#6a6170]">IGST 18%</span>
            <span>3,249.00</span>
            <span className="justify-self-start font-bold">Invoice total</span>
            <Mark on={m >= 5} className="text-[15px] font-bold">
              ₹21,299.00
            </Mark>
          </div>
          {/* the scanner's light passing down the page while he reads */}
          {beat.pose === "scan" && !still && (
            <span className="hero-scanline pointer-events-none absolute inset-x-4 top-6 h-10 rounded-full" />
          )}
        </div>
      </div>

      {/* the bear, and what he is saying */}
      <div
        className="hero-ease absolute -bottom-8 -left-[34px] z-[3] w-[210px]"
        style={layer(18)}
      >
        <div
          key={beat.say}
          className="hero-bubble absolute -top-16 left-[22%] w-max max-w-[13.5rem] rounded-2xl rounded-bl-[4px] bg-[#fbfaf7] px-3.5 py-2 text-[13.5px] font-semibold leading-snug text-[#1c1020] shadow-[0_14px_30px_-12px_rgba(0,0,0,.6)]"
        >
          {beat.say}
        </div>
        <Bear
          pose={beat.pose}
          catching={!!beat.catching && !still}
          celebrate={cheer}
          glow={false}
          priority
          className="drop-shadow-[0_24px_30px_rgba(0,0,0,.5)]"
        />
      </div>

      {/* what Bear Docs hands back */}
      <div
        className="hero-ease absolute bottom-0 right-0 w-[min(380px,82%)]"
        style={layer(26)}
      >
        <div className="rounded-[14px] border border-[#4a3552] bg-[#2a1830] px-[22px] py-5 text-[#f1e9f2] shadow-[0_30px_60px_-24px_rgba(0,0,0,.8)]">
          <div className="flex items-baseline justify-between text-[13px] text-[#a796ad]">
            <span className="text-[15px] font-semibold text-[#f1e9f2]">
              {m >= 5 ? "Read in 6.4 seconds" : "Reading…"}
            </span>
            <span className="tabular">
              {m >= 5
                ? "9 of 10 checks passed"
                : `${Math.min(m, 4)} of 5 values`}
            </span>
          </div>
          <div className="mt-3.5 text-[14px]">
            <Row on={m >= 1} label="Supplier GSTIN">
              <span className="font-mono text-[13px]">27AABCS1429B1ZB</span>
            </Row>
            <Row on={m >= 2} label="Invoice no.">
              SE/25-26/1741
            </Row>
            <Row on={m >= 3} label="Date">
              4 Dec 2026
            </Row>
            <Row on={m >= 4} label="Line 3">
              <span className="text-[#ff9c8f]">
                6 × 720 is 4,320, not 4,400
              </span>
            </Row>
            <Row on={m >= 5} label="Total">
              <span className="font-semibold">
                ₹21,299.00{" "}
                <span className="text-[13px] font-medium text-[#7fd8ae]">
                  adds up
                </span>
              </span>
            </Row>
          </div>
        </div>
      </div>
    </div>
  );
}
