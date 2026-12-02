import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { afterEach, describe, expect, it } from "vitest";

import { A11Y_KEY, a11yFromQuery, initialA11y, readA11y, writeA11y } from "@/lib/a11y";
import { offlineKind } from "@/lib/online";
import { setSpeechRate, SPEECH_RATE, speechRate } from "@/lib/speech";

/** A stand-in for localStorage. */
function memoryStore(start: Record<string, string> = {}) {
  const data = new Map(Object.entries(start));
  return {
    data,
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
  };
}
const blocked = {
  getItem: (): string | null => {
    throw new Error("storage is blocked");
  },
  setItem: (): void => {
    throw new Error("storage is blocked");
  },
  removeItem: (): void => {
    throw new Error("storage is blocked");
  },
};

describe("accessibility mode: the saved choice", () => {
  it("is off until someone turns it on", () => {
    expect(readA11y(memoryStore())).toBe(false);
    expect(readA11y(null)).toBe(false);
  });

  it("is remembered after it is turned on, and forgotten after it is turned off", () => {
    const store = memoryStore();
    expect(writeA11y(store, true)).toBe(true);
    expect(store.data.get(A11Y_KEY)).toBe("1");
    expect(readA11y(store)).toBe(true);

    expect(writeA11y(store, false)).toBe(true);
    expect(store.data.has(A11Y_KEY)).toBe(false);
    expect(readA11y(store)).toBe(false);
  });

  it("treats any other stored value as off", () => {
    expect(readA11y(memoryStore({ [A11Y_KEY]: "yes" }))).toBe(false);
    expect(readA11y(memoryStore({ [A11Y_KEY]: "0" }))).toBe(false);
  });

  it("does not break when storage is blocked", () => {
    expect(readA11y(blocked)).toBe(false);
    expect(writeA11y(blocked, true)).toBe(false);
    expect(writeA11y(null, true)).toBe(false);
  });

  it("uses the same key as the first-paint script in index.html", () => {
    const html = readFileSync(fileURLToPath(new URL("../../index.html", import.meta.url)), "utf8");
    expect(html).toContain(`localStorage.getItem("${A11Y_KEY}")`);
  });
});

describe("accessibility mode: the link", () => {
  it("?a11y=1 turns it on, ?a11y=0 turns it off, anything else says nothing", () => {
    expect(a11yFromQuery("?a11y=1")).toBe(true);
    expect(a11yFromQuery("?kiosk=1&a11y=1")).toBe(true);
    expect(a11yFromQuery("?a11y=0")).toBe(false);
    expect(a11yFromQuery("")).toBeNull();
    expect(a11yFromQuery("?a11y=yes")).toBeNull();
  });

  it("the link wins over the saved choice", () => {
    expect(initialA11y("?a11y=1", memoryStore())).toBe(true);
    expect(initialA11y("?a11y=0", memoryStore({ [A11Y_KEY]: "1" }))).toBe(false);
    expect(initialA11y("", memoryStore({ [A11Y_KEY]: "1" }))).toBe(true);
    expect(initialA11y("", memoryStore())).toBe(false);
    expect(initialA11y("?a11y=1", blocked)).toBe(true);
  });
});

describe("the speaking rate", () => {
  afterEach(() => setSpeechRate(SPEECH_RATE.normal));

  it("is unchanged by default and slower in accessibility mode", () => {
    expect(speechRate()).toBe(0.95);
    expect(SPEECH_RATE.slow).toBeLessThan(SPEECH_RATE.normal);
    setSpeechRate(SPEECH_RATE.slow);
    expect(speechRate()).toBe(SPEECH_RATE.slow);
  });

  it("stays inside a range a browser accepts", () => {
    setSpeechRate(0.1);
    expect(speechRate()).toBe(0.5);
    setSpeechRate(9);
    expect(speechRate()).toBe(1.5);
    setSpeechRate(Number.NaN);
    expect(speechRate()).toBe(SPEECH_RATE.normal);
  });
});

describe("the offline banner says only what is true", () => {
  it("shows nothing while online", () => {
    expect(offlineKind(true, null)).toBe("online");
    expect(offlineKind(true, false)).toBe("online");
  });
  it("promises typing only when the server really answers", () => {
    expect(offlineKind(false, true)).toBe("typingWorks");
    expect(offlineKind(false, false)).toBe("nothingWorks");
    expect(offlineKind(false, null)).toBe("nothingWorks");
  });
});
