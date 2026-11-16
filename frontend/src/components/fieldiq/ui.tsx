import { useEffect, useRef, type ReactNode } from "react";
import { cn } from "@/lib/utils";

export function GlassCard({ className, children }: { className?: string; children: ReactNode }) {
  return <div className={cn("glass rounded-2xl p-6 transition-transform duration-300 hover:-translate-y-1", className)}>{children}</div>;
}
export function GradientButton({ className, children, ...p }: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button {...p} className={cn("inline-flex items-center justify-center gap-2 rounded-full bg-brand px-6 py-3 text-sm font-semibold text-primary-foreground glow transition hover:scale-[1.03] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:opacity-50", className)}>{children}</button>;
}
export function GhostButton({ className, children, ...p }: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button {...p} className={cn("glass inline-flex items-center justify-center gap-2 rounded-full px-6 py-3 text-sm font-semibold transition hover:bg-foreground/25", className)}>{children}</button>;
}
export function Reveal({ children, className }: { children: ReactNode; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current; if (!el) return;
    const io = new IntersectionObserver(([e]) => e?.isIntersecting && (el.classList.add("in"), io.disconnect()), { threshold: 0.15 });
    io.observe(el); return () => io.disconnect();
  }, []);
  return <div ref={ref} className={cn("reveal", className)}>{children}</div>;
}
export function Eyebrow({ children }: { children: ReactNode }) {
  return <p className="mb-3 font-mono text-xs uppercase tracking-[0.25em] text-accent">{children}</p>;
}
