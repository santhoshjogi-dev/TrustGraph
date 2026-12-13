/**
 * Theme system: light / dark / system, persisted in localStorage and applied
 * via a `data-theme` attribute on <html>. Components read semantic CSS
 * variables; charts (which need concrete SVG colors) use useChartTheme(),
 * which resolves the same tokens through getComputedStyle and re-renders on
 * every theme change. No page reload, no color inversion.
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

export type ThemePreference = "light" | "dark" | "system";

const STORAGE_KEY = "trustgraph.theme";

interface ThemeContextValue {
  pref: ThemePreference;
  resolved: "light" | "dark";
  setPref: (value: ThemePreference) => void;
}

const ThemeContext = createContext<ThemeContextValue>({
  pref: "system",
  resolved: "light",
  setPref: () => undefined,
});

function systemPrefersDark(): boolean {
  return window.matchMedia("(prefers-color-scheme: dark)").matches;
}

function readStoredPreference(): ThemePreference {
  const value = window.localStorage.getItem(STORAGE_KEY);
  // The reference design is dark; dark is the default unless the user
  // explicitly stored a different preference.
  return value === "light" || value === "dark" || value === "system" ? value : "dark";
}

function applyTheme(resolved: "light" | "dark") {
  document.documentElement.dataset.theme = resolved;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", resolved === "dark" ? "#0a0f1e" : "#f4f7fc");
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [pref, setPrefState] = useState<ThemePreference>(readStoredPreference);
  const [systemDark, setSystemDark] = useState(systemPrefersDark);

  const resolved: "light" | "dark" = pref === "system" ? (systemDark ? "dark" : "light") : pref;

  // Follow OS-level changes while in "system" mode.
  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = (event: MediaQueryListEvent) => setSystemDark(event.matches);
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    applyTheme(resolved);
  }, [resolved]);

  const setPref = useCallback((value: ThemePreference) => {
    window.localStorage.setItem(STORAGE_KEY, value);
    setPrefState(value);
  }, []);

  const value = useMemo(() => ({ pref, resolved, setPref }), [pref, resolved, setPref]);

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  return useContext(ThemeContext);
}

export interface ChartPalette {
  series: string[];
  grid: string;
  axisText: string;
  surface: string;
  border: string;
  textMuted: string;
  text: string;
  track: string;
  needle: string;
  success: string;
  warning: string;
  danger: string;
  purple: string;
  cyan: string;
  primary: string;
}

/**
 * Concrete chart colors for the current theme. Recharts passes `stroke` and
 * `fill` down as SVG attributes, which do not resolve CSS variables in every
 * browser — so we resolve tokens to real color strings here and recompute
 * whenever the theme changes.
 */
export function useChartTheme(): ChartPalette {
  const { resolved } = useTheme();
  return useMemo(() => {
    const styles = getComputedStyle(document.documentElement);
    const token = (name: string, fallback: string) => styles.getPropertyValue(name).trim() || fallback;
    return {
      series: [
        token("--chart-1", "#2563eb"),
        token("--chart-2", "#0d9488"),
        token("--chart-3", "#7c3aed"),
        token("--chart-4", "#d97706"),
        token("--chart-5", "#64748b"),
        token("--chart-6", "#0891b2"),
      ],
      grid: token("--chart-grid", "#e6edf6"),
      axisText: token("--text-muted", "#64748b"),
      surface: token("--chart-surface", "#ffffff"),
      border: token("--border", "#dfe7f1"),
      textMuted: token("--text-muted", "#64748b"),
      text: token("--text", "#14233b"),
      track: token("--surface-3", "#e4edf7"),
      needle: token("--text", "#14233b"),
      success: token("--success", "#059669"),
      warning: token("--warning", "#d97706"),
      danger: token("--danger", "#dc2626"),
      purple: token("--purple", "#7c3aed"),
      cyan: token("--cyan", "#0891b2"),
      primary: token("--primary", "#2563eb"),
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resolved]);
}
