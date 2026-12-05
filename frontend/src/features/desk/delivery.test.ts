import { describe, expect, it } from "vitest";

import { cleanAddress, newSendKey, readyChannels, sendErrorKey, spaced } from "./delivery";

describe("readyChannels", () => {
  it("lists only the channels that can send, WhatsApp first", () => {
    expect(readyChannels(null)).toEqual([]);
    expect(readyChannels({ channels: { whatsapp: false, email: false }, deliveries: [] })).toEqual([]);
    expect(readyChannels({ channels: { whatsapp: true, email: true }, deliveries: [] })).toEqual(["whatsapp", "email"]);
    expect(readyChannels({ channels: { whatsapp: false, email: true }, deliveries: [] })).toEqual(["email"]);
  });
});

describe("cleanAddress", () => {
  it("takes a mobile number however it is typed", () => {
    expect(cleanAddress("whatsapp", "98250 12345")).toBe("9825012345");
    expect(cleanAddress("whatsapp", "+91 98250-12345")).toBe("9825012345");
    expect(cleanAddress("whatsapp", "09825012345")).toBe("9825012345");
  });

  it("refuses what is not an Indian mobile number", () => {
    for (const bad of ["", "12345", "1234567890", "98250123456", "abc"]) {
      expect(cleanAddress("whatsapp", bad)).toBeNull();
    }
  });

  it("takes an email address and refuses the rest", () => {
    expect(cleanAddress("email", " Ramesh.Patel@Gmail.com ")).toBe("ramesh.patel@gmail.com");
    for (const bad of ["", "ramesh", "ramesh@", "ramesh@gmail", "ra mesh@gmail.com"]) {
      expect(cleanAddress("email", bad)).toBeNull();
    }
  });
});

describe("spaced", () => {
  it("puts a space between every character, to be read out", () => {
    expect(spaced("9825012345")).toBe("9 8 2 5 0 1 2 3 4 5");
    expect(spaced("a@b.in")).toBe("a @ b . i n");
  });
});

describe("sendErrorKey", () => {
  it("maps the server's refusals to messages", () => {
    expect(sendErrorKey(502, "not_on_whatsapp")).toBe("notOnWhatsapp");
    expect(sendErrorKey(422, "bad_address")).toBe("badAddress");
    expect(sendErrorKey(422, "no_password")).toBe("noPassword");
    expect(sendErrorKey(503, "channel_not_ready")).toBe("notReady");
    expect(sendErrorKey(409, "not_ready")).toBe("notConfirmed");
    expect(sendErrorKey(429, "http_error")).toBe("tooMany");
    expect(sendErrorKey(0, "network_error")).toBe("noServer");
  });

  it("never shows an unknown code: it becomes the general message", () => {
    expect(sendErrorKey(502, "something_new")).toBe("failed");
  });
});

describe("newSendKey", () => {
  it("gives a different key each time", () => {
    expect(newSendKey()).not.toBe(newSendKey());
  });
});
