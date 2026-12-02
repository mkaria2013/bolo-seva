import type {
  ApiErrorBody, CreateSessionRequest, FormDetail, FormSummary, LanguageCode, SessionCreated, SessionView, StatusResponse, TurnRequest, TurnResponse,
  UploadDetail, UploadFieldPatch, UploadResult,
} from "@/lib/contracts";
import { recordCall } from "@/lib/callLog";
import { sealedFetch } from "@/lib/sealedSession";

/** An error from the API, carrying the backend's {"error": {code, message}} body. */
export type DeliveryChannel = "whatsapp" | "email";

/** GET /api/sessions/{id}/delivery (backend app/api/delivery.py). */
export interface DeliveryStatus {
  /** channel -> can it send now. False means "not set up here". */
  channels: Record<DeliveryChannel, boolean>;
  deliveries: { channel: string; masked_to: string; ok: boolean; code: string | null; password_rule: string | null }[];
}

/** POST /api/sessions/{id}/send. */
export interface SendOutcome {
  ok: boolean;
  channel: string;
  masked_to: string;
  code: string | null;
  /** "dob" or "mobile6": how the customer opens the file. */
  password_rule: string | null;
  repeated: boolean;
}

/** One line of the bank-ready checklist (backend app/forms/preflight.py, checklist). */
export interface PreflightCheck {
  id: string;
  status: "pass" | "fail" | "warn" | "todo";
  count: number | null;
  /** English text, used when the interface has no words of its own for this id. */
  label: string;
}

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
 * Vercel), the form endpoints fall back to a copy of the forms and PDF side's demo form pack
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
    res = await sealedFetch(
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

export type RenderResult =
  | { ok: true; blob: Blob; filename: string }
  | { ok: false; reason: "not_built" | "no_server" | "refused"; message: string };

/**
 * POST /api/sessions/{id}/render (the forms and PDF side, contract 5.3): the filled PDF.
 * The server renders only after the customer's final "yes" and runs its
 * preflight checks first; a refusal comes back with a reason to show.
 */
async function renderPdf(sessionId: string, signal?: AbortSignal): Promise<RenderResult> {
  const path = `/api/sessions/${encodeURIComponent(sessionId)}/render`;
  const t0 = performance.now();
  let res: Response;
  try {
    res = await sealedFetch(path, { method: "POST", headers: { Accept: "application/pdf, application/json", "Content-Type": "application/json" }, body: "{}", signal });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    recordCall({ method: "POST", path, status: "network", ms: Math.round(performance.now() - t0), by: "none" });
    return { ok: false, reason: "no_server", message: "The server cannot be reached." };
  }
  const type = res.headers.get("content-type") ?? "";
  recordCall({ method: "POST", path, status: res.status, ms: Math.round(performance.now() - t0), by: type.includes("json") || type.includes("pdf") ? "backend" : "none" });
  if (res.ok && type.includes("application/pdf")) {
    const name = /filename="?([^";]+)"?/i.exec(res.headers.get("content-disposition") ?? "")?.[1];
    return { ok: true, blob: await res.blob(), filename: name ?? `bolo-seva-form-${new Date().toISOString().slice(0, 10)}.pdf` };
  }
  if (!type.includes("application/json")) return { ok: false, reason: "no_server", message: "The server cannot be reached." };
  let body: { error?: ApiErrorBody } = {};
  try {
    body = await res.json();
  } catch {
    /* keep the status */
  }
  const message = body.error?.message ?? res.statusText;
  // An unknown route answers exactly "Not Found" / "Method Not Allowed"; an unknown session names the session.
  if ((res.status === 404 && message === "Not Found") || res.status === 405) return { ok: false, reason: "not_built", message };
  return { ok: false, reason: "refused", message };
}

/** POST /api/speech/stt: `useBrowser` means no server provider (no key); use the browser's speech engine. */
export interface SpeechText { useBrowser: boolean; text?: string; provider?: string; latencyMs?: number }

async function speechToText(wav: Blob, language: LanguageCode, signal?: AbortSignal): Promise<SpeechText> {
  const form = new FormData();
  form.append("file", wav, "speech.wav");
  form.append("language", language);
  const path = "/api/speech/stt";
  const t0 = performance.now();
  let res: Response;
  try {
    res = await sealedFetch(path, { method: "POST", body: form, signal });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    recordCall({ method: "POST", path, status: "network", ms: Math.round(performance.now() - t0), by: "none" });
    return { useBrowser: true };
  }
  const json = (res.headers.get("content-type") ?? "").includes("application/json");
  recordCall({ method: "POST", path, status: res.status, ms: Math.round(performance.now() - t0), by: json ? "backend" : "none" });
  if (!res.ok || !json) return { useBrowser: true };
  const body = (await res.json()) as { use_browser: boolean; text: string | null; provider: string | null; latency_ms: number | null };
  return body.use_browser || !body.text
    ? { useBrowser: body.use_browser, text: body.text ?? "" }
    : { useBrowser: false, text: body.text, provider: body.provider ?? undefined, latencyMs: body.latency_ms ?? undefined };
}

/** POST /api/speech/tts: the audio of `text`, or null when the browser should speak it. */
async function textToSpeech(text: string, language: LanguageCode, signal?: AbortSignal): Promise<{ audio: Blob; provider: string } | null> {
  const path = "/api/speech/tts";
  const t0 = performance.now();
  let res: Response;
  try {
    res = await sealedFetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, language }), signal });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    recordCall({ method: "POST", path, status: "network", ms: Math.round(performance.now() - t0), by: "none" });
    return null;
  }
  const type = res.headers.get("content-type") ?? "";
  recordCall({ method: "POST", path, status: res.status, ms: Math.round(performance.now() - t0), by: type.includes("audio") || type.includes("json") ? "backend" : "none" });
  if (!res.ok || !type.startsWith("audio/")) return null;
  return { audio: await res.blob(), provider: res.headers.get("x-provider") ?? "server" };
}

/**
 * One call to the upload endpoints (/api/forms/upload...). There is no demo copy:
 * without a backend this throws network_error. A refusal keeps its HTTP status even
 * when the body is not ours (nginx answers 413 in HTML for a file over its limit).
 */
export async function uploadCall<T>(method: "GET" | "POST" | "PATCH" | "DELETE", path: string, init: { headers?: Record<string, string>; body?: BodyInit } = {}, signal?: AbortSignal): Promise<T> {
  const t0 = performance.now();
  let res: Response;
  try {
    res = await sealedFetch(path, { ...init, method, headers: { Accept: "application/json", ...init.headers }, signal });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    recordCall({ method, path, status: "network", ms: Math.round(performance.now() - t0), by: "none" });
    throw new ApiError(0, "network_error", "The server cannot be reached.");
  }
  const json = (res.headers.get("content-type") ?? "").includes("application/json");
  recordCall({ method, path, status: res.status, ms: Math.round(performance.now() - t0), by: json || res.status === 204 ? "backend" : "none" });
  if (res.ok && res.status === 204) return undefined as T;
  if (!res.ok) {
    let body: { error?: ApiErrorBody } = {};
    if (json) {
      try {
        body = await res.json();
      } catch {
        /* keep the status text */
      }
    }
    throw new ApiError(res.status, body.error?.code ?? "http_error", body.error?.message ?? res.statusText);
  }
  // A static host answers any path with its HTML page: that is not our backend.
  if (!json) throw new ApiError(0, "network_error", "The server cannot be reached.");
  return (await res.json()) as T;
}

const uploadPath = (id: string) => `/api/forms/upload/${encodeURIComponent(id)}`;

/** POST /api/forms/upload: a PDF we have never seen. The server maps it and answers with a temporary form id (up_...). */
function uploadForm(file: Blob, language?: LanguageCode, signal?: AbortSignal): Promise<UploadResult> {
  const form = new FormData();
  // A fixed name: the customer's own file name may say who they are, and the server does not need it.
  form.append("file", file, "form.pdf");
  if (language) form.append("language", language);
  return uploadCall<UploadResult>("POST", "/api/forms/upload", { body: form }, signal);
}

/** PATCH /api/forms/upload/{id}/fields: the helper's changes from the review screen. */
function patchUploadFields(id: string, fields: UploadFieldPatch[], signal?: AbortSignal): Promise<UploadResult> {
  return uploadCall<UploadResult>("PATCH", `${uploadPath(id)}/fields`, { headers: { "Content-Type": "application/json" }, body: JSON.stringify({ fields }) }, signal);
}

export const api = {
  status: (signal?: AbortSignal) => getJson<StatusResponse>("/api/status", signal),
  forms: (signal?: AbortSignal) => getJson<FormSummary[]>("/api/forms", signal, "forms/index.json"),
  form: (id: string, signal?: AbortSignal) => getJson<FormDetail>(`/api/forms/${encodeURIComponent(id)}`, signal, `forms/${encodeURIComponent(id)}.json`),
  /** the conversation engine's conversation engine (contract sections 5.3 and 5.4). */
  createSession: (body: CreateSessionRequest = {}, signal?: AbortSignal) => postJson<SessionCreated>("/api/sessions", body, signal),
  turn: (id: string, body: TurnRequest, signal?: AbortSignal) => postJson<TurnResponse>(`/api/sessions/${encodeURIComponent(id)}/turn`, body, signal),
  setLanguage: (id: string, language: LanguageCode, signal?: AbortSignal) => postJson<unknown>(`/api/sessions/${encodeURIComponent(id)}/language`, { language }, signal),
  /** Speech through the server's provider (Sarvam when its key is set). */
  speechToText,
  textToSpeech,
  /** Is the form ready to print? The same checks as the render, without rendering. */
  preflight: (id: string, signal?: AbortSignal) =>
    getJson<{
      ok: boolean;
      findings: { code: string; severity: "blocker" | "warning"; field_id: string | null; message: string }[];
      /** The bank-ready checklist: what the server checked, line by line. */
      checks?: PreflightCheck[];
      passed?: number;
    }>(
      `/api/sessions/${encodeURIComponent(id)}/render/preflight`,
      signal,
    ),
  /** The filled PDF for a confirmed session (the forms and PDF side's render path). */
  renderPdf,
  /** Which ways of sending the form work here, and what was already sent (addresses masked). */
  delivery: (id: string, signal?: AbortSignal) =>
    uploadCall<DeliveryStatus>("GET", `/api/sessions/${encodeURIComponent(id)}/delivery`, {}, signal),
  /**
   * Send the finished form by WhatsApp or email. `to` null: the customer's own
   * number from the form. The same `key` twice is one send (a double tap).
   */
  sendForm: (id: string, channel: DeliveryChannel, to: string | null, key: string) =>
    uploadCall<SendOutcome>("POST", `/api/sessions/${encodeURIComponent(id)}/send`, {
      headers: { "Content-Type": "application/json", "Idempotency-Key": key },
      body: JSON.stringify({ channel, to }),
    }),
  /**
   * Delete a finished customer's session and answers on the server, now. The
   * summary sheet promises this when the next customer starts. Best effort:
   * the server deletes it by itself after 12 hours in any case.
   */
  deleteSession: (id: string): Promise<void> =>
    fetch(`/api/sessions/${encodeURIComponent(id)}`, { method: "DELETE" }).then(
      () => undefined,
      () => undefined,
    ),
  /** A session as the engine sees it. Aadhaar and PAN come back masked. */
  session: (id: string, signal?: AbortSignal) => getJson<SessionView>(`/api/sessions/${encodeURIComponent(id)}`, signal),
  /** "Fill any form": upload a PDF, read its boxes, change them, throw it away. */
  uploadForm,
  getUpload: (id: string, signal?: AbortSignal) => uploadCall<UploadDetail>("GET", uploadPath(id), {}, signal),
  patchUploadFields,
  deleteUpload: (id: string, signal?: AbortSignal) => uploadCall<void>("DELETE", uploadPath(id), {}, signal),
  /** The blank official PDF. The form viewer renders it with pdf.js. */
  formPdfUrl: (id: string) => (demoCopy ? `${DEMO_BASE}forms/${encodeURIComponent(id)}.pdf` : `/api/forms/${encodeURIComponent(id)}/pdf`),
};
