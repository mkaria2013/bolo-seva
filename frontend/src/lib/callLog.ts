import { useSyncExternalStore } from "react";

/**
 * Every API call this browser makes, with its result and time (work order C5.5).
 * Kept in memory for this tab only: it holds paths and timings, never request
 * bodies, so no customer value is stored here.
 */
export interface CallEntry {
  id: number;
  at: number;
  method: "GET" | "POST" | "PATCH" | "DELETE";
  /** The path only; session ids are shortened. */
  path: string;
  status: number | "network";
  ms: number;
  /** Which side answered: the backend, or the bundled demo copy. */
  by: "backend" | "demo copy" | "none";
}

const MAX = 200;
let entries: CallEntry[] = [];
let nextId = 1;
const listeners = new Set<() => void>();

/** Shorten session ids in paths so the log stays readable. */
const tidy = (path: string) => path.replace(/\/sessions\/([0-9a-f]{6})[0-9a-f]+/i, "/sessions/$1…");

export function recordCall(e: Omit<CallEntry, "id" | "at" | "path"> & { path: string }) {
  entries = [{ ...e, path: tidy(e.path), id: nextId++, at: Date.now() }, ...entries].slice(0, MAX);
  listeners.forEach((l) => l());
}

export function clearCalls() {
  entries = [];
  listeners.forEach((l) => l());
}

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => listeners.delete(l);
};

export function useCallLog(): CallEntry[] {
  return useSyncExternalStore(subscribe, () => entries, () => entries);
}

/* The live desk's current session id, so the Admin page can look it up with one tap. Memory only. */
let session: string | null = null;
export const rememberSession = (id: string | null) => {
  session = id;
};
export const lastSessionId = () => session;
