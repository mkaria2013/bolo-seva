import { describe, expect, it } from "vitest";

import { LANG_CODE, LANGS, VISIBLE_LANGS } from "@/i18n";
import { en } from "@/i18n/en";
import { mr } from "@/i18n/mr";
import { browserVoiceFor } from "@/lib/speech";

type Tree = string | Tree[] | { [key: string]: Tree };

/** Blocks only the team sees (the admin page and Form Studio). They may stay in English. */
const TEAM_ONLY = new Set(["admin", "studio"]);

const isLeaf = (t: Tree | undefined): t is string => typeof t === "string";
const slots = (text: string): string[] => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]!).sort();

/** Every path of `tree` down to its strings: "desk.deliver.sent", "how.steps.2.title". */
function leaves(tree: Tree | undefined, path = ""): Map<string, string> {
  const out = new Map<string, string>();
  if (tree === undefined) return out;
  if (isLeaf(tree)) return out.set(path, tree);
  const entries: [string, Tree][] = Array.isArray(tree) ? tree.map((v, i) => [String(i), v]) : Object.entries(tree);
  for (const [key, value] of entries) {
    for (const [p, text] of leaves(value, path ? `${path}.${key}` : key)) out.set(p, text);
  }
  return out;
}

const EN = leaves(en as Tree);
const MR = leaves(mr as Tree);

describe("Marathi messages", () => {
  it("has no key that English lacks", () => {
    // A key English does not have is never shown: it is a typo or a deleted message.
    expect([...MR.keys()].filter((path) => !EN.has(path))).toEqual([]);
  });

  it("covers everything a customer or a helper sees", () => {
    // A list is replaced whole by the fallback merge, so a missing item would be a hole, not English.
    const missing = [...EN.entries()]
      .filter(([path, text]) => !TEAM_ONLY.has(path.split(".")[0]!) && text !== "" && !MR.get(path))
      .map(([path]) => path);
    expect(missing).toEqual([]);
  });

  it("leaves the team-only blocks to English", () => {
    expect([...MR.keys()].filter((path) => TEAM_ONLY.has(path.split(".")[0]!))).toEqual([]);
  });

  it("keeps the same {slots} as English in every message", () => {
    const wrong = [...MR.entries()].filter(([path, text]) => slots(text).join() !== slots(EN.get(path) ?? "").join()).map(([path]) => path);
    expect(wrong).toEqual([]);
  });

  it("is written in Marathi, not copied from English", () => {
    // Codes, names and signs are the same in every language ("GitHub", "BS1:…", "₹125 / ₹399 + GST").
    const copied = [...MR.entries()].filter(([path, text]) => text === EN.get(path) && /[a-z]{4,} [a-z]{4,}/.test(text)).map(([path]) => path);
    expect(copied).toEqual([]);
    expect(mr.langName).toBe("मराठी");
  });

  it("never translates what must stay as it is", () => {
    const all = [...MR.values()].join(" ");
    for (const word of ["ओटीपी", "पिन नंबर", "व्हॉट्सॲप", "व्हाट्सअप"]) expect(all).not.toContain(word);
    expect(MR.get("desk.consent")).toContain("OTP");
    expect(MR.get("desk.deliver.whatsapp")).toContain("WhatsApp");
  });
});

describe("Marathi in the language list", () => {
  it("is a language of the app with its own code", () => {
    expect(LANGS).toContain("mr");
    expect(LANG_CODE.mr).toBe("mr-IN");
  });

  it("is hidden from the switch by default, like Hindi", () => {
    // Showing a language to the public is the owner's decision: add "mr" to VISIBLE_LANGS.
    expect(VISIBLE_LANGS).not.toContain("mr");
    expect(VISIBLE_LANGS).not.toContain("hi");
  });
});

describe("the browser voice for Marathi", () => {
  const voice = (lang: string) => ({ lang });

  it("uses a Marathi voice when the device has one", () => {
    const marathi = voice("mr-IN");
    expect(browserVoiceFor("mr-IN", [voice("en-US"), voice("hi-IN"), marathi])).toEqual({ lang: "mr-IN", voice: marathi });
  });

  it("lets a Hindi voice read Marathi when there is no Marathi voice", () => {
    const hindi = voice("hi_IN"); // Android writes the tag with an underscore
    expect(browserVoiceFor("mr-IN", [voice("en-US"), hindi])).toEqual({ lang: "hi-IN", voice: hindi });
  });

  it("leaves the choice to the browser when neither is installed, and for every other language", () => {
    expect(browserVoiceFor("mr-IN", [voice("en-US")])).toEqual({ lang: "mr-IN", voice: null });
    expect(browserVoiceFor("gu-IN", [voice("hi-IN")])).toEqual({ lang: "gu-IN", voice: null });
    expect(browserVoiceFor("hi-IN", [voice("mr-IN")])).toEqual({ lang: "hi-IN", voice: null });
  });
});
