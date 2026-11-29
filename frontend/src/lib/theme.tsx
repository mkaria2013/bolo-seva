import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

/**
 * Light / dark theme. Light is the default; the choice is remembered on this
 * device. The first paint is set by a tiny script in index.html (same key),
 * so the page never flashes the wrong theme while React loads.
 *
 * Tokens in styles/tokens.css read [data-theme] on <html>.
 */
export type Theme = "light" | "dark";
export const THEME_KEY = "bolo-seva.theme";
const THEME_COLOR: Record<Theme, string> = { light: "#F5F0E6", dark: "#0E132C" };

interface ThemeCtx { theme: Theme; setTheme: (t: Theme) => void; toggle: () => void }
const ThemeContext = createContext<ThemeCtx | null>(null);

function readTheme(): Theme {
  const attr = document.documentElement.dataset.theme;
  return attr === "dark" ? "dark" : "light";
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<Theme>(readTheme);

  useEffect(() => {
    const root = document.documentElement;
    root.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", THEME_COLOR[theme]);
    try {
      localStorage.setItem(THEME_KEY, theme);
    } catch {
      /* storage blocked: the choice lasts for this visit */
    }
  }, [theme]);

  const setTheme = useCallback((t: Theme) => setThemeState(t), []);
  const toggle = useCallback(() => setThemeState((t) => (t === "dark" ? "light" : "dark")), []);
  return <ThemeContext.Provider value={{ theme, setTheme, toggle }}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeCtx {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used inside <ThemeProvider>");
  return ctx;
}
