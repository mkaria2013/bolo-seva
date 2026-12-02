import { describe, expect, it } from "vitest";

import { impactFigures, type ImpactStats } from "./ImpactStrip";

const base: ImpactStats = {
  since: "2026-11-29",
  forms_completed: 12,
  by_form: { bob_aof_individual: 9, uploaded: 3 },
  by_language: { "gu-IN": 11, "en-IN": 1 },
  median_minutes: 4.5,
  median_turns: 31,
  voice_only_percent: 67,
  scam_warnings: 2,
};

describe("impactFigures", () => {
  it("shows the four figures when all are known", () => {
    expect(impactFigures(base)).toEqual([
      { key: "forms", value: "12" },
      { key: "minutes", value: "4.5" },
      { key: "voice", value: "67%" },
      { key: "scam", value: "2" },
    ]);
  });

  it("leaves out a figure that has no value, and never invents one", () => {
    const figures = impactFigures({ ...base, median_minutes: null, voice_only_percent: null, scam_warnings: 0 });
    expect(figures).toEqual([{ key: "forms", value: "12" }]);
  });

  it("keeps a real zero share of voice", () => {
    const figures = impactFigures({ ...base, voice_only_percent: 0 });
    expect(figures.find((f) => f.key === "voice")?.value).toBe("0%");
  });
});
