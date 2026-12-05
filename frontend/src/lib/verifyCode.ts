/**
 * Check a Branch Verify QR in the browser.
 *
 * The cover sheet carries `BS1:<payload>.<signature>` (see backend
 * app/forms/verify_qr.py). The payload is canonical JSON, zlib-compressed, in
 * base64url; the signature is Ed25519 over `BS1:<payload>` as printed.
 *
 * Everything happens on this device with the public key alone. The code is
 * never sent to a server: it holds a person's form values.
 */

export const CODE_PREFIX = "BS1:";
/** The decompressed payload may not be larger than this (a crafted QR must not expand without limit). */
const MAX_PAYLOAD_BYTES = 64 * 1024;
/** A value that did not fit the QR is carried as this mark and a hash. */
export const HASH_MARK = "#";

export type VerifyFailure = "bad_format" | "bad_signature" | "bad_payload" | "unsupported";

export type CodeValue = string | number | boolean;

export interface VerifiedPayload {
  v: 1;
  /** Form id. */
  f: string;
  /** First 12 hex characters of the SHA-256 of the PDF the values were printed on. */
  fv: string;
  /** Service id, or "". */
  s: string;
  /** When the form was generated, ISO 8601. */
  t: string;
  /** Language of the conversation. */
  l: string;
  /** Short id of the signing key. */
  k: string;
  /** Field id -> the printed value. Aadhaar and PAN are masked. */
  d: Record<string, CodeValue>;
  /** True when a throw-away demo key signed the code. */
  demo?: boolean;
  /** True when nobody reviewed the form's field map (an uploaded form). */
  auto?: boolean;
}

export type VerifyResult =
  | { ok: true; payload: VerifiedPayload; humanCode: string }
  | { ok: false; reason: VerifyFailure };

/**
 * Find the code in what a scanner or a person gives us: the bare code, or a
 * link that carries it after "#" (the QR holds a link, so any phone camera
 * opens the verify page; a fragment is never sent to the server).
 */
export function extractCode(input: string): string | null {
  let text = input.trim();
  try {
    // A link may carry the code percent-encoded ("BS1%3A...").
    text = decodeURIComponent(text);
  } catch {
    // Not percent-encoded; use it as it is.
  }
  const at = text.indexOf(CODE_PREFIX);
  if (at < 0) return null;
  let code = text.slice(at);
  const end = code.search(/[\s&?#]/);
  if (end >= 0) code = code.slice(0, end);
  return /^BS1:[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(code) ? code : null;
}

function fromBase64Url(text: string): Uint8Array | null {
  if (!/^[A-Za-z0-9_-]*$/.test(text)) return null;
  const padded = text.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (text.length % 4)) % 4);
  try {
    const binary = atob(padded);
    const out = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) out[i] = binary.charCodeAt(i);
    return out;
  } catch {
    return null;
  }
}

/** Inflate zlib data, refusing anything larger than the limit. */
async function inflate(data: Uint8Array, limit: number): Promise<Uint8Array | null> {
  if (typeof DecompressionStream === "undefined") return null;
  try {
    const stream = new Blob([data as BlobPart]).stream().pipeThrough(new DecompressionStream("deflate"));
    const reader = stream.getReader();
    const chunks: Uint8Array[] = [];
    let total = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > limit) {
        await reader.cancel();
        return null;
      }
      chunks.push(value);
    }
    const out = new Uint8Array(total);
    let offset = 0;
    for (const chunk of chunks) {
      out.set(chunk, offset);
      offset += chunk.byteLength;
    }
    return out;
  } catch {
    return null;
  }
}

function isPayload(value: unknown): value is VerifiedPayload {
  if (typeof value !== "object" || value === null) return false;
  const p = value as Record<string, unknown>;
  return p.v === 1 && typeof p.f === "string" && typeof p.t === "string" && typeof p.d === "object" && p.d !== null;
}

/**
 * Verify a code against the public key (32 raw bytes, base64url).
 * The signature is checked before the payload is read.
 */
export async function verifyCode(code: string, publicKeyB64: string): Promise<VerifyResult> {
  const text = code.trim();
  if (!text.startsWith(CODE_PREFIX)) return { ok: false, reason: "bad_format" };
  const dot = text.lastIndexOf(".");
  if (dot < 0) return { ok: false, reason: "bad_format" };
  const signed = text.slice(0, dot);
  const encoded = signed.slice(CODE_PREFIX.length);
  const signatureText = text.slice(dot + 1);
  const signature = fromBase64Url(signatureText);
  const body = fromBase64Url(encoded);
  const key = fromBase64Url(publicKeyB64.trim());
  if (!signature || !body || !encoded || signature.length === 0) return { ok: false, reason: "bad_format" };
  if (!key || key.length !== 32) return { ok: false, reason: "bad_signature" };

  const subtle = globalThis.crypto?.subtle;
  if (!subtle) return { ok: false, reason: "unsupported" };
  let valid = false;
  try {
    const publicKey = await subtle.importKey("raw", key as BufferSource, { name: "Ed25519" }, false, ["verify"]);
    valid = await subtle.verify({ name: "Ed25519" }, publicKey, signature as BufferSource, new TextEncoder().encode(signed));
  } catch (error) {
    // An older browser has no Ed25519. Say so; never report "valid" or "forged" on a guess.
    const name = error instanceof Error ? error.name : "";
    return { ok: false, reason: name === "NotSupportedError" ? "unsupported" : "bad_signature" };
  }
  if (!valid) return { ok: false, reason: "bad_signature" };

  if (typeof DecompressionStream === "undefined") return { ok: false, reason: "unsupported" };
  const raw = await inflate(body, MAX_PAYLOAD_BYTES);
  if (!raw) return { ok: false, reason: "bad_payload" };
  let payload: unknown;
  try {
    payload = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(raw));
  } catch {
    return { ok: false, reason: "bad_payload" };
  }
  if (!isPayload(payload)) return { ok: false, reason: "bad_payload" };
  return { ok: true, payload, humanCode: signatureText.slice(0, 8).toUpperCase() };
}

/** True when a value read from the paper equals a hashed entry of the code. */
export async function matchesHash(value: string, hashed: string): Promise<boolean> {
  const subtle = globalThis.crypto?.subtle;
  if (!subtle || !hashed.startsWith(HASH_MARK)) return false;
  const digest = new Uint8Array(await subtle.digest("SHA-256", new TextEncoder().encode(value)));
  const hex = Array.from(digest, (b) => b.toString(16).padStart(2, "0")).join("");
  return hashed === HASH_MARK + hex.slice(0, 16);
}

/** "full_name" -> "Full name": a readable name when the form's own labels are not at hand. */
export function humanizeFieldId(id: string): string {
  const words = id.replace(/_+/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : id;
}
