import type { ApiErrorBody, FormDetail, FormSummary, StatusResponse } from "@/lib/contracts";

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

async function fetchJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, { headers: { Accept: "application/json" }, signal });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new BackendMissing();
  }
  // The backend always answers in JSON, errors included. Anything else is not our backend.
  if (!(res.headers.get("content-type") ?? "").includes("application/json")) throw new BackendMissing();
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

export const api = {
  status: (signal?: AbortSignal) => getJson<StatusResponse>("/api/status", signal),
  forms: (signal?: AbortSignal) => getJson<FormSummary[]>("/api/forms", signal, "forms/index.json"),
  form: (id: string, signal?: AbortSignal) => getJson<FormDetail>(`/api/forms/${encodeURIComponent(id)}`, signal, `forms/${encodeURIComponent(id)}.json`),
  /** The blank official PDF. The form viewer renders it with pdf.js. */
  formPdfUrl: (id: string) => (demoCopy ? `${DEMO_BASE}forms/${encodeURIComponent(id)}.pdf` : `/api/forms/${encodeURIComponent(id)}/pdf`),
};
