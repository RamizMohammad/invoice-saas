import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Bear, type Pose } from "@/components/bear/Bear";
import { cn } from "@/lib/utils";

/**
 * "How it works" as a short film: the steps play one after another, in a loop.
 *
 * The step that is playing lifts onto a glossy plum stage, its bear springs up
 * and the work of that step happens beside him: invoices drop into his arms,
 * values fly off the scanner, a checklist ticks itself (one line fails), rows
 * file into a CSV. A bar above the steps shows how far along the loop is.
 *
 * It plays only while on screen and the tab is visible. With reduced motion
 * every step shows its finished stage, still.
 */

type Step = { pose: Pose; title: string; body: string };

const STEP_MS = 3200;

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

/** Which step is playing, and a counter that bumps each time one starts. */
function useReel(count: number, still: boolean) {
  const ref = useRef<HTMLOListElement>(null);
  const [state, setState] = useState({ at: 0, take: 0 });
  const [running, setRunning] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el || still) return;
    let seen = false;
    const sync = () =>
      setRunning(seen && document.visibilityState === "visible");
    const io = new IntersectionObserver(
      ([e]) => {
        seen = !!e?.isIntersecting;
        sync();
      },
      { threshold: 0.35 },
    );
    io.observe(el);
    document.addEventListener("visibilitychange", sync);
    return () => {
      io.disconnect();
      document.removeEventListener("visibilitychange", sync);
    };
  }, [still]);

  useEffect(() => {
    if (!running) return;
    const t = window.setInterval(
      () => setState((s) => ({ at: (s.at + 1) % count, take: s.take + 1 })),
      STEP_MS,
    );
    return () => window.clearInterval(t);
  }, [running, count]);

  return { ref, ...state, running };
}

const d = (ms: number): CSSProperties => ({ animationDelay: `${ms}ms` });

/** Invoices dropping onto the pile in his arms. */
function Drop() {
  return (
    <div className="absolute right-4 top-5 h-[120px] w-[74px]">
      {[0, 1, 2].map((i) => (
        <div
          key={i}
          className="reel-drop gloss-paper absolute left-0 h-[46px] w-[64px] rounded-[5px] px-2 pt-2"
          style={{
            ...d(i * 380),
            top: `${64 - i * 9}px`,
            rotate: `${[-6, 4, -2][i]}deg`,
          }}
        >
          <div className="h-[3px] w-7 rounded-full bg-[#6e2350]" />
          <div className="mt-1.5 h-[2px] w-11 rounded-full bg-[#d9cfd6]" />
          <div className="mt-1 h-[2px] w-9 rounded-full bg-[#d9cfd6]" />
          <div className="mt-1 h-[2px] w-10 rounded-full bg-[#d9cfd6]" />
        </div>
      ))}
    </div>
  );
}

/** Values flying off the scanner into a neat column. */
function Read() {
  const chips = ["GSTIN", "Date", "₹21,299"];
  return (
    <div className="absolute right-3 top-6 flex flex-col items-end gap-2">
      {chips.map((c, i) => (
        <span
          key={c}
          className="reel-chip gloss-chip rounded-full px-2.5 py-1 text-[12px] font-semibold"
          style={d(250 + i * 420)}
        >
          {c}
        </span>
      ))}
    </div>
  );
}

/** A checklist that ticks itself; one line does not add up. */
function Check() {
  const rows: [string, boolean][] = [
    ["GSTIN", true],
    ["Tax", true],
    ["Line 3", false],
    ["Total", true],
  ];
  return (
    <div className="gloss-paper absolute right-3 top-5 w-[92px] rounded-[8px] px-2.5 py-2">
      {rows.map(([label, ok], i) => (
        <div
          key={label}
          className="flex items-center justify-between py-[3px] text-[11.5px] font-medium text-[#2a2230]"
        >
          {label}
          <span
            className={cn(
              "reel-tick grid size-4 place-items-center rounded-full text-[9px] font-bold text-white",
              ok ? "gloss-tick" : "gloss-cross reel-shake",
            )}
            style={d(200 + i * 420)}
          >
            {ok ? "✓" : "!"}
          </span>
        </div>
      ))}
    </div>
  );
}

/** Rows filing into a CSV, then a small burst. */
function Export() {
  return (
    <>
      <div className="gloss-paper absolute right-3 top-5 w-[84px] rounded-[8px] px-2 pb-2 pt-1.5">
        <div className="mb-1 flex items-center gap-1 text-[10.5px] font-bold text-[#1e6a50]">
          <span className="rounded-[3px] bg-[#1e6a50] px-1 text-[9px] text-white">
            CSV
          </span>
          march.csv
        </div>
        {[0, 1, 2, 3].map((i) => (
          <div
            key={i}
            className="reel-row mt-1 grid grid-cols-[1fr_14px] gap-1"
            style={d(150 + i * 300)}
          >
            <span className="h-[5px] rounded-full bg-[#d9cfd6]" />
            <span className="h-[5px] rounded-full bg-[#6e2350]" />
          </div>
        ))}
      </div>
      <div className="pointer-events-none absolute left-[70px] top-[44%]">
        {[
          [-46, -60, "#f3d54e"],
          [-10, -78, "#ffffff"],
          [30, -66, "#7fd8ae"],
          [52, -30, "#f3d54e"],
          [-60, -22, "#f5c2de"],
          [12, -92, "#f5c2de"],
        ].map(([x, y, c], i) => (
          <span
            key={i}
            className="reel-confetti absolute h-2 w-1.5 rounded-[1px]"
            style={
              {
                background: c,
                "--x": `${x}px`,
                "--y": `${y}px`,
                ...d(1500 + i * 40),
              } as CSSProperties
            }
          />
        ))}
      </div>
    </>
  );
}

const SCENES = [Drop, Read, Check, Export];

export function StepsReel({ steps }: { steps: readonly Step[] }) {
  const still = useReducedMotion();
  const { ref, at, take, running } = useReel(steps.length, still);

  return (
    <ol ref={ref} className="mt-14 grid gap-y-10 sm:grid-cols-2 lg:grid-cols-4">
      {steps.map((s, i) => {
        const live = still || i === at;
        const done = !still && i < at;
        const Scene = SCENES[i] ?? Drop;
        return (
          <li
            key={s.title}
            className={cn(
              "relative pt-[26px] sm:px-3.5",
              i === 0 && "sm:pl-0",
              i === steps.length - 1 && "sm:pr-0",
            )}
          >
            {/* progress through the loop */}
            <span className="absolute inset-x-0 top-0 h-[3px] overflow-hidden rounded-full bg-rule sm:mx-1.5">
              <span
                key={live ? `on-${take}` : done ? "done" : "off"}
                className={cn(
                  "block h-full origin-left rounded-full bg-plum",
                  live && running && "reel-progress",
                  live && !running && "scale-x-0",
                  !live && (done ? "scale-x-100" : "scale-x-0"),
                  still && "scale-x-100",
                )}
                style={{ animationDuration: `${STEP_MS}ms` }}
              />
            </span>

            <div className="flex items-baseline gap-3">
              <span
                className={cn(
                  "font-display text-[44px] font-extrabold tracking-[-0.04em] transition-colors duration-500",
                  live ? "text-plum" : "text-rule-strong",
                )}
              >
                {i + 1}
              </span>
            </div>

            {/* the stage */}
            <div
              className={cn(
                "reel-stage relative mt-3 h-[196px] overflow-hidden rounded-[22px]",
                live && "is-live",
              )}
            >
              <div
                key={live ? `bear-${take}` : "rest"}
                className={cn(
                  "absolute -bottom-3 left-1",
                  live && !still && "reel-pop",
                )}
              >
                <Bear
                  pose={s.pose}
                  glow={false}
                  className={cn(
                    "w-[150px] drop-shadow-[0_12px_14px_rgba(26,10,30,.35)]",
                    !still && "reel-breathe",
                  )}
                />
              </div>
              {live && <Scene key={`scene-${take}`} />}
            </div>

            <h3 className="mb-2 mt-5 text-[20px] font-bold">{s.title}</h3>
            <p className="leading-[1.55] text-pencil">{s.body}</p>
          </li>
        );
      })}
    </ol>
  );
}
