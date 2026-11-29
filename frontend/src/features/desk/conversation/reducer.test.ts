import { describe, expect, it } from "vitest";

import { boxStatus, filledCount, helperMayType, initialState, isDone, reducer, type Action, type ConversationState } from "@/features/desk/conversation/reducer";

const run = (...actions: Action[]): ConversationState => actions.reduce(reducer, initialState);
const voice: Action = { type: "next", source: "voice" };

/** Greeting → service → yes (fetch starts) → fetch finishes → requirements. */
const toRequirements = (): ConversationState =>
  run({ type: "start" }, voice, voice, { type: "fetch", phase: 2 }, { type: "fetch", phase: 3 });

describe("conversation reducer", () => {
  it("starts with a greeting and logs the consent", () => {
    const s = run({ type: "start" });
    expect(s.state).toBe("GREETING");
    expect(s.log[0]?.who).toBe("customer");
    expect(s.messages).toHaveLength(1);
  });

  it("blocks answers while the form is being fetched", () => {
    const s = run({ type: "start" }, voice, voice);
    expect(s.state).toBe("FORM_FETCH");
    expect(s.fetch).toBe(1);
    expect(reducer(s, voice)).toBe(s);
  });

  it("opens the form and explains what is needed once the fetch finishes", () => {
    const s = toRequirements();
    expect(s.fetch).toBe(3);
    expect(s.state).toBe("EXPLAIN_REQUIREMENTS");
  });

  it("fills the four required boxes and reaches the final confirm", () => {
    let s = toRequirements();
    for (let i = 0; i < 9; i++) s = reducer(s, voice);
    expect(s.state).toBe("FINAL_CONFIRM");
    expect(filledCount(s)).toBe(4);
    expect(s.values).toMatchObject({ full_name: "RAMESHBHAI PATEL", dob: "1991-04-17", gender: "M", mobile: "9876543210" });
    expect(boxStatus(s, "pan")).toBe("skip");
    expect(boxStatus(s, "guardian_name")).toBe("cond");
    expect(boxStatus(s, "applicant_signature")).toBe("sign");
  });

  it("never lets the helper give the final yes", () => {
    let s = toRequirements();
    for (let i = 0; i < 9; i++) s = reducer(s, voice);
    expect(helperMayType(s)).toBe(false);
    expect(isDone(reducer(s, voice))).toBe(true);
  });

  it("prints a helper fix only after the customer says yes", () => {
    let s = toRequirements();
    for (let i = 0; i < 8; i++) s = reducer(s, voice); // mobile filled
    s = reducer(s, { type: "helperFix", field: "mobile", value: "9876543211" });
    expect(s.pending).toEqual({ field: "mobile", value: "9876543211" });
    expect(s.values.mobile).toBe("9876543210");
    expect(boxStatus(s, "mobile")).toBe("confirm");
    expect(reducer(s, voice)).toBe(s); // no progress while a change waits

    const rejected = reducer(s, { type: "answerPending", yes: false });
    expect(rejected.values.mobile).toBe("9876543210");

    const accepted = reducer(s, { type: "answerPending", yes: true });
    expect(accepted.values.mobile).toBe("9876543211");
    expect(accepted.corrected).toBe(true);
    expect(accepted.log.at(-1)?.who).toBe("customer");
  });

  it("explains each box before asking when the switch is on", () => {
    let s = reducer(toRequirements(), { type: "explainOn", on: true });
    s = reducer(s, voice); // facts
    s = reducer(s, voice); // card chosen → full name asked
    const explain = s.messages.filter((m) => m.card === "explain");
    expect(explain.at(-1)?.field).toBe("full_name");
  });

  it("answers side questions without moving the script", () => {
    const s = run({ type: "start" }, { type: "side", key: "sbi" });
    expect(s.step).toBe(0);
    expect(s.messages.some((m) => m.side && m.who === "agent")).toBe(true);
  });
});
