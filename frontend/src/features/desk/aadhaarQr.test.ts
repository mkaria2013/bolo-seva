import { describe, expect, it } from "vitest";

import { looksLikeSecureQr, nextPrefill, qrDetector, qrProblem, qrVerdict, type PrefillMoment } from "@/features/desk/aadhaarQr";
import { en } from "@/i18n/en";
import { gu } from "@/i18n/gu";
import { hi } from "@/i18n/hi";

const asking = (current: string | null, over: Partial<PrefillMoment> = {}): PrefillMoment => ({ mode: "live", state: "FILLING", current, heard: null, spelling: null, ...over });
const VALUES = { full_name: "Sample Kumar Nobody", dob: "15-08-1990" };

describe("looksLikeSecureQr", () => {
  it("takes one long number only", () => {
    expect(looksLikeSecureQr("7".repeat(3000))).toBe(true);
    expect(looksLikeSecureQr(` ${"7".repeat(3000)}\n`)).toBe(true);
    expect(looksLikeSecureQr("12345")).toBe(false);
    expect(looksLikeSecureQr("upi://pay?pa=someone@bank")).toBe(false);
    // The old Aadhaar QR is XML with the full number in it: it must never be sent.
    expect(looksLikeSecureQr('<?xml version="1.0"?><PrintLetterBarcodeData uid="000000000000"/>')).toBe(false);
    expect(looksLikeSecureQr("7".repeat(9000))).toBe(false);
  });
});

describe("nextPrefill", () => {
  it("answers the box the engine is asking, once", () => {
    expect(nextPrefill(VALUES, new Set(), asking("full_name"), false)).toBe("full_name");
    expect(nextPrefill(VALUES, new Set(["full_name"]), asking("full_name"), false)).toBeNull();
    expect(nextPrefill(VALUES, new Set(["full_name"]), asking("dob"), false)).toBe("dob");
  });

  it("stays quiet for a box the card does not have", () => {
    expect(nextPrefill(VALUES, new Set(), asking("mobile"), false)).toBeNull();
    expect(nextPrefill(VALUES, new Set(), asking(null), false)).toBeNull();
  });

  it("never speaks over a read-back, a spelling, a busy turn or another state", () => {
    expect(nextPrefill(VALUES, new Set(), asking("full_name", { heard: "full_name" }), false)).toBeNull();
    expect(nextPrefill(VALUES, new Set(), asking("full_name", { spelling: "full_name" }), false)).toBeNull();
    expect(nextPrefill(VALUES, new Set(), asking("full_name"), true)).toBeNull();
    expect(nextPrefill(VALUES, new Set(), asking("full_name", { state: "CONSENT" }), false)).toBeNull();
    expect(nextPrefill(VALUES, new Set(), asking("full_name", { mode: "demo" }), false)).toBeNull();
  });
});

describe("qrVerdict", () => {
  it("never calls an unchecked code verified", () => {
    expect(qrVerdict({ verified: true })).toBe("verified");
    expect(qrVerdict({ verified: null })).toBe("unverified");
    expect(qrVerdict({ verified: false })).toBe("forged");
  });
});

describe("qrProblem", () => {
  it("maps the server's refusals to a message key", () => {
    expect(qrProblem({ status: 422, code: "not_aadhaar_qr" })).toBe("notAadhaar");
    expect(qrProblem({ status: 422, code: "damaged" })).toBe("damaged");
    expect(qrProblem({ status: 413, code: "too_large" })).toBe("damaged");
    expect(qrProblem({ status: 429, code: "rate_limited" })).toBe("rateLimited");
    expect(qrProblem({ status: 404, code: "not_found" })).toBe("expired");
    expect(qrProblem({ status: 0, code: "network_error" })).toBe("network");
    expect(qrProblem(new Error("x"))).toBe("generic");
  });
});

describe("qrDetector", () => {
  it("is null where the browser has no BarcodeDetector", () => {
    expect(qrDetector()).toBeNull();
  });
});

describe("the words", () => {
  it("exist in all three languages, with a message for every problem", () => {
    const problems = ["notFound", "notAadhaar", "damaged", "rateLimited", "network", "expired", "generic"] as const;
    for (const words of [en.aadhaarQr, gu.aadhaarQr, hi.aadhaarQr]) {
      expect(words?.scan).toBeTruthy();
      expect(words?.unsupported).toBeTruthy();
      for (const p of problems) expect(words?.errors?.[p]).toBeTruthy();
      for (const v of ["verified", "unverified", "forged"] as const) expect(words?.verdict?.[v]).toBeTruthy();
    }
  });
});
