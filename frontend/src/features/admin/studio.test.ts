import { describe, expect, it } from "vitest";

import {
  draftsFrom, editDraft, emptyMeta, promoteBody, studioErrorKey, studioProblems, suggestPackId, type FieldDraft, type PackMeta,
} from "@/features/admin/studio";
import { en } from "@/i18n/en";
import { gu } from "@/i18n/gu";
import { hi } from "@/i18n/hi";
import type { FormDetail, UploadDetail, UploadField } from "@/lib/contracts";

const field = (over: Partial<UploadField> & { id: string }): UploadField => ({
  label: over.id, page: 1, type: "text", ask: true, required: false, confidence: 0.9, skip_reason: null, box: null, ...over,
});

const DETAIL: UploadDetail = {
  upload_id: "abc",
  form_id: "up_abc",
  pages: 1,
  page_sizes: [{ page: 1, width: 595, height: 842 }],
  fields: [field({ id: "full_name", label: "Full Name", type: "name" }), field({ id: "pan", label: "PAN", type: "pan" }), field({ id: "sig", ask: false, skip_reason: "signature" })],
};

const FORM = {
  form_id: "up_abc",
  fields: [{ id: "full_name", label: { en: "Full Name", gu: "પૂરું નામ" } }, { id: "pan", label: { en: "PAN" } }],
  services: { fill: { label: { en: "Uploaded form" }, require: ["full_name"], skip: [], ask_only_if: {}, force: {}, optional: ["pan"] } },
} as unknown as FormDetail;

const META: PackMeta = {
  packId: "demo_form",
  title: { en: "Demo form", gu: "ડેમો ફોર્મ", hi: "" },
  bankCode: "DEMO",
  bankName: { en: "Demo Bank", gu: "", hi: "" },
  officialPage: "",
  pdfUrl: " https://example.org/a.pdf ",
  serviceLabel: { en: "Open an account", gu: "", hi: "" },
};

const drafts = (): FieldDraft[] => draftsFrom(DETAIL, FORM);

describe("draftsFrom", () => {
  it("takes the asked boxes only, with the service's required set", () => {
    const d = drafts();
    expect(d.map((x) => x.id)).toEqual(["full_name", "pan"]);
    expect(d[0]).toMatchObject({ newId: "full_name", type: "name", required: true, label: { en: "Full Name", gu: "પૂરું નામ", hi: "" } });
    expect(d[1]!.required).toBe(false);
  });

  it("works without the form detail", () => {
    expect(draftsFrom(DETAIL, null).map((x) => x.required)).toEqual([false, false]);
  });
});

describe("studioProblems", () => {
  it("passes a complete draft", () => {
    expect(studioProblems(META, drafts())).toEqual([]);
  });

  it("names what stops a save", () => {
    expect(studioProblems(emptyMeta(), [])).toEqual(expect.arrayContaining(["packId", "title", "bankCode", "bankName", "serviceLabel"]));
    for (const packId of ["up_mine", "ab", "Demo", "1x", "../evil", "a b"]) expect(studioProblems({ ...META, packId }, drafts())).toContain("packId");
    expect(studioProblems({ ...META, bankCode: "demo" }, drafts())).toContain("bankCode");
    expect(studioProblems({ ...META, officialPage: "ftp://x" }, drafts())).toContain("url");
    expect(studioProblems(META, editDraft(drafts(), "pan", { newId: "full_name" }))).toContain("duplicateId");
    expect(studioProblems(META, editDraft(drafts(), "pan", { newId: "Bad Id" }))).toContain("fieldId");
    expect(studioProblems(META, editDraft(drafts(), "pan", { label: { en: " ", gu: "", hi: "" } }))).toContain("fieldLabel");
    expect(studioProblems(META, editDraft(drafts(), "pan", { section: "My Section" }))).toContain("section");
    expect(studioProblems(META, editDraft(drafts(), "full_name", { required: false }))).toContain("noRequired");
  });
});

describe("promoteBody", () => {
  it("sends the server's contract, and only the words that exist", () => {
    const changed = editDraft(editDraft(drafts(), "pan", { newId: "pan_number", section: "tax", confirm: "explicit" }), "full_name", { label: { en: " Full name ", gu: "પૂરું નામ", hi: "पूरा नाम" } });
    expect(promoteBody(META, changed)).toEqual({
      pack_id: "demo_form",
      title: { en: "Demo form", gu: "ડેમો ફોર્મ" },
      bank_code: "DEMO",
      bank_name: { en: "Demo Bank" },
      official_page: null,
      pdf_url: "https://example.org/a.pdf",
      service_label: { en: "Open an account" },
      fields: [
        { id: "full_name", label: { en: "Full name", gu: "પૂરું નામ", hi: "पूरा नाम" }, type: "name", required: true },
        { id: "pan", new_id: "pan_number", label: { en: "PAN" }, type: "pan", required: false, section: "tax", confirm: "explicit" },
      ],
    });
  });
});

describe("suggestPackId", () => {
  it("makes an id the server accepts", () => {
    expect(suggestPackId("Savings Account Form (BoB)")).toBe("savings_account_form_bob");
    expect(suggestPackId("2024 Form")).toBe("form");
    expect(suggestPackId("Up form")).toBe("form_up_form");
    expect(suggestPackId("ગુજરાતી")).toBe("");
  });
});

describe("studioErrorKey", () => {
  it("maps refusals", () => {
    expect(studioErrorKey({ status: 403, code: "studio_forbidden" })).toBe("forbidden");
    expect(studioErrorKey({ status: 409, code: "pack_exists" })).toBe("exists");
    expect(studioErrorKey({ status: 404, code: "not_found" })).toBe("expired");
    expect(studioErrorKey({ status: 0, code: "network_error" })).toBe("network");
    expect(studioErrorKey({ status: 422, code: "pack_invalid" })).toBe("server");
  });
});

describe("the words", () => {
  it("have a sentence for every problem and error, in three languages", () => {
    const problems = ["packId", "title", "bankCode", "bankName", "serviceLabel", "url", "fieldId", "duplicateId", "fieldLabel", "section", "noRequired"] as const;
    const errors = ["forbidden", "exists", "expired", "network", "rateLimited", "server", "notPdf"] as const;
    for (const words of [en.studio, gu.studio, hi.studio]) {
      for (const p of problems) expect(words?.problems?.[p]).toBeTruthy();
      for (const e of errors) expect(words?.errors?.[e]).toBeTruthy();
    }
  });
});
