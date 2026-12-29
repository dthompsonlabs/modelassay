import { useSyncExternalStore } from "react";

/** Display settings live in this browser only. theme.js applies them before the page paints. */
export interface Display {
  theme: "system" | "light" | "dark";
  contrast: "system" | "standard" | "high";
  text: "100" | "115" | "130" | "150";
  font: "standard" | "legible";
  colors: "standard" | "safe";
  motion: "system" | "off";
}
export const DEFAULTS: Display = { theme: "system", contrast: "system", text: "100", font: "standard", colors: "standard", motion: "system" };
const KEY = "modelassay-display";
const darkQuery = matchMedia("(prefers-color-scheme: dark)");
const contrastQuery = matchMedia("(prefers-contrast: more)");

function read(): Display {
  try {
    return { ...DEFAULTS, ...(JSON.parse(localStorage.getItem(KEY) ?? "{}") as Partial<Display>) };
  } catch {
    return DEFAULTS;
  }
}

let current = read();
const listeners = new Set<() => void>();

export const isDark = (display: Display) => display.theme === "dark" || (display.theme === "system" && darkQuery.matches);

function apply() {
  const root = document.documentElement.dataset;
  root.theme = isDark(current) ? "dark" : "light";
  root.contrast = current.contrast === "high" || (current.contrast === "system" && contrastQuery.matches) ? "high" : "standard";
  root.text = current.text;
  root.font = current.font;
  root.colors = current.colors;
  root.motion = current.motion;
  current = { ...current };
  for (const listener of listeners) listener();
}

darkQuery.addEventListener("change", apply);
contrastQuery.addEventListener("change", apply);

export function setDisplay(change: Partial<Display>) {
  current = { ...current, ...change };
  try {
    localStorage.setItem(KEY, JSON.stringify(current));
  } catch {
    // Storage can be blocked. The choice still applies until the page closes.
  }
  apply();
}

export const useDisplay = () =>
  useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => current,
  );
