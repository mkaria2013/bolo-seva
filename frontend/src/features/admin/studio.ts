import { uploadCall } from "@/lib/api";
import type { FormDetail, UploadDetail } from "@/lib/contracts";

/**
 * Form Studio (plan item N5): the curator turns a reviewed upload into a form
 * pack on the server's disk (backend/app/api/form_studio.py). The rules behind
 * the screen are here, free of React, so they can be tested.
 */

export interface Words { en: string; gu: string; hi: string }
export const noWords = (): Words => ({ en: "", gu: "", hi: "" });

/** One box as the curator wants it in the pack. */
export interface FieldDraft {
  /** The box's id in the upload. */
  id: string;
  newId: string;
  label: Words;
  type: string;
  required: boolean;
  section: string;
  confirm: "" | "explicit" | "implicit";
  page: number;
}

export interface PackMeta {
  packId: string;
  title: Words;
  bankCode: string;
  bankName: Words;
  officialPage: string;
  pdfUrl: string;
  serviceLabel: Words;
}

export const emptyMeta = (): PackMeta => ({ packId: "", title: noWords(), bankCode: "", bankName: noWords(), officialPage: "", pdfUrl: "", serviceLabel: noWords() });

export interface StudioUpload { upload_id: string; form_id: string; pages: number; fields_to_ask: number }
export interface StudioUploads { uploads: StudioUpload[]; token_required: boolean }

export interface PromoteSummary {
  form_id: string;
  directory: string;
  pages: number;
  fields: number;
  fields_to_ask: number;
  required: string[];
  optional: string[];
  sha256: string;
  verified: false;
  packs_loaded: number;
}

const tokenHeader = (token: string): Record<string, string> => (token.trim() ? { "X-Studio-Token": token.trim() } : {});

/** GET /api/forms/studio/uploads: the uploads still in the server's memory. */
export function listStudioUploads(token: string, signal?: AbortSignal): Promise<StudioUploads> {
  return uploadCall<StudioUploads>("GET", "/api/forms/studio/uploads", { headers: tokenHeader(token) }, signal);
}

/** POST /api/forms/upload/{id}/promote: write the pack. */
export function promoteUpload(uploadId: string, body: PromoteBody, token: string): Promise<PromoteSummary> {
  return uploadCall<PromoteSummary>("POST", `/api/forms/upload/${encodeURIComponent(uploadId)}/promote`, {
    headers: { "Content-Type": "application/json", ...tokenHeader(token) },
    body: JSON.stringify(body),
  });
}

/* ---------- the drafts ---------- */

const ID = /^[a-z][a-z0-9_]*$/;
export const PACK_ID = /^[a-z][a-z0-9_]{2,40}$/;
export const STUDIO_TYPES = ["text", "name", "date", "mobile_in", "aadhaar", "pan", "ifsc", "pincode", "inr_amount"] as const;

/**
 * The boxes the pack will ask, as drafts. `form` is the upload as a form
 * (GET /api/forms/up_...): it knows the three-language labels and which boxes
 * its one service requires. A box that is off in the review is not in the pack.
 */
export function draftsFrom(detail: UploadDetail, form: FormDetail | null): FieldDraft[] {
  const service = form ? Object.values(form.services)[0] : undefined;
  const required = new Set(service?.require ?? []);
  const byId = new Map((form?.fields ?? []).map((f) => [f.id, f]));
  return detail.fields
    .filter((f) => f.ask)
    .map((f) => {
      const known = byId.get(f.id);
      return {
        id: f.id,
        newId: f.id,
        label: { en: known?.label.en ?? f.label, gu: known?.label.gu ?? "", hi: known?.label.hi ?? "" },
        type: f.type ?? "text",
        required: service ? required.has(f.id) : f.required,
        section: "",
        confirm: "",
        page: f.page,
      };
    });
}

export const editDraft = (drafts: FieldDraft[], id: string, change: Partial<FieldDraft>): FieldDraft[] =>
  drafts.map((d) => (d.id === id ? { ...d, ...change } : d));

/** "Savings Account Form (BoB)" -> "savings_account_form_bob": a start for the pack id. */
export function suggestPackId(title: string): string {
  const id = title.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^[^a-z]+|_+$/g, "").slice(0, 41);
  return id.startsWith("up_") ? `form_${id}`.slice(0, 41) : id;
}

export type StudioProblem =
  | "packId" | "title" | "bankCode" | "bankName" | "serviceLabel" | "url" | "fieldId" | "duplicateId" | "fieldLabel" | "section" | "noRequired";

const isUrl = (text: string): boolean => {
  try {
    const u = new URL(text);
    return u.protocol === "http:" || u.protocol === "https:";
  } catch {
    return false;
  }
};

/** What stops a save, checked in the browser first. The server checks all of it again. */
export function studioProblems(meta: PackMeta, drafts: FieldDraft[]): StudioProblem[] {
  const out = new Set<StudioProblem>();
  if (!PACK_ID.test(meta.packId) || meta.packId.startsWith("up_")) out.add("packId");
  if (!meta.title.en.trim()) out.add("title");
  if (!/^[A-Z]{4}$/.test(meta.bankCode)) out.add("bankCode");
  if (!meta.bankName.en.trim()) out.add("bankName");
  if (!meta.serviceLabel.en.trim()) out.add("serviceLabel");
  for (const url of [meta.officialPage, meta.pdfUrl]) if (url.trim() && !isUrl(url.trim())) out.add("url");
  const ids = drafts.map((d) => d.newId.trim());
  if (ids.some((i) => !ID.test(i) || i.length > 60)) out.add("fieldId");
  if (new Set(ids).size !== ids.length) out.add("duplicateId");
  if (drafts.some((d) => !d.label.en.trim())) out.add("fieldLabel");
  if (drafts.some((d) => d.section.trim() && !ID.test(d.section.trim()))) out.add("section");
  if (drafts.length > 0 && !drafts.some((d) => d.required)) out.add("noRequired");
  return [...out];
}

/* ---------- the request ---------- */

type Localized = { en: string; gu?: string; hi?: string };
export interface PromoteBody {
  pack_id: string;
  title: Localized;
  bank_code: string;
  bank_name: Localized;
  official_page: string | null;
  pdf_url: string | null;
  service_label: Localized;
  fields: { id: string; new_id?: string; label: Localized; type: string; required: boolean; section?: string; confirm?: "explicit" | "implicit" }[];
}

const localized = (w: Words): Localized => ({ en: w.en.trim(), ...(w.gu.trim() ? { gu: w.gu.trim() } : {}), ...(w.hi.trim() ? { hi: w.hi.trim() } : {}) });

export function promoteBody(meta: PackMeta, drafts: FieldDraft[]): PromoteBody {
  return {
    pack_id: meta.packId,
    title: localized(meta.title),
    bank_code: meta.bankCode,
    bank_name: localized(meta.bankName),
    official_page: meta.officialPage.trim() || null,
    pdf_url: meta.pdfUrl.trim() || null,
    service_label: localized(meta.serviceLabel),
    fields: drafts.map((d) => ({
      id: d.id,
      ...(d.newId.trim() !== d.id ? { new_id: d.newId.trim() } : {}),
      label: localized(d.label),
      type: d.type,
      required: d.required,
      ...(d.section.trim() ? { section: d.section.trim() } : {}),
      ...(d.confirm ? { confirm: d.confirm } : {}),
    })),
  };
}

export type StudioErrorKey = "forbidden" | "exists" | "expired" | "network" | "rateLimited" | "server";

/** Which of our own sentences leads the error. The server's English message follows it for the curator. */
export function studioErrorKey(err: unknown): StudioErrorKey {
  const { code, status } = (typeof err === "object" && err !== null ? err : {}) as { code?: unknown; status?: unknown };
  if (status === 403) return "forbidden";
  if (code === "pack_exists") return "exists";
  if (status === 404) return "expired";
  if (status === 429) return "rateLimited";
  if (status === 0 || code === "network_error") return "network";
  return "server";
}
