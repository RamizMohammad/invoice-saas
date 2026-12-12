import { useNavigate } from "@tanstack/react-router";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  BookOpenText,
  CornerDownLeft,
  CreditCard,
  FileText,
  FileStack,
  Gauge,
  KeyRound,
  Moon,
  Search,
  Upload,
  Users,
} from "lucide-react";
import type { ExtractionList } from "@/lib/api";
import { headline, supplierOf } from "@/lib/fields";
import { useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";

type Item = {
  id: string;
  label: string;
  hint?: string | undefined;
  group: "Go to" | "Invoices" | "Actions";
  icon: typeof Gauge;
  keys?: string | undefined;
  run: () => void;
};

/** True on Apple platforms, where the shortcut is ⌘K instead of Ctrl K. */
export function isMac() {
  return (
    typeof navigator !== "undefined" &&
    /Mac|iPhone|iPad/.test(navigator.platform)
  );
}

/**
 * Ctrl/⌘ K anywhere in the app: jump to a page, open a recent invoice, or run an
 * action. Also listens for single-key shortcuts (U to upload) when no field has focus.
 */
export function CommandPalette({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { dark, choose } = useTheme();
  const [q, setQ] = useState("");
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLUListElement>(null);

  // Keyboard: Ctrl/⌘K toggles; U uploads when not typing.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        onOpenChange(!open);
        return;
      }
      const t = e.target as HTMLElement | null;
      const typing =
        t &&
        (t.tagName === "INPUT" ||
          t.tagName === "TEXTAREA" ||
          t.tagName === "SELECT" ||
          t.isContentEditable);
      if (
        !open &&
        !typing &&
        !e.metaKey &&
        !e.ctrlKey &&
        !e.altKey &&
        e.key.toLowerCase() === "u"
      ) {
        navigate({ to: "/extract" });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onOpenChange, navigate]);

  useEffect(() => {
    if (open) {
      setQ("");
      setActive(0);
      requestAnimationFrame(() => input.current?.focus());
    }
  }, [open]);

  const go = (to: string) => () => navigate({ to });

  const items = useMemo<Item[]>(() => {
    const pages: Item[] = [
      {
        id: "p-overview",
        label: "Overview",
        group: "Go to",
        icon: Gauge,
        run: go("/dashboard"),
      },
      {
        id: "p-upload",
        label: "Upload invoices",
        group: "Go to",
        icon: Upload,
        keys: "U",
        run: go("/extract"),
      },
      {
        id: "p-docs",
        label: "Documents",
        group: "Go to",
        icon: FileStack,
        run: go("/documents"),
      },
      {
        id: "p-dev",
        label: "Developers",
        hint: "API guide",
        group: "Go to",
        icon: BookOpenText,
        run: go("/developers"),
      },
      {
        id: "p-keys",
        label: "API keys",
        group: "Go to",
        icon: KeyRound,
        run: go("/api-keys"),
      },
      {
        id: "p-team",
        label: "Team",
        group: "Go to",
        icon: Users,
        run: go("/team"),
      },
      {
        id: "p-billing",
        label: "Billing",
        group: "Go to",
        icon: CreditCard,
        run: go("/billing"),
      },
    ];
    const cached = queryClient.getQueryData<ExtractionList>([
      "extractions",
      "recent",
    ]);
    const invoices: Item[] = (cached?.items ?? []).map((e) => ({
      id: e.id,
      label: headline(e.result?.fields) ?? e.file.filename,
      hint: supplierOf(e.result?.fields) ?? e.file.filename,
      group: "Invoices",
      icon: FileText,
      run: () => navigate({ to: "/documents/$id", params: { id: e.id } }),
    }));
    const actions: Item[] = [
      {
        id: "a-theme",
        label: dark ? "Switch to light mode" : "Switch to dark mode",
        group: "Actions",
        icon: Moon,
        run: () => choose(dark ? "light" : "dark"),
      },
    ];
    return [...pages, ...invoices, ...actions];
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, dark]);

  const shown = useMemo(() => {
    const t = q.trim().toLowerCase();
    if (!t) return items;
    return items.filter((i) =>
      `${i.label} ${i.hint ?? ""}`.toLowerCase().includes(t),
    );
  }, [items, q]);

  useEffect(() => setActive(0), [q]);
  useEffect(() => {
    listRef.current
      ?.querySelector<HTMLElement>(`[data-i="${active}"]`)
      ?.scrollIntoView({ block: "nearest" });
  }, [active]);

  if (!open) return null;

  const pick = (i: Item | undefined) => {
    if (!i) return;
    onOpenChange(false);
    i.run();
  };

  let index = -1;
  const groups = (["Go to", "Invoices", "Actions"] as const)
    .map((g) => [g, shown.filter((i) => i.group === g)] as const)
    .filter(([, list]) => list.length);

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center px-4 pt-[12vh]">
      <button
        aria-label="Close"
        className="animate-fade-in absolute inset-0 bg-night/45 backdrop-blur-[3px]"
        onClick={() => onOpenChange(false)}
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Search and jump"
        className="animate-pop relative w-full max-w-[560px] overflow-hidden rounded-xl border border-rule-strong bg-sheet shadow-lift"
        onKeyDown={(e) => {
          if (e.key === "Escape") onOpenChange(false);
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setActive((a) => Math.min(shown.length - 1, a + 1));
          }
          if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((a) => Math.max(0, a - 1));
          }
          if (e.key === "Enter") {
            e.preventDefault();
            pick(shown[active]);
          }
        }}
      >
        <label className="flex items-center gap-3 border-b border-rule px-4">
          <Search className="h-4 w-4 shrink-0 text-pencil" />
          <input
            ref={input}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search pages, invoices and actions"
            aria-label="Search"
            role="combobox"
            aria-expanded="true"
            aria-controls="palette-list"
            aria-activedescendant={
              shown[active] ? `pal-${shown[active].id}` : undefined
            }
            className="h-13 w-full bg-transparent text-[15px] text-ink outline-none placeholder:text-pencil/70"
          />
          <kbd className="rounded border border-rule px-1.5 py-0.5 font-mono text-[10.5px] text-pencil">
            Esc
          </kbd>
        </label>
        <ul
          id="palette-list"
          ref={listRef}
          role="listbox"
          className="max-h-[52vh] overflow-y-auto p-2"
        >
          {groups.length === 0 && (
            <li className="px-3 py-8 text-center text-sm text-pencil">
              Nothing matches "{q.trim()}".
            </li>
          )}
          {groups.map(([g, list]) => (
            <li key={g} role="presentation">
              <p className="px-3 pb-1 pt-2.5 text-[11.5px] font-medium text-pencil">
                {g}
              </p>
              <ul role="presentation">
                {list.map((i) => {
                  index += 1;
                  const me = index;
                  return (
                    <li
                      key={i.id}
                      id={`pal-${i.id}`}
                      data-i={me}
                      role="option"
                      aria-selected={active === me}
                      onMouseMove={() => setActive(me)}
                      onClick={() => pick(i)}
                      className={cn(
                        "flex cursor-pointer items-center gap-3 rounded-md px-3 py-2 text-[14px] text-ink",
                        active === me && "bg-plum-wash",
                      )}
                    >
                      <i.icon
                        className={cn(
                          "h-4 w-4 shrink-0",
                          active === me ? "text-plum" : "text-pencil",
                        )}
                        strokeWidth={1.75}
                      />
                      <span className="truncate font-medium">{i.label}</span>
                      {i.hint && (
                        <span className="truncate text-[13px] text-pencil">
                          {i.hint}
                        </span>
                      )}
                      <span className="ml-auto flex shrink-0 items-center gap-2">
                        {i.keys && (
                          <kbd className="rounded border border-rule px-1.5 font-mono text-[10.5px] text-pencil">
                            {i.keys}
                          </kbd>
                        )}
                        {active === me && (
                          <CornerDownLeft className="h-3.5 w-3.5 text-pencil" />
                        )}
                      </span>
                    </li>
                  );
                })}
              </ul>
            </li>
          ))}
        </ul>
        <div className="flex items-center gap-4 border-t border-rule px-4 py-2 text-[11.5px] text-pencil">
          <span>↑ ↓ to move</span>
          <span>Enter to open</span>
          <span className="ml-auto">{isMac() ? "⌘" : "Ctrl"} K anywhere</span>
        </div>
      </div>
    </div>
  );
}
