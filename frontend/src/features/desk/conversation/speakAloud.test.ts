import { describe, expect, it } from "vitest";

import { speaksAloud } from "@/features/desk/conversation/speakAloud";

describe("speaksAloud", () => {
  it("says the read-back, the which-box question and the closing line", () => {
    expect(speaksAloud("summary")).toBe(true);
    expect(speaksAloud("done")).toBe(true);
    expect(speaksAloud(undefined)).toBe(true);
  });
  it("leaves a box's explanation card to its own play button", () => {
    expect(speaksAloud("explain")).toBe(false);
  });
});
