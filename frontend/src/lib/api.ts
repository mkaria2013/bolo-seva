import type {
  ApiErrorBody, CreateSessionRequest, FormDetail, FormSummary, LanguageCode, SessionCreated, SessionView, StatusResponse, TurnRequest, TurnResponse,
} from "@/lib/contracts";
import { recordCall } from "@/lib/callLog";

/** An error from the API, carrying the backend's {"error": {code, message}} body. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/**
 * Demo copy: when no backend answers (for example on a static host such as
 * Vercel), the form endpoints fall back to a copy of Person A's demo form pack
 * in public/demo/. It was saved from the real API responses
 * (GET /api/forms, /api/forms/mock_demo_form and its /pdf), so the shapes match.
 * With a backend running (docker compose up), the real API is always used.
 * If the mock pack changes, refresh these files from the running backend.
 */
const DEMO_BASE = `${import.meta.env.BASE_URL}demo/`;
let demoCopy = false;

/** True once the app has fallen back to the bundled demo copy. */
export const usingDemoCopy = () => demoCopy;

/** No backend behind /api: the request failed, or a static host answered with HTML instead of JSON. */
class BackendMissing extends Error {}

async function fetchJson<T>(path: string, signal?: AbortSignal, body?: unknown): Promise<T> {
  const method = body === undefined ? "GET" : "POST";
  const by = path.startsWith(DEMO_BASE) ? "demo copy" : "backend";
  const t0 = performance.now();
  const note = (status: number | "network", answered: boolean) =>
    recordCall({ method, path, status, ms: Math.round(performance.now() - t0), by: answered ? by : "none" });
  let res: Response;
  try {
    res = await fetch(
      path,
      body === undefined
        ? { headers: { Accept: "application/json" }, signal }
        : { method: "POST", headers: { Accept: "application/json", "Content-Type": "application/json" }, body: JSON.stringify(body), signal },
    );
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    note("network", false);
    throw new BackendMissing();
  }
  // The backend always answers in JSON, errors included. Anything else is not our backend.
  const json = (res.headers.get("content-type") ?? "").includes("application/json");
  note(res.status, json);
  if (!json) throw new BackendMissing();
  if (!res.ok) {
    let body: { error?: ApiErrorBody } = {};
    try {
      body = await res.json();
    } catch {
      /* keep the status text */
    }
    throw new ApiError(res.status, body.error?.code ?? "http_error", body.error?.message ?? res.statusText);
  }
  return (await res.json()) as T;
}

/** Ask the backend; without one, read the demo copy (when there is one for this path). */
async function getJson<T>(path: string, signal?: AbortSignal, demoFile?: string): Promise<T> {
  try {
    return await fetchJson<T>(path, signal);
  } catch (err) {
    if (!(err instanceof BackendMissing)) throw err;
    if (demoFile) {
      try {
        const data = await fetchJson<T>(DEMO_BASE + demoFile, signal);
        demoCopy = true;
        return data;
      } catch (inner) {
        if (!(inner instanceof BackendMissing)) throw inner;
      }
    }
    throw new ApiError(0, "network_error", "The server cannot be reached.");
  }
}

/** POST to the backend. Sessions have no demo copy: without a backend this throws network_error. */
async function postJson<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  try {
    return await fetchJson<T>(path, signal, body);
  } catch (err) {
    if (err instanceof BackendMissing) throw new ApiError(0, "network_error", "The server cannot be reached.");
    throw err;
  }
}

/**
 * The filled PDF for a session: Person A's POST /api/sessions/{id}/render.
 *
 * The answer is a PDF, not JSON, so this does not go through fetchJson. A
 * refusal still arrives as the project error body, so a blocked render tells
 * the user why: no confirmation yet, a missing value, or a value too long for
 * its box.
 */
async function renderPdf(id: string, signal?: AbortSignal): Promise<{ blob: Blob; filename: string }> {
  const path = `/api/sessions/${encodeURIComponent(id)}/render`;
  const t0 = performance.now();
  const note = (status: number | "network", answered: boolean) =>
    recordCall({ method: "POST", path, status, ms: Math.round(performance.now() - t0), by: answered ? "backend" : "none" });
  let res: Response;
  try {
    res = await fetch(path, { method: "POST", headers: { Accept: "application/pdf" }, signal });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    note("network", false);
    throw new ApiError(0, "network_error", "The server cannot be reached.");
  }
  note(res.status, true);
  if (!res.ok) {
    let body: { error?: ApiErrorBody } = {};
    try {
      body = await res.json();
    } catch {
      /* not JSON: fall through to the status text */
    }
    throw new ApiError(res.status, body.error?.code ?? "http_error", body.error?.message ?? res.statusText);
  }
  // The server names the file in Content-Disposition. Fall back to a sane name.
  const disposition = res.headers.get("content-disposition") ?? "";
  const match = /filename="?([^";]+)"?/i.exec(disposition);
  return { blob: await res.blob(), filename: match?.[1] ?? "bolo-seva-form.pdf" };
}

export const api = {
  status: (signal?: AbortSignal) => getJson<StatusResponse>("/api/status", signal),
  forms: (signal?: AbortSignal) => getJson<FormSummary[]>("/api/forms", signal, "forms/index.json"),
  form: (id: string, signal?: AbortSignal) => getJson<FormDetail>(`/api/forms/${encodeURIComponent(id)}`, signal, `forms/${encodeURIComponent(id)}.json`),
  /** Person B's conversation engine (contract sections 5.3 and 5.4). */
  createSession: (body: CreateSessionRequest = {}, signal?: AbortSignal) => postJson<SessionCreated>("/api/sessions", body, signal),
  turn: (id: string, body: TurnRequest, signal?: AbortSignal) => postJson<TurnResponse>(`/api/sessions/${encodeURIComponent(id)}/turn`, body, signal),
  setLanguage: (id: string, language: LanguageCode, signal?: AbortSignal) => postJson<unknown>(`/api/sessions/${encodeURIComponent(id)}/language`, { language }, signal),
  /** A session as the engine sees it. Aadhaar and PAN come back masked. */
  session: (id: string, signal?: AbortSignal) => getJson<SessionView>(`/api/sessions/${encodeURIComponent(id)}`, signal),
  /** The filled PDF. It needs a backend, and a session the user has confirmed. */
  renderPdf,
  /** The blank official PDF. The form viewer renders it with pdf.js. */
  formPdfUrl: (id: string) => (demoCopy ? `${DEMO_BASE}forms/${encodeURIComponent(id)}.pdf` : `/api/forms/${encodeURIComponent(id)}/pdf`),
};
