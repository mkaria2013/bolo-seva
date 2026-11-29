import { describe, expect, it } from "vitest";

import type { TurnResponse } from "@/lib/contracts";
import { boxStatus, filledCount, isDone } from "@/features/desk/conversation/reducer";
import { liveInitial, liveReducer, liveSuggestions } from "@/features/desk/conversation/live";

/** Replies shaped exactly like Person B's engine gave them on 29 Nov (backend tests/test_orchestrator.py). */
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

const open = () => liveReducer(liveInitial, { type: "liveOpen", res: { session_id: "s1", state: "GREETING", language: "gu-IN", agent_text: "નમસ્તે" } });

describe("live conversation (Person B's engine)", () => {
  it("opens with the greeting and suggests yes / no", () => {
    const s = open();
    expect(s.mode).toBe("live");
    expect(s.messages.at(-1)?.text.gu).toBe("નમસ્તે");
    expect(liveSuggestions(s)).toEqual(["હા", "ના"]);
    expect(s.fetch).toBe(0); // the form is not open yet
  });

  it("opens the form when the engine leaves the greeting", () => {
    const s = liveReducer(open(), { type: "liveReply", res: reply({ current_field: "full_name" }) });
    expect(s.fetch).toBe(3);
    expect(s.current).toBe("full_name");
  });

  it("shows a heard value at once but counts it only after the yes", () => {
    let s = liveReducer(open(), { type: "liveReply", res: reply({ current_field: "full_name" }) });
    s = liveReducer(s, { type: "liveReply", res: reply({ current_field: "full_name", needs_confirm: true, form_updates: [{ field_id: "full_name", value: "RAMESHBHAI PATEL", source: "typed" }] }) });
    expect(s.values.full_name).toBe("RAMESHBHAI PATEL");
    expect(boxStatus(s, "full_name")).toBe("confirm");
    expect(filledCount(s)).toBe(0);
    expect(liveSuggestions(s)).toEqual(["હા", "ના"]);
    s = liveReducer(s, { type: "liveReply", res: reply({ current_field: "dob" }) });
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
