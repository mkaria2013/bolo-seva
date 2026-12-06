import type { UploadField, UploadFieldPatch, UploadResult } from "@/lib/contracts";

/**
 * "Fill any form" (plan item N12.6): the rules behind the upload and review
 * screens, kept free of React so they can be tested on their own.
 */

/* ---------- before the upload: checks in the browser ---------- */

export const MAX_UPLOAD_BYTES = 15 * 1024 * 1024;

export type FileProblem = "photo" | "not_pdf" | "too_large" | "empty";

const IMAGE_NAME = /\.(jpe?g|png|heic|heif|webp|gif|bmp|tiff?)$/i;

/** The pictures the server can read as a form. A phone camera gives one of these. */
const PHOTO_TYPES = ["image/jpeg", "image/jpg", "image/png"];
const PHOTO_NAME = /\.(jpe?g|png)$/i;

/**
 * Why this file cannot be sent, or null when it can. The upload screen takes a
 * photo of a paper form too (`photos: true`): a JPG or PNG goes to the server,
 * any other picture is stopped here. Elsewhere every picture is stopped.
 * Some phone file pickers give no type; the name decides then.
 */
export function checkFile(file: { name: string; type: string; size: number }, opts: { photos?: boolean } = {}): FileProblem | null {
  const type = file.type.toLowerCase();
  if (type.startsWith("image/") || (!type && IMAGE_NAME.test(file.name))) {
    const readable = opts.photos === true && (PHOTO_TYPES.includes(type) || (!type && PHOTO_NAME.test(file.name)));
    if (!readable) return "photo";
  } else if (type !== "application/pdf" && !/\.pdf$/i.test(file.name)) return "not_pdf";
  if (file.size > MAX_UPLOAD_BYTES) return "too_large";
  if (file.size === 0) return "empty";
  return null;
}

/* ---------- errors: a friendly message for every refusal ---------- */

export type UploadErrorKey =
  | "too_large" | "too_many_pages" | "not_a_pdf" | "photo" | "photo_unreadable" | "encrypted" | "unreadable" | "no_fields"
  | "scan" | "too_complex" | "rate_limited" | "needs_full_app" | "network" | "expired" | "generic";

/** The server's error codes, with the spellings it may also use. */
const BY_CODE: Record<string, UploadErrorKey> = {
  too_large: "too_large", file_too_large: "too_large", payload_too_large: "too_large",
  too_many_pages: "too_many_pages",
  not_a_pdf: "not_a_pdf", not_pdf: "not_a_pdf", unsupported_media_type: "not_a_pdf",
  photo_needs_vision: "photo",
  photo_unreadable: "photo_unreadable",
  encrypted: "encrypted", password_protected: "encrypted",
  unreadable: "unreadable", corrupt: "unreadable",
  no_fields: "no_fields",
  scan_needs_vision: "scan",
  too_complex: "too_complex",
  rate_limited: "rate_limited", rate_limit: "rate_limited", too_many_requests: "rate_limited",
  upload_needs_full_app: "needs_full_app",
  network_error: "network",
};

/** When the code is new to us, the HTTP status still says roughly what happened. */
const BY_STATUS: Record<number, UploadErrorKey> = { 0: "network", 404: "expired", 410: "expired", 413: "too_large", 415: "not_a_pdf", 429: "rate_limited", 503: "needs_full_app" };

/** Which localized message to show for a failed upload call. A raw code is never shown. */
export function uploadErrorKey(err: unknown): UploadErrorKey {
  if (typeof err !== "object" || err === null) return "generic";
  const { code, status } = err as { code?: unknown; status?: unknown };
  const byCode = typeof code === "string" ? BY_CODE[code.toLowerCase()] : undefined;
  if (byCode) return byCode;
  return (typeof status === "number" ? BY_STATUS[status] : undefined) ?? "generic";
}

/** The same for a save on the review screen, where two codes mean something of their own. */
export function reviewErrorKey(err: unknown): UploadErrorKey | "none_on" | "locked" {
  const code = typeof err === "object" && err !== null ? (err as { code?: unknown }).code : undefined;
  if (code === "no_fields") return "none_on";
  if (code === "locked_field") return "locked";
  return uploadErrorKey(err);
}

/* ---------- after the upload: the result card ---------- */

/** Reasons a box stays blank, in the order they are shown. Unknown reasons fall under "other". */
export const REASON_ORDER = ["signature", "office_use", "secret", "heading", "option", "checkbox", "read_only", "other"] as const;
export type ReasonKey = (typeof REASON_ORDER)[number];

export const reasonKey = (reason: string | null | undefined): ReasonKey =>
  (REASON_ORDER as readonly string[]).includes(reason ?? "") ? (reason as ReasonKey) : "other";

/** The skipped boxes, grouped by why they stay blank. Empty groups are left out. */
export function groupSkipped(skipped: { label: string; reason: string }[]): { reason: ReasonKey; labels: string[] }[] {
  const groups = new Map<ReasonKey, string[]>();
  for (const s of skipped) {
    const key = reasonKey(s.reason);
    groups.set(key, [...(groups.get(key) ?? []), s.label]);
  }
  return REASON_ORDER.filter((r) => groups.has(r)).map((reason) => ({ reason, labels: groups.get(reason)! }));
}

/** "N boxes to ask, M left blank", and how many the mapper was not sure about. */
export function resultCounts(r: Pick<UploadResult, "fields_found" | "fields_to_ask" | "skipped" | "unsure">): { ask: number; blank: number; unsure: number } {
  return { ask: r.fields_to_ask, blank: Math.max(r.fields_found - r.fields_to_ask, r.skipped.length, 0), unsure: r.unsure.length };
}

/** Forms mapped from an upload carry this prefix; nobody has checked their boxes. */
export const UPLOAD_PREFIX = "up_";
export const isUploadedForm = (formId: string | null | undefined): boolean => Boolean(formId?.startsWith(UPLOAD_PREFIX));

/**
 * What to do with the server's answer. A form we already support ("matched")
 * goes straight to the desk on our checked version: there is nothing to review.
 */
export type UploadOutcome = { kind: "matched"; formId: string } | { kind: "mapped"; formId: string; uploadId: string | null };

export function afterUpload(r: Pick<UploadResult, "matched_pack" | "form_id" | "upload_id">): UploadOutcome {
  if (r.matched_pack) return { kind: "matched", formId: r.form_id || r.matched_pack };
  return { kind: "mapped", formId: r.form_id, uploadId: r.upload_id };
}

/** Review is offered only for a freshly mapped upload. */
export const canReview = (o: UploadOutcome): o is { kind: "mapped"; formId: string; uploadId: string } => o.kind === "mapped" && Boolean(o.uploadId);

/** The desk, opened on this form: the same link the form search page uses, without a service. */
export const deskTarget = (formId: string): `/desk?${string}` => `/desk?form=${encodeURIComponent(formId)}`;

/* ---------- the review screen ---------- */

export const UPLOAD_TYPES = ["text", "name", "date", "mobile_in", "aadhaar", "pan", "ifsc", "pincode", "inr_amount"] as const;

/** Boxes with these reasons can never be asked: the customer signs, the bank fills, and we never ask for secrets. */
const LOCKED: readonly string[] = ["signature", "office_use", "secret"];
export const isLocked = (f: Pick<UploadField, "skip_reason">): boolean => f.skip_reason != null && LOCKED.includes(f.skip_reason);

/** Below this the mapper's guess is shown as "not sure". */
export const UNSURE_BELOW = 0.6;
export const isUnsure = (f: Pick<UploadField, "skip_reason" | "confidence">): boolean => !isLocked(f) && f.confidence < UNSURE_BELOW;

/** green = will ask; grey = left blank (locked or not); amber = off, not sure, can be turned on. */
export type BoxTone = "ask" | "locked" | "blank" | "unsure";
export function boxTone(f: Pick<UploadField, "ask" | "skip_reason" | "confidence">): BoxTone {
  if (isLocked(f)) return "locked";
  if (f.ask) return "ask";
  return f.skip_reason == null || isUnsure(f) ? "unsure" : "blank";
}

/** Turn a box on or off. A locked box stays as it is (the same list comes back). */
export function toggleAsk(fields: UploadField[], id: string): UploadField[] {
  const target = fields.find((f) => f.id === id);
  if (!target || isLocked(target)) return fields;
  return fields.map((f) => (f.id === id ? { ...f, ask: !f.ask } : f));
}

/** Change a box's name or kind of answer. */
export function editField(fields: UploadField[], id: string, change: { label?: string; type?: string }): UploadField[] {
  return fields.map((f) => (f.id === id ? { ...f, ...change } : f));
}

/**
 * The PATCH body: only the boxes that changed, and for each only what changed.
 * A locked box is never turned on, and an emptied name is not sent.
 */
export function changedFields(original: UploadField[], current: UploadField[]): UploadFieldPatch[] {
  const before = new Map(original.map((f) => [f.id, f]));
  const out: UploadFieldPatch[] = [];
  for (const f of current) {
    const was = before.get(f.id);
    if (!was) continue;
    const patch: UploadFieldPatch = { id: f.id };
    if (f.ask !== was.ask && !(f.ask && isLocked(was))) patch.ask = f.ask;
    const label = f.label.trim();
    if (label && label !== was.label.trim()) patch.label = label;
    if (f.type != null && f.type !== was.type) patch.type = f.type;
    if (Object.keys(patch).length > 1) out.push(patch);
  }
  return out;
}
