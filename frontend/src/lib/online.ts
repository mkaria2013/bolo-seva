import { useEffect, useState } from "react";

/**
 * What to tell the customer when the internet is gone.
 *
 * Answers go to the Bolo Seva server, so what still works depends on where
 * that server is. At a centre that runs it on its own computer, typing keeps
 * working with no internet and only speech stops (speech needs an online
 * service). When the server is out on the internet too, no answer can be taken.
 */
export type OfflineKind = "online" | "typingWorks" | "nothingWorks";

/** `serverReachable` is null while it is still being checked: promise nothing until we know. */
export function offlineKind(online: boolean, serverReachable: boolean | null): OfflineKind {
  if (online) return "online";
  return serverReachable === true ? "typingWorks" : "nothingWorks";
}

/** One small GET that never comes from a cache (the service worker leaves /api/ alone). */
async function serverAnswers(signal: AbortSignal): Promise<boolean> {
  try {
    const res = await fetch("/api/status", { cache: "no-store", signal });
    return res.ok && (res.headers.get("content-type") ?? "").includes("json");
  } catch {
    return false;
  }
}

const RECHECK_MS = 15_000;

/** Follows navigator.onLine; while offline it checks, now and then, whether the server still answers. */
export function useOfflineKind(): OfflineKind {
  const [online, setOnline] = useState(() => (typeof navigator === "undefined" ? true : navigator.onLine));
  const [reachable, setReachable] = useState<boolean | null>(null);

  useEffect(() => {
    const on = () => setOnline(true);
    const off = () => setOnline(false);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, []);

  useEffect(() => {
    if (online) {
      setReachable(null);
      return;
    }
    const ctrl = new AbortController();
    const check = () => void serverAnswers(ctrl.signal).then((ok) => !ctrl.signal.aborted && setReachable(ok));
    check();
    const timer = window.setInterval(check, RECHECK_MS);
    return () => {
      ctrl.abort();
      window.clearInterval(timer);
    };
  }, [online]);

  return offlineKind(online, reachable);
}
