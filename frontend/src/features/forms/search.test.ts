import { describe, expect, it } from "vitest";

import { entriesFrom, search, UPCOMING_BANKS } from "@/features/forms/search";
import type { FormSummary } from "@/lib/contracts";

const L = (en: string, gu: string, hi = en) => ({ en, gu, hi });
const BOB = { code: "BARB", name: L("Bank of Baroda", "બેંક ઓફ બરોડા", "बैंक ऑफ़ बड़ौदा") };
const FORMS = [
  { form_id: "bob_aof_individual", bank: BOB, title: L("Account Opening Form for Individuals", "વ્યક્તિગત ખાતું ખોલવાનું ફોર્મ"),
    services: [{ id: "savings_regular", label: L("Savings account, single holder", "બચત ખાતું, એક ધારક") }, { id: "savings_minor_guardian", label: L("Savings account for a minor", "સગીર માટે બચત ખાતું") }] },
  { form_id: "bob_ckyc_declaration", bank: BOB, title: L("CKYC supplementary declaration", "CKYC પૂરક ઘોષણા"), services: [{ id: "ckyc_declaration", label: L("CKYC declaration for a new account", "નવા ખાતા માટે CKYC ઘોષણા") }] },
  { form_id: "bob_neft_rtgs_slip", bank: BOB, title: L("NEFT / RTGS paying slip", "NEFT / RTGS ચુકવણી સ્લિપ"), services: [{ id: "neft_transfer", label: L("Send money by NEFT or RTGS", "NEFT કે RTGS થી પૈસા મોકલો") }] },
  { form_id: "mock_demo_form", bank: { code: "DEMO", name: L("Bolo Seva Demo Bank (fictional)", "બોલો સેવા ડેમો બેંક (કાલ્પનિક)") }, title: L("Demo form", "ડેમો ફોર્મ"), services: [{ id: "demo", label: L("Demo savings account", "ડેમો બચત ખાતું") }] },
] as unknown as FormSummary[];
const ENTRIES = entriesFrom(FORMS);
const top = (q: string) => search(q, ENTRIES)[0]?.serviceId;

describe("form search", () => {
  it("lists every service of every form for an empty query", () => {
    expect(search("", ENTRIES)).toHaveLength(5);
  });

  it("finds a form by bank, service or plain words, in three languages", () => {
    expect(top("NEFT")).toBe("neft_transfer");
    expect(top("પૈસા મોકલો")).toBe("neft_transfer");
    expect(top("ckyc")).toBe("ckyc_declaration");
    expect(top("સગીર")).toBe("savings_minor_guardian");
    expect(top("દીકરીનું ખાતું")).toBe("savings_minor_guardian");
    expect(top("બરોડા બચત ખાતું")).toBe("savings_regular");
    expect(top("bob savings")).toBe("savings_regular");
    expect(top("बड़ौदा बचत खाता")).toBe("savings_regular");
  });

  it("a whole spoken sentence still finds the form", () => {
    expect(top("મારે બરોડા બેંકમાં બચત ખાતું ખોલવું છે")).toBe("savings_regular");
  });

  it("shows the close matches only", () => {
    const ids = search("બરોડા બચત ખાતું.", ENTRIES).map((e) => e.serviceId);
    expect(ids[0]).toBe("savings_regular");
    expect(ids).not.toContain("neft_transfer");
    expect(ids).not.toContain("ckyc_declaration");
  });

  it("a word every bank has does not match every form", () => {
    expect(search("બેંક", ENTRIES)).toHaveLength(0);
  });

  it("banks without forms are found as coming soon", () => {
    expect(search("SBI", UPCOMING_BANKS).map((b) => b.bankCode)).toEqual(["SBIN"]);
    expect(search("એચડીએફસી", UPCOMING_BANKS).map((b) => b.bankCode)).toEqual(["HDFC"]);
    expect(search("NEFT", UPCOMING_BANKS)).toHaveLength(0);
  });
});
