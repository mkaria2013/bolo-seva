/**
 * Kiosk mode (/desk?kiosk=1): one shared computer at a service centre, many
 * customers in a row. When a customer is finished and has walked away, the
 * desk clears itself for the next one and the last customer's answers leave
 * the server.
 *
 * This file is only the decisions (pure, unit-tested). The timers, the
 * countdown dialog and the full-screen request are in useKiosk.tsx.
 *
 * The rule:
 *  - nothing happens until the form is finished. A conversation that is still
 *    being answered is never cleared, however long it sits;
 *  - once finished: 60 s with no touch or key starts a 10 s countdown;
 *  - once the PDF was downloaded or sent, the wait is 15 s instead of 60 s;
 *  - any touch or key during the wait or the countdown starts the wait again,
 *    and "Stay" also goes back to the full 60 s.
 */
export const KIOSK_IDLE_MS = 60_000;
export const KIOSK_AFTER_DELIVERY_MS = 15_000;
export const KIOSK_COUNTDOWN_MS = 10_000;

/** Sent by the download and send buttons when the PDF has left the desk. */
export const DELIVERED_EVENT = "bolo-seva:delivered";

export function isKioskUrl(search: string): boolean {
  return new URLSearchParams(search).get("kiosk") === "1";
}

/** Tell the kiosk that the PDF was downloaded or sent. Harmless outside kiosk mode: nobody listens. */
export function announceDelivered(): void {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(DELIVERED_EVENT));
}

export interface KioskInput {
  /** The page was opened with ?kiosk=1. */
  kiosk: boolean;
  /** The customer agreed to start (the consent dialog is closed). */
  agreed: boolean;
  /** The form is complete: the conversation has nothing left to ask. */
  finished: boolean;
  /** A reply, a download or a send is in flight. */
  busy: boolean;
  /** The PDF was downloaded or sent in this conversation. */
  delivered: boolean;
  /** "Stay" was pressed since the form was finished. */
  stayed: boolean;
  /** The last touch or key; also set when the form finishes, on delivery and on "Stay". */
  lastActivityAt: number;
  now: number;
}

export type KioskDecision =
  | { kind: "wait" }
  | { kind: "countdown"; secondsLeft: number }
  | { kind: "reset" };

/** How long the desk waits, untouched, before the countdown starts. */
export function quietMs(input: Pick<KioskInput, "delivered" | "stayed">): number {
  return input.delivered && !input.stayed ? KIOSK_AFTER_DELIVERY_MS : KIOSK_IDLE_MS;
}

export function kioskDecision(input: KioskInput): KioskDecision {
  // Never in the middle of a conversation: only a finished form can be cleared.
  if (!input.kiosk || !input.agreed || !input.finished || input.busy) return { kind: "wait" };
  const idle = input.now - input.lastActivityAt;
  const quiet = quietMs(input);
  if (idle < quiet) return { kind: "wait" };
  const left = quiet + KIOSK_COUNTDOWN_MS - idle;
  if (left <= 0) return { kind: "reset" };
  return { kind: "countdown", secondsLeft: Math.ceil(left / 1000) };
}

/** What the kiosk remembers between ticks. */
export interface KioskClock {
  delivered: boolean;
  stayed: boolean;
  lastActivityAt: number;
}

export const freshClock = (now: number): KioskClock => ({ delivered: false, stayed: false, lastActivityAt: now });

/** A touch or a key: the wait starts again. */
export const onActivity = (clock: KioskClock, now: number): KioskClock => ({ ...clock, lastActivityAt: now });

/** "Stay": the countdown is cancelled and the customer gets the full wait again. */
export const onStay = (clock: KioskClock, now: number): KioskClock => ({ ...clock, stayed: true, lastActivityAt: now });

/** The PDF was downloaded or sent: the short wait applies from now. */
export const onDelivered = (clock: KioskClock, now: number): KioskClock => ({ ...clock, delivered: true, stayed: false, lastActivityAt: now });
