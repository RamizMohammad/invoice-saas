import { useCallback, useSyncExternalStore } from "react";

/** "system" follows the operating system; the other two are fixed. */
export type ThemePref = "light" | "dark" | "system";

const KEY = "beardocs.theme";

/**
 * Runs in <head> before the first paint, so a dark-mode visitor never sees a
 * flash of light. Keep it tiny and dependency-free.
 */
export const THEME_SCRIPT = `(function(){try{var p=localStorage.getItem("${KEY}");var d=p==="dark"||((!p||p==="system")&&matchMedia("(prefers-color-scheme: dark)").matches);document.documentElement.classList.toggle("dark",d)}catch(e){}})()`;

function systemDark() {
  return window.matchMedia("(prefers-color-scheme: dark)").matches;
}

function apply(pref: ThemePref) {
  const dark = pref === "dark" || (pref === "system" && systemDark());
  document.documentElement.classList.toggle("dark", dark);
  document
    .querySelector('meta[name="theme-color"]')
    ?.setAttribute("content", dark ? "#110c15" : "#efece6");
  return dark;
}

// One shared store, so every toggle, the toaster and the meta tag agree.
let current: { pref: ThemePref; dark: boolean } = {
  pref: "system",
  dark: false,
};
const listeners = new Set<() => void>();
let started = false;

function set(pref: ThemePref) {
  current = { pref, dark: apply(pref) };
  listeners.forEach((l) => l());
}

function start() {
  if (started || typeof window === "undefined") return;
  started = true;
  set((localStorage.getItem(KEY) as ThemePref | null) ?? "system");
  window
    .matchMedia("(prefers-color-scheme: dark)")
    .addEventListener(
      "change",
      () => current.pref === "system" && set("system"),
    );
}

const SERVER = { pref: "system" as ThemePref, dark: false };

/** The visitor's theme choice, kept in localStorage and applied to <html>. */
export function useTheme() {
  const state = useSyncExternalStore(
    (l) => {
      listeners.add(l);
      start();
      return () => listeners.delete(l);
    },
    () => current,
    () => SERVER,
  );
  const choose = useCallback((next: ThemePref) => {
    localStorage.setItem(KEY, next);
    set(next);
  }, []);
  return { ...state, choose };
}
