export function GeometricBackground({ word = "IQ" }: { word?: string }) {
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0 flex items-center justify-center overflow-hidden">
      <span className="text-giant select-none text-[clamp(14rem,42vw,40rem)] opacity-90 [mask-image:linear-gradient(180deg,black_45%,transparent_95%)]">{word}</span>
    </div>
  );
}
export function Logo() {
  return (
    <span className="flex items-center gap-2 font-display text-lg font-bold">
      <svg viewBox="0 0 32 32" className="h-7 w-7"><polygon points="16,2 29,9.5 29,22.5 16,30 3,22.5 3,9.5" className="fill-primary" /><path d="M11 11h10M11 16h7M11 21h4" className="stroke-primary-foreground" strokeWidth="2.2" strokeLinecap="round" /></svg>
      Field<span className="text-accent">IQ</span>
    </span>
  );
}
