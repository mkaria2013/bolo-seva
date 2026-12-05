import { describe, expect, it } from "vitest";

import {
  freshClock,
  isKioskUrl,
  KIOSK_AFTER_DELIVERY_MS,
  KIOSK_COUNTDOWN_MS,
  KIOSK_IDLE_MS,
  kioskDecision,
  onActivity,
  onDelivered,
  onStay,
  quietMs,
  type KioskInput,
} from "@/features/desk/kiosk";

const T0 = 1_000_000;
/** A finished form in kiosk mode, untouched since T0. */
const at = (ms: number, over: Partial<KioskInput> = {}): KioskInput => ({
  kiosk: true,
  agreed: true,
  finished: true,
  busy: false,
  ...freshClock(T0),
  now: T0 + ms,
  ...over,
});

describe("kiosk: the link", () => {
  it("is on only with ?kiosk=1", () => {
    expect(isKioskUrl("?kiosk=1")).toBe(true);
    expect(isKioskUrl("?demo=1&kiosk=1")).toBe(true);
    expect(isKioskUrl("")).toBe(false);
    expect(isKioskUrl("?kiosk=0")).toBe(false);
    expect(isKioskUrl("?kiosk=true")).toBe(false);
  });
});

describe("kiosk: when to clear the desk", () => {
  it("uses the timings in the plan: 60 s idle, then a 10 s countdown", () => {
    expect(KIOSK_IDLE_MS).toBe(60_000);
    expect(KIOSK_COUNTDOWN_MS).toBe(10_000);
  });

  it("waits for 60 s after the form is finished", () => {
    expect(kioskDecision(at(0))).toEqual({ kind: "wait" });
    expect(kioskDecision(at(59_999))).toEqual({ kind: "wait" });
  });

  it("then counts down from 10 and clears at zero", () => {
    expect(kioskDecision(at(60_000))).toEqual({ kind: "countdown", secondsLeft: 10 });
    expect(kioskDecision(at(60_500))).toEqual({ kind: "countdown", secondsLeft: 10 });
    expect(kioskDecision(at(65_000))).toEqual({ kind: "countdown", secondsLeft: 5 });
    expect(kioskDecision(at(69_999))).toEqual({ kind: "countdown", secondsLeft: 1 });
    expect(kioskDecision(at(70_000))).toEqual({ kind: "reset" });
    expect(kioskDecision(at(500_000))).toEqual({ kind: "reset" });
  });

  it("never clears a conversation that is still being answered", () => {
    for (const ms of [0, 60_000, 70_000, 3_600_000]) {
      expect(kioskDecision(at(ms, { finished: false }))).toEqual({ kind: "wait" });
    }
  });

  it("never clears before consent, while a reply is on its way, or outside kiosk mode", () => {
    expect(kioskDecision(at(3_600_000, { agreed: false }))).toEqual({ kind: "wait" });
    expect(kioskDecision(at(3_600_000, { busy: true }))).toEqual({ kind: "wait" });
    expect(kioskDecision(at(3_600_000, { kiosk: false }))).toEqual({ kind: "wait" });
  });

  it("starts the wait again on any touch or key", () => {
    const touched = onActivity(freshClock(T0), T0 + 59_000);
    expect(kioskDecision(at(65_000, touched))).toEqual({ kind: "wait" });
    expect(kioskDecision(at(59_000 + 60_000, touched))).toEqual({ kind: "countdown", secondsLeft: 10 });
  });

  it("a touch during the countdown cancels it", () => {
    expect(kioskDecision(at(65_000)).kind).toBe("countdown");
    const touched = onActivity(freshClock(T0), T0 + 65_000);
    expect(kioskDecision(at(65_001, touched))).toEqual({ kind: "wait" });
    expect(kioskDecision(at(75_000, touched))).toEqual({ kind: "wait" });
  });
});

describe("kiosk: after the PDF was downloaded or sent", () => {
  it("waits a shorter time, then shows the same 10 s countdown", () => {
    const delivered = onDelivered(freshClock(T0), T0 + 5_000);
    expect(quietMs(delivered)).toBe(KIOSK_AFTER_DELIVERY_MS);
    expect(kioskDecision(at(5_000 + KIOSK_AFTER_DELIVERY_MS - 1, delivered))).toEqual({ kind: "wait" });
    expect(kioskDecision(at(5_000 + KIOSK_AFTER_DELIVERY_MS, delivered))).toEqual({ kind: "countdown", secondsLeft: 10 });
    expect(kioskDecision(at(5_000 + KIOSK_AFTER_DELIVERY_MS + KIOSK_COUNTDOWN_MS, delivered))).toEqual({ kind: "reset" });
  });

  it("always warns first: there is no clear without a countdown", () => {
    const delivered = onDelivered(freshClock(T0), T0);
    let sawCountdown = false;
    for (let ms = 0; ms <= 120_000; ms += 500) {
      const d = kioskDecision(at(ms, delivered));
      if (d.kind === "countdown") sawCountdown = true;
      if (d.kind === "reset") {
        expect(sawCountdown).toBe(true);
        return;
      }
    }
    throw new Error("the desk never cleared");
  });

  it("still does not clear while the form is unfinished", () => {
    const delivered = onDelivered(freshClock(T0), T0);
    expect(kioskDecision(at(3_600_000, { ...delivered, finished: false }))).toEqual({ kind: "wait" });
  });
});

describe("kiosk: Stay", () => {
  it("cancels the countdown and gives the full 60 s again", () => {
    const delivered = onDelivered(freshClock(T0), T0);
    const pressedAt = KIOSK_AFTER_DELIVERY_MS + 4_000; // in the middle of the countdown
    expect(kioskDecision(at(pressedAt, delivered)).kind).toBe("countdown");

    const stayed = onStay(delivered, T0 + pressedAt);
    expect(quietMs(stayed)).toBe(KIOSK_IDLE_MS);
    expect(kioskDecision(at(pressedAt, stayed))).toEqual({ kind: "wait" });
    expect(kioskDecision(at(pressedAt + 59_999, stayed))).toEqual({ kind: "wait" });
    expect(kioskDecision(at(pressedAt + 60_000, stayed))).toEqual({ kind: "countdown", secondsLeft: 10 });
    expect(kioskDecision(at(pressedAt + 70_000, stayed))).toEqual({ kind: "reset" });
  });

  it("a second download after Stay brings the short wait back", () => {
    const stayed = onStay(onDelivered(freshClock(T0), T0), T0 + 20_000);
    const again = onDelivered(stayed, T0 + 30_000);
    expect(quietMs(again)).toBe(KIOSK_AFTER_DELIVERY_MS);
    expect(again.lastActivityAt).toBe(T0 + 30_000);
  });

  it("a new customer starts with a clean clock", () => {
    expect(freshClock(T0 + 1)).toEqual({ delivered: false, stayed: false, lastActivityAt: T0 + 1 });
  });
});
