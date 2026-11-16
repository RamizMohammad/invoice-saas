import { useEffect, useRef, useState, type CSSProperties } from "react";
import { cn } from "@/lib/utils";
import mascot from "@/assets/mascot.png";

type Motion = "bob" | "sway" | "alive" | "still";

/**
 * FieldIQ bear mascot.
 *
 * `motion` drives a looping CSS keyframe on the image itself, `parallax` adds a
 * pointer-following offset on the wrapper so the two transforms never fight.
 */
export function Mascot({
  className,
  imgClassName,
  alt = "FieldIQ bear mascot reading an invoice",
  motion = "bob",
  parallax = false,
  glow = true,
  fade = true,
  shadow = false,
  src = mascot,
}: {
  className?: string;
  imgClassName?: string;
  alt?: string;
  motion?: Motion;
  parallax?: boolean;
  glow?: boolean;
  fade?: boolean;
  shadow?: boolean;
  src?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [hop, setHop] = useState(0);

  useEffect(() => {
    if (!parallax) return;
    const el = ref.current;
    if (!el) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

    let frame = 0;
    const onMove = (e: PointerEvent) => {
      if (frame) return;
      frame = window.requestAnimationFrame(() => {
        frame = 0;
        const r = el.getBoundingClientRect();
        const x = (e.clientX - (r.left + r.width / 2)) / (window.innerWidth / 2);
        const y = (e.clientY - (r.top + r.height / 2)) / (window.innerHeight / 2);
        const cx = Math.max(-1, Math.min(1, x));
        const cy = Math.max(-1, Math.min(1, y));
        el.style.setProperty("--px", `${(cx * 16).toFixed(1)}px`);
        el.style.setProperty("--py", `${(cy * 12).toFixed(1)}px`);
        el.style.setProperty("--pr", `${(cx * 2.5).toFixed(2)}deg`);
      });
    };

    window.addEventListener("pointermove", onMove, { passive: true });
    return () => {
      window.removeEventListener("pointermove", onMove);
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, [parallax]);

  return (
    <div
      ref={ref}
      style={{ "--px": "0px", "--py": "0px", "--pr": "0deg" } as CSSProperties}
      onClick={() => setHop((h) => h + 1)}
      className={cn("mascot relative cursor-pointer", parallax && "mascot-parallax", className)}
    >
      {glow && <span aria-hidden className="absolute inset-[10%] rounded-full bg-accent/30 blur-3xl" />}
      {shadow && <span aria-hidden className="absolute bottom-[2%] left-1/2 h-[9%] w-[70%] -translate-x-1/2 rounded-full bg-primary/50 blur-md" />}
      <img
        key={hop}
        onAnimationEnd={(e) => { if (hop && e.animationName === "hop") setHop(0); }}
        src={src}
        alt={alt}
        width={1024}
        height={1152}
        loading="lazy"
        className={cn(
          "relative w-full select-none",
          hop ? "animate-hop" : motion === "bob" && "animate-bob",
          !hop && motion === "alive" && "animate-alive",
          !hop && motion === "sway" && "animate-sway",
          fade && "[mask-image:linear-gradient(180deg,black_72%,transparent_97%)]",
          imgClassName,
        )}
      />
    </div>
  );
}
