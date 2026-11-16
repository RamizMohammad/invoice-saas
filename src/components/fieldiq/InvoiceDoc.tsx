import type { Box } from "@/lib/invoice";
import { cn } from "@/lib/utils";

export function InvoiceDoc({ boxes = [], active, onSelect, scanning, scanY, className }: { boxes?: { key: string; box: Box | null }[]; active?: string | null; onSelect?: (k: string) => void; scanning?: boolean; scanY?: number | null; className?: string }) {
  return (
    <div className={cn("relative aspect-[3/4] w-full overflow-hidden rounded-xl bg-foreground font-mono text-[clamp(5px,2.6cqw,11px)] text-primary shadow-2xl", className)}>
      {([
        [6, 4, 46, 8, <p className="text-[1.15em] font-bold leading-tight">Northwind Supplies Ltd.</p>],
        [6, 12, 38, 4, <p className="opacity-60">GSTIN 27AAACN1234F1Z5</p>],
        [62, 5, 32, 5, <p className="text-right font-bold">INV-2026-0481</p>],
        [62, 11, 32, 4, <p className="text-right opacity-70">Date 2026-11-02</p>],
        [62, 16, 32, 4, <p className="text-right opacity-70">Due 2026-12-02</p>],
        [6, 24, 44, 8, <div><p className="opacity-50">BILL TO</p><p className="font-bold">Acme Finance Pvt. Ltd.</p></div>],
        [6, 38, 88, 26, <div className="space-y-[4%]"><div className="flex justify-between border-b border-background/20 pb-1 opacity-50"><span>Item</span><span>Amount</span></div>{[["Paper A4 × 200", "18,000.00"], ["Toner cartridge × 6", "21,300.00"], ["Courier", "3,000.00"]].map(([x, y]) => <div key={x} className="flex justify-between"><span>{x}</span><span>{y}</span></div>)}</div>],
        [60, 68, 34, 4, <p className="flex justify-between"><span className="opacity-60">Subtotal</span>42,300.00</p>],
        [60, 73, 34, 4, <p className="flex justify-between"><span className="opacity-60">Tax</span>7,614.00</p>],
        [60, 78, 34, 6, <p className="flex justify-between text-[1.3em] font-bold"><span>Total</span>₹49,914.00</p>],
        [6, 88, 60, 6, <p className="opacity-60">HDFC · A/C ****4821 · IFSC HDFC0001234</p>],
      ] as const).map(([x, y, w, h, el], i) => <div key={i} className="absolute flex items-center px-[1%]" style={{ left: `${x}%`, top: `${y}%`, width: `${w}%`, height: `${h}%` }}><div className="w-full">{el}</div></div>)}
      {boxes.map(({ key, box }, i) => box && (
        <button key={key} type="button" aria-label={`Highlight ${key}`} onClick={() => onSelect?.(key)}
          style={{ left: `${box.x}%`, top: `${box.y}%`, width: `${box.w}%`, height: `${box.h}%`, animationDelay: `${i * 0.12}s` }}
          className={cn("absolute animate-box-in rounded-md border-2 transition-all", active === key ? "border-gold bg-gold/25 glow" : "border-primary bg-primary/15 hover:bg-primary/25")} />
      ))}
      {scanning && <div className="absolute inset-x-0 h-[3px] animate-scan bg-primary glow" />}
      {scanY != null && (
        <>
          <div className="absolute inset-x-0 h-[16%] bg-gradient-to-b from-transparent to-primary/20" style={{ top: `${Math.max(0, scanY - 16)}%` }} />
          <div className="absolute inset-x-0 h-[3px] bg-primary glow" style={{ top: `${scanY}%` }} />
        </>
      )}
    </div>
  );
}
