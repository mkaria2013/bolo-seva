import { describe, expect, it } from "vitest";

import type { FieldDef, FormDetail, FormSummary, SessionView, TurnResponse } from "@/lib/contracts";
import { boxStatus, filledCount, isDone, requiredCount } from "@/features/desk/conversation/reducer";
import { liveInitial, liveReducer, liveSuggestions } from "@/features/desk/conversation/live";

/** Replies shaped exactly like the conversation engine's engine gave them on 29 Nov (backend tests/test_orchestrator.py). */
const reply = (r: Partial<TurnResponse>): TurnResponse => ({
  state: "FILLING",
  language: "gu-IN",
  agent_text: "…",
  current_field: null,
  form_updates: [],
  progress: { filled: 0, required: 4, skipped: 3 },
  needs_confirm: false,
  ...r,
});

const view = (v: Partial<SessionView>): SessionView => ({
  session_id: "s1", state: "FILLING", language: "gu-IN", language_locked: false, form_id: null, service_id: null,
  current_field: null, agent_text: null, values: {}, progress: { filled: 0, required: 0, skipped: 0 }, ...v,
});
const L = (gu: string, en: string) => ({ gu, en, hi: en });
const FORMS = [
  { form_id: "bob_aof_individual", bank: { code: "BARB", name: L("બેંક ઓફ બરોડા", "Bank of Baroda") }, services: [{ id: "savings_regular", label: L("બચત ખાતું, એક ધારક", "Savings account, single holder") }, { id: "savings_minor_guardian", label: L("સગીર માટે બચત ખાતું", "Savings account for a minor") }] },
  { form_id: "mock_demo_form", bank: { code: "DEMO", name: L("બોલો સેવા ડેમો બેંક (કાલ્પનિક)", "Bolo Seva Demo Bank (fictional)") }, services: [{ id: "demo", label: L("ડેમો", "Demo") }] },
] as unknown as FormSummary[];
const field = (id: string, blank = false) => ({ id, page: 1, render: { leave_blank: blank } }) as unknown as FieldDef;
const BOB = {
  form_id: "bob_aof_individual",
  fields: [field("applicant_first_name"), field("mobile"), field("email"), field("signature", true)],
  services: { savings_regular: { label: L("", ""), require: ["applicant_first_name", "mobile"], skip: ["email"], ask_only_if: {}, force: {} } },
} as unknown as FormDetail;

const open = () => liveReducer(liveInitial, { type: "liveOpen", res: { session_id: "s1", state: "GREETING", language: "gu-IN", agent_text: "નમસ્તે" } });

describe("live conversation (the conversation engine's engine)", () => {
  it("opens with the greeting and suggests yes / no", () => {
    const s = open();
    expect(s.mode).toBe("live");
    expect(s.messages.at(-1)?.text.gu).toBe("નમસ્તે");
    expect(liveSuggestions(s)).toEqual(["હા", "ના"]);
    expect(s.fetch).toBe(0); // the form is not open yet
  });

  it("opens the form only when the engine has chosen one", () => {
    let s = liveReducer(open(), { type: "liveReply", res: reply({ state: "BANK_PICK" }) });
    expect(s.fetch).toBe(0);
    s = liveReducer(s, { type: "liveSession", view: view({ form_id: "bob_aof_individual" }) });
    expect(s.fetch).toBe(3);
    expect(s.formId).toBe("bob_aof_individual");
  });

  it("offers the banks, then the chosen bank's services, by the names the engine accepts", () => {
    let s = liveReducer(open(), { type: "liveForms", forms: FORMS });
    s = liveReducer(s, { type: "liveReply", res: reply({ state: "BANK_PICK" }) });
    expect(liveSuggestions(s)).toEqual(["બેંક ઓફ બરોડા", "બોલો સેવા ડેમો બેંક (કાલ્પનિક)"]);
    s = liveReducer(s, { type: "liveReply", res: reply({ state: "SERVICE_PICK" }) });
    s = liveReducer(s, { type: "liveSession", view: view({ form_id: "bob_aof_individual" }) });
    expect(liveSuggestions(s)).toEqual(["બચત ખાતું, એક ધારક", "સગીર માટે બચત ખાતું"]);
  });

  it("optional boxes: offered by name with a 'no', and shown as optional until added", () => {
    let s = liveReducer(open(), { type: "liveForms", forms: FORMS });
    s = liveReducer(s, { type: "labels", labels: { email: { gu: "ઈમેલ સરનામું", en: "Email address" }, pan_no: { gu: "PAN નંબર", en: "PAN number" } } });
    s = liveReducer(s, { type: "liveReply", res: reply({ state: "OPTIONAL_PICK" }) });
    s = liveReducer(s, { type: "liveSession", view: view({ optional_fields: ["email", "pan_no"] }) });
    expect(liveSuggestions(s)).toEqual(["ના", "ઈમેલ સરનામું", "PAN નંબર"]);
    expect(s.optionalFields).toEqual(["email", "pan_no"]);
  });

  it("a box with fixed choices offers the form's own choices to tap", () => {
    const choice = (id: string, options: Record<string, ReturnType<typeof L>>) => ({ id, page: 1, type: "enum", options, render: { leave_blank: false } }) as unknown as FieldDef;
    const form = {
      fields: [
        choice("marital_status", { single: L("અપરિણીત", "Unmarried"), married: L("પરિણીત", "Married") }),
        choice("occupation", { salaried: L("નોકરી", "Salaried"), self_employed: L("પોતાનો ધંધો કે ખેતી", "Own business or farming"), other: L("અન્ય", "Other") }),
        { id: "is_minor", page: 1, type: "bool", render: { leave_blank: false } } as unknown as FieldDef,
        choice("district", Object.fromEntries(Array.from({ length: 9 }, (_, i) => [`d${i}`, L(`જિલ્લો ${i}`, `District ${i}`)]))),
        field("mobile"),
      ],
    } as unknown as FormDetail;
    const at = (id: string) => liveReducer(open(), { type: "liveReply", res: reply({ state: "FILLING", current_field: id }) });
    expect(liveSuggestions(at("marital_status"), form)).toEqual(["અપરિણીત", "પરિણીત"]);
    expect(liveSuggestions(at("occupation"), form)).toEqual(["નોકરી", "પોતાનો ધંધો કે ખેતી", "અન્ય"]);
    // A yes-or-no box offers yes and no.
    expect(liveSuggestions(at("is_minor"), form)).toEqual(["હા", "ના"]);
    // Nine choices are a list to read, not buttons: nothing is offered.
    expect(liveSuggestions(at("district"), form)).toEqual([]);
    // A box with no choices keeps its sample answer.
    expect(liveSuggestions(at("mobile"), form)).toEqual(["9876543210"]);
    // Without the form on hand nothing changes: the old sample answers, in their old order.
    expect(liveSuggestions(at("marital_status"))).toEqual(["પરિણીત", "અપરિણીત"]);
    expect(liveSuggestions(at("occupation"))).toEqual(liveSuggestions(at("occupation"), null));
  });

  it("while a value waits for its yes, the choices give way to yes and no", () => {
    const form = { fields: [{ id: "marital_status", page: 1, type: "enum", options: { single: L("અપરિણીત", "Unmarried"), married: L("પરિણીત", "Married") }, render: { leave_blank: false } }] } as unknown as FormDetail;
    const s = liveReducer(open(), { type: "liveReply", res: reply({ state: "FILLING", current_field: "marital_status", needs_confirm: true, form_updates: [{ field_id: "marital_status", value: "married", source: "typed" }] }) });
    expect(liveSuggestions(s, form)).toEqual(["હા", "ના"]);
  });

  it("spelling mode: no sample answers, and the view's spelling reaches the state", () => {
    let s = liveReducer(open(), { type: "liveForms", forms: FORMS });
    s = liveReducer(s, { type: "liveReply", res: reply({ state: "FILLING", current_field: "applicant_first_name" }) });
    s = liveReducer(s, { type: "liveSession", view: view({ spelling_field: "applicant_first_name", last_heard: "JHAVERCHAND" }) });
    expect(s.spelling).toBe("applicant_first_name");
    expect(s.lastHeard).toBe("JHAVERCHAND");
    expect(liveSuggestions(s)).toEqual([]);
  });

  it("offers each bank once, then every service of a bank with several forms", () => {
    const more = [...FORMS, { form_id: "bob_neft_rtgs_slip", bank: FORMS[0]!.bank, services: [{ id: "neft_transfer", label: L("NEFT કે RTGS થી પૈસા મોકલો", "Send money by NEFT or RTGS") }] }] as unknown as FormSummary[];
    let s = liveReducer(open(), { type: "liveForms", forms: more });
    s = liveReducer(s, { type: "liveReply", res: reply({ state: "BANK_PICK" }) });
    expect(liveSuggestions(s)).toEqual(["બેંક ઓફ બરોડા", "બોલો સેવા ડેમો બેંક (કાલ્પનિક)"]);
    s = liveReducer(s, { type: "liveReply", res: reply({ state: "SERVICE_PICK" }) });
    s = liveReducer(s, { type: "liveSession", view: view({ bank_code: "BARB" }) });
    expect(s.fetch).toBe(0); // no form yet: the service decides it
    expect(liveSuggestions(s)).toEqual(["બચત ખાતું, એક ધારક", "સગીર માટે બચત ખાતું", "NEFT કે RTGS થી પૈસા મોકલો"]);
  });

  it("colours the boxes from the chosen service's plan", () => {
    let s = liveReducer(open(), { type: "liveSession", view: view({ form_id: "bob_aof_individual", service_id: "savings_regular" }) });
    s = liveReducer(s, { type: "liveReply", res: reply({ current_field: "applicant_first_name" }) });
    expect(boxStatus(s, "applicant_first_name", BOB)).toBe("now");
    expect(boxStatus(s, "mobile", BOB)).toBe("todo");
    expect(boxStatus(s, "email", BOB)).toBe("skip");
    expect(boxStatus(s, "signature", BOB)).toBe("sign");
  });

  it("counts from the engine's progress, not the demo's four boxes", () => {
    const s = liveReducer(open(), { type: "liveReply", res: reply({ current_field: "dob", progress: { filled: 3, required: 10, skipped: 4 } }) });
    expect(filledCount(s)).toBe(3);
    expect(requiredCount(s)).toBe(10);
  });

  it("shows a heard value at once but counts it only after the yes", () => {
    let s = liveReducer(open(), { type: "liveReply", res: reply({ current_field: "full_name" }) });
    s = liveReducer(s, { type: "liveReply", res: reply({ current_field: "full_name", needs_confirm: true, form_updates: [{ field_id: "full_name", value: "RAMESHBHAI PATEL", source: "typed" }] }) });
    expect(s.values.full_name).toBe("RAMESHBHAI PATEL");
    expect(boxStatus(s, "full_name")).toBe("confirm");
    expect(filledCount(s)).toBe(0);
    expect(liveSuggestions(s)).toEqual(["હા", "ના"]);
    // After the "yes" the engine counts it (seen in the real engine on 29 Nov: progress 0/4 then 1/4).
    s = liveReducer(s, { type: "liveReply", res: reply({ current_field: "dob", progress: { filled: 1, required: 4, skipped: 3 } }) });
    expect(filledCount(s)).toBe(1);
    expect(boxStatus(s, "full_name")).toBe("ok");
  });

  it("clears a value when the customer says no (value null)", () => {
    let s = liveReducer(open(), { type: "liveReply", res: reply({ current_field: "gender", needs_confirm: true, form_updates: [{ field_id: "gender", value: "F", source: "typed" }] }) });
    s = liveReducer(s, { type: "liveReply", res: reply({ current_field: "gender", form_updates: [{ field_id: "gender", value: null, source: "typed" }] }) });
    expect(s.values.gender).toBeUndefined();
    expect(s.heard).toBeNull();
  });

  it("offers typing after two failed answers to the same question", () => {
    let s = liveReducer(open(), { type: "liveReply", res: reply({ current_field: "mobile" }) });
    s = liveReducer(s, { type: "liveReply", res: reply({ current_field: "mobile" }) }); // "12345": refused
    expect(s.offerTyping).toBe(false);
    s = liveReducer(s, { type: "liveReply", res: reply({ current_field: "mobile" }) }); // refused again
    expect(s.offerTyping).toBe(true);
    s = liveReducer(s, { type: "liveReply", res: reply({ current_field: "mobile", needs_confirm: true, form_updates: [{ field_id: "mobile", value: "9876543210", source: "typed" }] }) });
    s = liveReducer(s, { type: "liveReply", res: reply({ state: "SECTION_READ_BACK" }) });
    expect(s.offerTyping).toBe(false);
  });

  it("is done at RENDER_PDF, and the final yes is the customer's to give", () => {
    let s = liveReducer(open(), { type: "liveReply", res: reply({ state: "FINAL_CONFIRM" }) });
    expect(liveSuggestions(s)[0]).toBe("હા, ફોર્મ બનાવો");
    s = liveReducer(s, { type: "liveReply", res: reply({ state: "RENDER_PDF" }) });
    expect(isDone(s)).toBe(true);
    expect(s.messages.at(-1)?.card).toBe("done");
  });

  it("ignores the demo's scripted steps", () => {
    const s = open();
    expect(liveReducer(s, { type: "next", source: "voice" })).toBe(s);
    expect(liveReducer(s, { type: "helperFix", field: "mobile", value: "1" })).toBe(s);
  });
});
