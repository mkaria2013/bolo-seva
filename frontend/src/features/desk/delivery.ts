import type { DeliveryChannel, DeliveryStatus } from "@/lib/api";

/**
 * The logic of the send buttons, apart from the markup so it can be tested.
 * A full number or address is never kept after the send and never logged.
 */

/** The channels that can send here, WhatsApp first. */
export function readyChannels(status: DeliveryStatus | null): DeliveryChannel[] {
  if (!status) return [];
  return (["whatsapp", "email"] as const).filter((c) => status.channels[c]);
}

/** What the helper typed, tidied for the server, or null when it cannot be an address. */
export function cleanAddress(channel: DeliveryChannel, typed: string): string | null {
  const text = typed.trim();
  if (channel === "whatsapp") {
    let digits = text.replace(/\D/g, "");
    if (digits.length === 12 && digits.startsWith("91")) digits = digits.slice(2);
    if (digits.length === 11 && digits.startsWith("0")) digits = digits.slice(1);
    return /^[6-9]\d{9}$/.test(digits) ? digits : null;
  }
  return /^[^\s@]+@[^\s@]+\.[a-z]{2,}$/i.test(text) ? text.toLowerCase() : null;
}

/** "9825012345" -> "9 8 2 5 0 1 2 3 4 5": large and spaced, to be checked aloud before it is used. */
export function spaced(address: string): string {
  return address.split("").join(" ");
}

export type SendErrorKey =
  | "notOnWhatsapp"
  | "badAddress"
  | "noPassword"
  | "notReady"
  | "notConfirmed"
  | "tooMany"
  | "noServer"
  | "failed";

/** A server refusal as a message key. An unknown code is "failed", never the raw code. */
export function sendErrorKey(status: number, code: string): SendErrorKey {
  if (status === 0 || code === "network_error") return "noServer";
  if (status === 429 || code === "rate_limited") return "tooMany";
  if (status === 409) return "notConfirmed";
  if (code === "not_on_whatsapp") return "notOnWhatsapp";
  if (code === "bad_address") return "badAddress";
  if (code === "no_password") return "noPassword";
  if (code === "channel_not_ready") return "notReady";
  return "failed";
}

/** A key for one send: the same key again (a second tap) does not send twice. */
export function newSendKey(): string {
  try {
    return crypto.randomUUID();
  } catch {
    return `send-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  }
}
