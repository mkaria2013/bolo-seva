import { createContext, useCallback, useContext, useEffect, useRef, useState, type AnchorHTMLAttributes, type MouseEvent, type ReactNode } from "react";

/**
 * A minimal router for the app's few pages. nginx serves index.html for any
 * unknown path (try_files), so deep links like /desk work on reload.
 */

export type Route = "/" | "/desk" | "/admin" | "/forms" | "/upload" | "/verify";
/** A route, optionally with a query: "/desk?form=bob_aof_individual&service=savings_regular". */
export type Target = Route | `${Route}?${string}`;
const ROUTES: readonly string[] = ["/", "/desk", "/admin", "/forms", "/upload", "/verify"];
const pathOf = (to: string): string => to.split("?")[0]!;

/** Asked before leaving a page. Return true to hold the navigation; call `go` to leave after all. */
export type LeaveGuard = (go: () => void) => boolean;

interface Router {
  path: string;
  navigate: (to: Target) => void;
  setGuard: (guard: LeaveGuard | null) => void;
}

const RouterContext = createContext<Router | null>(null);

export function RouterProvider({ children }: { children: ReactNode }) {
  const [path, setPath] = useState(() => window.location.pathname);
  const here = useRef(path);
  here.current = path;
  const guard = useRef<LeaveGuard | null>(null);
  const setGuard = useCallback((g: LeaveGuard | null) => {
    guard.current = g;
  }, []);

  useEffect(() => {
    const onPop = () => {
      const target = window.location.pathname;
      const g = guard.current;
      if (g && target !== here.current) {
        // The browser's Back button: put the page back, then ask.
        window.history.pushState(null, "", here.current);
        const go = () => {
          guard.current = null;
          window.history.pushState(null, "", target);
          setPath(target);
        };
        if (g(go)) return;
        go();
        return;
      }
      setPath(target);
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const navigate = useCallback((to: Target) => {
    if (to === window.location.pathname + window.location.search) return;
    const go = () => {
      guard.current = null;
      window.history.pushState(null, "", to);
      setPath(pathOf(to));
      window.scrollTo({ top: 0 });
    };
    if (guard.current?.(go)) return;
    go();
  }, []);

  return <RouterContext.Provider value={{ path, navigate, setGuard }}>{children}</RouterContext.Provider>;
}

export function useRouter(): Router {
  const ctx = useContext(RouterContext);
  if (!ctx) throw new Error("useRouter must be used inside <RouterProvider>");
  return ctx;
}

export const isKnownRoute = (path: string): path is Route => ROUTES.includes(path);

/** An <a> that navigates inside the app and still works with ctrl-click and middle-click. */
export function Link({ to, onClick, ...rest }: AnchorHTMLAttributes<HTMLAnchorElement> & { to: Target }) {
  const { navigate } = useRouter();
  const handle = (e: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(e);
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    navigate(to);
  };
  return <a href={to} onClick={handle} {...rest} />;
}
