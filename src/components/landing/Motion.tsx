import { useEffect, useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";

/**
 * Slow, soft light drifting behind the landing page: a lamp-yellow pool, a plum glow
 * and a faint cool tone, under a fine paper grain. Fixed to the viewport so every
 * section flows over the same light.
 */
export function FlowBackground() {
  return (
    <div
      aria-hidden
      className="pointer-events-none fixed inset-0 -z-10 overflow-hidden"
    >
      <div className="flow-blob flow-a -top-[18vh] -left-[12vw] h-[62vh] w-[52vw] bg-[rgb(243_213_78/0.34)] dark:bg-[rgb(243_213_78/0.09)]" />
      <div className="flow-blob flow-b top-[22vh] -right-[14vw] h-[70vh] w-[56vw] bg-[rgb(170_60_120/0.2)] dark:bg-[rgb(142_47_102/0.42)]" />
      <div className="flow-blob flow-c -bottom-[24vh] left-[18vw] h-[55vh] w-[48vw] bg-[rgb(120_150_200/0.2)] dark:bg-[rgb(90_70_140/0.26)]" />
      <div className="flow-grain absolute inset-0" />
    </div>
  );
}

/** Fades and lifts its children into place the first time they scroll into view. */
export function Reveal({
  children,
  delay = 0,
  className,
  as: Tag = "div",
}: {
  children: ReactNode;
  delay?: number;
  className?: string;
  as?: "div" | "section";
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(
      ([e]) => {
        if (e?.isIntersecting) {
          el.classList.add("is-in");
          io.disconnect();
        }
      },
      { threshold: 0.12, rootMargin: "0px 0px -8% 0px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);
  return (
    <Tag
      ref={ref}
      className={cn("reveal", className)}
      style={{ ["--reveal-delay" as string]: `${delay}ms` }}
    >
      {children}
    </Tag>
  );
}

/** True once the element has scrolled into view (and stays true). */
export function useInView<T extends Element>(threshold = 0.25) {
  const ref = useRef<T>(null);
  const [inView, setInView] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(
      ([e]) => {
        if (e?.isIntersecting) {
          setInView(true);
          io.disconnect();
        }
      },
      { threshold },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [threshold]);
  return [ref, inView] as const;
}

/** Counts a figure up from zero the first time it comes into view. */
export function CountUp({ value, ms = 1100 }: { value: number; ms?: number }) {
  const [ref, inView] = useInView<HTMLSpanElement>(0.6);
  const [n, setN] = useState(value);
  useEffect(() => {
    if (!inView) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let raf = 0;
    const t0 = performance.now();
    const tick = (t: number) => {
      const k = Math.min(1, (t - t0) / ms);
      setN(Math.round(value * (1 - Math.pow(1 - k, 3))));
      if (k < 1) raf = requestAnimationFrame(tick);
    };
    setN(0);
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [inView, value, ms]);
  return (
    <span ref={ref}>
      <span aria-hidden>{n.toLocaleString("en-IN")}</span>
      <span className="sr-only">{value.toLocaleString("en-IN")}</span>
    </span>
  );
}
