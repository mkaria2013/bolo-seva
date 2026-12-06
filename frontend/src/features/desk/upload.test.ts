import { describe, expect, it } from "vitest";

import {
  afterUpload, boxTone, canReview, changedFields, checkFile, deskTarget, editField, groupSkipped, isLocked, isUploadedForm,
  MAX_UPLOAD_BYTES, resultCounts, reviewErrorKey, toggleAsk, uploadErrorKey,
} from "@/features/desk/upload";
import { en } from "@/i18n/en";
import { gu } from "@/i18n/gu";
import { hi } from "@/i18n/hi";
import type { UploadField } from "@/lib/contracts";

const field = (over: Partial<UploadField> & { id: string }): UploadField => ({
  label: over.id, page: 1, type: "text", ask: true, required: false, confidence: 0.9, skip_reason: null, box: { x: 10, y: 10, w: 100, h: 20 }, ...over,
});

describe("checkFile (before anything is sent)", () => {
  it("accepts a PDF up to 15 MB, also when the phone gives no type", () => {
    expect(checkFile({ name: "form.pdf", type: "application/pdf", size: 1000 })).toBeNull();
    expect(checkFile({ name: "FORM.PDF", type: "", size: MAX_UPLOAD_BYTES })).toBeNull();
  });
  it("stops a photo: photo forms are not supported yet", () => {
    expect(checkFile({ name: "form.jpg", type: "image/jpeg", size: 1000 })).toBe("photo");
    expect(checkFile({ name: "IMG_0012.HEIC", type: "", size: 1000 })).toBe("photo");
    // A picture named .pdf is still a picture.
    expect(checkFile({ name: "form.pdf", type: "image/png", size: 1000 })).toBe("photo");
  });
  it("lets a JPG or PNG photo through on the upload screen, and no other picture", () => {
    const photos = { photos: true };
    expect(checkFile({ name: "form.jpg", type: "image/jpeg", size: 1000 }, photos)).toBeNull();
    expect(checkFile({ name: "form.png", type: "image/png", size: 1000 }, photos)).toBeNull();
    // A phone camera that gives no type: the name decides.
    expect(checkFile({ name: "IMG_0012.JPG", type: "", size: 1000 }, photos)).toBeNull();
    expect(checkFile({ name: "IMG_0012.HEIC", type: "", size: 1000 }, photos)).toBe("photo");
    expect(checkFile({ name: "form.webp", type: "image/webp", size: 1000 }, photos)).toBe("photo");
    expect(checkFile({ name: "form.jpg", type: "image/jpeg", size: MAX_UPLOAD_BYTES + 1 }, photos)).toBe("too_large");
    expect(checkFile({ name: "form.jpg", type: "image/jpeg", size: 0 }, photos)).toBe("empty");
  });
  it("stops other files, files over 15 MB and empty files", () => {
    expect(checkFile({ name: "form.docx", type: "application/msword", size: 1000 })).toBe("not_pdf");
    expect(checkFile({ name: "form.pdf", type: "application/pdf", size: MAX_UPLOAD_BYTES + 1 })).toBe("too_large");
    expect(checkFile({ name: "form.pdf", type: "application/pdf", size: 0 })).toBe("empty");
  });
});

describe("uploadErrorKey (a friendly message for every refusal)", () => {
  it("maps the server's codes", () => {
    const codes: [number, string, string][] = [
      [413, "too_large", "too_large"], [413, "too_many_pages", "too_many_pages"],
      [415, "not_a_pdf", "not_a_pdf"], [415, "photo_needs_vision", "photo"], [422, "photo_unreadable", "photo_unreadable"],
      [422, "encrypted", "encrypted"], [422, "unreadable", "unreadable"], [422, "no_fields", "no_fields"],
      [422, "scan_needs_vision", "scan"], [422, "too_complex", "too_complex"],
      [429, "rate_limited", "rate_limited"], [503, "upload_needs_full_app", "needs_full_app"], [0, "network_error", "network"],
    ];
    for (const [status, code, key] of codes) expect(uploadErrorKey({ status, code })).toBe(key);
  });
  it("falls back on the HTTP status, then on a general message, for a code it does not know", () => {
    expect(uploadErrorKey({ status: 413, code: "http_error" })).toBe("too_large");
    expect(uploadErrorKey({ status: 415, code: "weird" })).toBe("not_a_pdf");
    expect(uploadErrorKey({ status: 429, code: "slow_down" })).toBe("rate_limited");
    expect(uploadErrorKey({ status: 503, code: "http_error" })).toBe("needs_full_app");
    expect(uploadErrorKey({ status: 404, code: "not_found" })).toBe("expired");
    expect(uploadErrorKey({ status: 422, code: "something_new" })).toBe("generic");
    expect(uploadErrorKey(new Error("boom"))).toBe("generic");
    expect(uploadErrorKey(null)).toBe("generic");
  });
  it("a refused save says what to do (keep one box on; a locked box stays blank)", () => {
    expect(reviewErrorKey({ status: 422, code: "no_fields" })).toBe("none_on");
    expect(reviewErrorKey({ status: 409, code: "locked_field" })).toBe("locked");
    expect(reviewErrorKey({ status: 404, code: "not_found" })).toBe("expired");
  });
  it("has a message for every key in English, Gujarati and Hindi", () => {
    const keys = ["none_on", "locked","too_large", "too_many_pages", "not_a_pdf", "photo", "photo_unreadable", "encrypted", "unreadable", "no_fields", "scan", "too_complex", "rate_limited", "needs_full_app", "network", "expired", "generic", "empty"] as const;
    for (const k of keys) {
      expect(en.upload.errors[k]).toBeTruthy();
      expect(gu.upload?.errors?.[k]).toBeTruthy();
      expect(hi.upload?.errors?.[k]).toBeTruthy();
    }
  });
});

describe("the result card", () => {
  const skipped = [
    { label: "OTP", reason: "secret" },
    { label: "Signature of applicant", reason: "signature" },
    { label: "Branch code", reason: "office_use" },
    { label: "Second signature", reason: "signature" },
    { label: "Mystery", reason: "brand_new_reason" },
    { label: "PERSONAL DETAILS", reason: "heading" },
  ];
  it("groups the skipped boxes by reason, in a fixed order, unknown reasons last", () => {
    expect(groupSkipped(skipped)).toEqual([
      { reason: "signature", labels: ["Signature of applicant", "Second signature"] },
      { reason: "office_use", labels: ["Branch code"] },
      { reason: "secret", labels: ["OTP"] },
      { reason: "heading", labels: ["PERSONAL DETAILS"] },
      { reason: "other", labels: ["Mystery"] },
    ]);
    expect(groupSkipped([])).toEqual([]);
  });
  it("says each reason in plain words, in all three languages", () => {
    for (const g of groupSkipped(skipped)) {
      expect(en.upload.reasons[g.reason]).toBeTruthy();
      expect(gu.upload?.reasons?.[g.reason]).toBeTruthy();
      expect(hi.upload?.reasons?.[g.reason]).toBeTruthy();
    }
  });
  it("counts boxes to ask, boxes left blank and unsure boxes", () => {
    expect(resultCounts({ fields_found: 20, fields_to_ask: 14, skipped, unsure: [{ label: "a" }, { label: "b" }] })).toEqual({ ask: 14, blank: 6, unsure: 2 });
    // The skipped list is the floor when the totals disagree.
    expect(resultCounts({ fields_found: 10, fields_to_ask: 10, skipped: skipped.slice(0, 2), unsure: [] })).toEqual({ ask: 10, blank: 2, unsure: 0 });
  });
});

describe("afterUpload (where the answer leads)", () => {
  it("a form we already support skips the review and opens the desk on the checked pack", () => {
    const o = afterUpload({ matched_pack: "bob_aof_individual", form_id: "bob_aof_individual", upload_id: null });
    expect(o).toEqual({ kind: "matched", formId: "bob_aof_individual" });
    expect(canReview(o)).toBe(false);
    expect(deskTarget(o.formId)).toBe("/desk?form=bob_aof_individual");
    expect(isUploadedForm(o.formId)).toBe(false);
  });
  it("a new form can be reviewed, and starts on its up_ id", () => {
    const o = afterUpload({ matched_pack: null, form_id: "up_3fa9", upload_id: "u1" });
    expect(o).toEqual({ kind: "mapped", formId: "up_3fa9", uploadId: "u1" });
    expect(canReview(o)).toBe(true);
    expect(deskTarget(o.formId)).toBe("/desk?form=up_3fa9");
    expect(isUploadedForm(o.formId)).toBe(true);
    expect(isUploadedForm(null)).toBe(false);
  });
});

describe("review: what can change", () => {
  const fields = [
    field({ id: "name" }),
    field({ id: "sign", ask: false, skip_reason: "signature" }),
    field({ id: "office", ask: false, skip_reason: "office_use" }),
    field({ id: "otp", ask: false, skip_reason: "secret" }),
    field({ id: "tick", ask: false, skip_reason: "checkbox" }),
    field({ id: "maybe", ask: false, confidence: 0.3 }),
  ];

  it("locks signature, bank-only and secret boxes: they can never be turned on", () => {
    for (const id of ["sign", "office", "otp"]) {
      expect(isLocked(fields.find((f) => f.id === id)!)).toBe(true);
      expect(toggleAsk(fields, id)).toBe(fields);
    }
    expect(toggleAsk(fields, "no_such_box")).toBe(fields);
  });
  it("turns other boxes on and off", () => {
    expect(toggleAsk(fields, "tick").find((f) => f.id === "tick")!.ask).toBe(true);
    expect(toggleAsk(fields, "name").find((f) => f.id === "name")!.ask).toBe(false);
  });
  it("colours the boxes: green asked, grey blank or locked, amber unsure", () => {
    expect(fields.map(boxTone)).toEqual(["ask", "locked", "locked", "locked", "blank", "unsure"]);
  });

  it("the PATCH carries only the boxes that changed, and only what changed in each", () => {
    expect(changedFields(fields, fields)).toEqual([]);
    let next = toggleAsk(fields, "tick");
    next = editField(next, "name", { label: "  Full name  " });
    next = editField(next, "maybe", { type: "mobile_in" });
    expect(changedFields(fields, next)).toEqual([
      { id: "name", label: "Full name" },
      { id: "tick", ask: true },
      { id: "maybe", type: "mobile_in" },
    ]);
  });
  it("a change taken back is not sent, an emptied name is not sent, and a locked box is never sent as on", () => {
    expect(changedFields(fields, toggleAsk(toggleAsk(fields, "tick"), "tick"))).toEqual([]);
    expect(changedFields(fields, editField(fields, "name", { label: "   " }))).toEqual([]);
    const forced = fields.map((f) => (f.id === "otp" ? { ...f, ask: true } : f));
    expect(changedFields(fields, forced)).toEqual([]);
  });
});
