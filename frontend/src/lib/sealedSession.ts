/**
 * Sealed sessions (see backend/app/db/seal.py). On serverless hosting each
 * request may reach another copy of the server, so the server returns the
 * conversation sealed (encrypted and signed) in a header, and the browser sends
 * the latest seal back with the next request for that session.
 *
 * Seals live in memory only, never in browser storage, and only the last few
 * sessions are kept. Without the header (Docker) nothing here does anything.
 */
export const SEAL_HEADER = "X-Bolo-Session";

const MAX_KEPT = 4;
const seals = new Map<string, string>();

const sessionOf = (path: string): string | null => {
  const m = /^\/api\/sessions\/([^/?#]+)/.exec(path);
  return m ? decodeURIComponent(m[1]!) : null;
};

/** The request init with this session's seal added, when there is one. */
export function withSeal(path: string, init: RequestInit = {}): RequestInit {
  const sid = sessionOf(path);
  const token = sid ? seals.get(sid) : undefined;
  if (!token) return init;
  const headers = new Headers(init.headers);
  headers.set(SEAL_HEADER, token);
  return { ...init, headers };
}

/** The turn number in a seal ("v2.<sid>.<turn>.<issued>.<data>"), or -1. */
const turnOf = (token: string | undefined): number => {
  const n = Number(token?.split(".")[2]);
  return Number.isFinite(n) ? n : -1;
};

/**
 * Keep the seal a response carries, unless a newer turn's seal is already kept:
 * two replies can arrive out of order, and the older one must not win.
 */
export function keepSeal(res: Response): void {
  const token = res.headers.get(SEAL_HEADER);
  const sid = token?.split(".")[1];
  if (!token || !sid) return;
  if (turnOf(seals.get(sid)) > turnOf(token)) return;
  seals.delete(sid);
  seals.set(sid, token);
  while (seals.size > MAX_KEPT) seals.delete(seals.keys().next().value!);
}

/** fetch with the seal sent and the new one kept. */
export async function sealedFetch(path: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(path, withSeal(path, init));
  keepSeal(res);
  return res;
}

export const _sealsForTest = seals;
