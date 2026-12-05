import { useCallback, useEffect, useRef, useState } from "react";

import { uploadCall } from "@/lib/api";

/**
 * The Secure QR code on an Aadhaar card (plan item F-6). The browser reads the
 * code with its own BarcodeDetector, the server decodes it
 * (backend/app/ocr/aadhaar_qr.py), and each value is then offered to the engine
 * as a typed answer when its box comes up, so the customer hears it and says
 * yes like any other answer. The rules are here, free of the screen, so they
 * can be tested.
 */

/** POST /api/sessions/{id}/documents/aadhaar-qr. */
export interface AadhaarQrResult {
  doc_type: string;
  readable: boolean;
  /** full_name, dob, gender, address: for showing on the screen. */
  fields: Record<string, { value: string; confidence: number }>;
  issues: string[];
  /** true: signed by UIDAI's certificate. false: the signature is wrong. null: not checked. */
  verified: boolean | null;
  /** Field id of the form -> the answer to offer for it. */
  prefill: Record<string, string>;
}

export function readAadhaarQr(sessionId: string, qrText: string, signal?: AbortSignal): Promise<AadhaarQrResult> {
  return uploadCall<AadhaarQrResult>(
    "POST",
    `/api/sessions/${encodeURIComponent(sessionId)}/documents/aadhaar-qr`,
    { headers: { "Content-Type": "application/json" }, body: JSON.stringify({ qr_text: qrText }) },
    signal,
  );
}

/* ---------- reading the code in the browser ---------- */

interface DetectedCode { rawValue: string }
interface Detector { detect(source: CanvasImageSource | Blob | ImageData): Promise<DetectedCode[]> }
type DetectorClass = new (options?: { formats?: string[] }) => Detector;

/** The browser's QR reader, or null where there is none (Firefox, Safari, older phones). */
export function qrDetector(): Detector | null {
  const Cls = (globalThis as { BarcodeDetector?: DetectorClass }).BarcodeDetector;
  if (!Cls) return null;
  try {
    return new Cls({ formats: ["qr_code"] });
  } catch {
    return null;
  }
}

/**
 * An Aadhaar Secure QR is one long number. Anything else (a payment code, a
 * web link, the old Aadhaar QR, which is XML and holds the full number) is
 * not sent anywhere.
 */
export const looksLikeSecureQr = (text: string): boolean => /^\d{100,8000}$/.test(text.trim());

export type QrProblem = "notAadhaar" | "damaged" | "rateLimited" | "network" | "expired" | "generic";

/** Which message to show when the server refuses a code. A raw code is never shown. */
export function qrProblem(err: unknown): QrProblem {
  const { code, status } = (typeof err === "object" && err !== null ? err : {}) as { code?: unknown; status?: unknown };
  if (code === "not_aadhaar_qr") return "notAadhaar";
  if (code === "damaged" || code === "too_large" || code === "validation_error") return "damaged";
  if (status === 429) return "rateLimited";
  if (status === 404) return "expired";
  if (status === 0 || code === "network_error") return "network";
  return "generic";
}

export type QrVerdict = "verified" | "unverified" | "forged";
export const qrVerdict = (r: Pick<AadhaarQrResult, "verified">): QrVerdict =>
  r.verified === true ? "verified" : r.verified === false ? "forged" : "unverified";

/* ---------- offering the values to the conversation ---------- */

export interface PrefillMoment {
  mode: "demo" | "live";
  state: string;
  /** The box the engine is asking now. */
  current: string | null;
  /** A value waiting for its "yes". */
  heard: string | null;
  /** A name being spelled letter by letter. */
  spelling: string | null;
}

/**
 * The box to answer from the card now, or null. Only when the engine is asking
 * exactly that box, nothing waits for a yes, and it was not offered before:
 * after a "no" the customer says the answer themselves.
 */
export function nextPrefill(values: Record<string, string>, used: ReadonlySet<string>, s: PrefillMoment, busy: boolean): string | null {
  if (busy || s.mode !== "live" || s.state !== "FILLING") return null;
  if (!s.current || s.heard || s.spelling) return null;
  if (used.has(s.current) || !values[s.current]) return null;
  return s.current;
}

/**
 * Keeps the card's values for one session and sends each one when its box is
 * asked. They live in this page's memory only and go when the session changes.
 */
export function useDocPrefill(
  conv: PrefillMoment,
  busy: boolean,
  sessionId: () => string | null,
  send: (text: string, source: "typed") => void,
): (values: Record<string, string>, forSession: string) => void {
  const [held, setHeld] = useState<{ session: string; values: Record<string, string> } | null>(null);
  const used = useRef(new Set<string>());

  useEffect(() => {
    if (!held) return;
    if (sessionId() !== held.session) {
      setHeld(null); // another customer: these are not theirs
      return;
    }
    const field = nextPrefill(held.values, used.current, conv, busy);
    if (!field) return;
    used.current.add(field);
    send(held.values[field]!, "typed");
    // `send` and `sessionId` are rebuilt on every render; the moment is what matters.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [held, busy, conv.mode, conv.state, conv.current, conv.heard, conv.spelling]);

  return useCallback((values, forSession) => {
    used.current = new Set();
    setHeld({ session: forSession, values });
  }, []);
}
