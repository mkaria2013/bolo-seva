import { describe, expect, it } from "vitest";

import { ageInDays, isStale, STALE_AFTER_DAYS } from "@/lib/freshness";

const today = new Date(2026, 10, 29); // 29 Nov 2026

describe("freshness", () => {
  it("counts whole days", () => {
    expect(ageInDays("2026-11-28", today)).toBe(1);
    expect(ageInDays("2026-11-29", today)).toBe(0);
    expect(ageInDays("2026-10-30", today)).toBe(30);
  });
  it("is fresh up to the limit and stale after it", () => {
    expect(isStale("2026-11-28", today)).toBe(false);
    expect(isStale("2026-10-30", today)).toBe(false);
    expect(isStale("2026-10-29", today)).toBe(true);
    expect(STALE_AFTER_DAYS).toBe(30);
  });
  it("treats a missing or broken date as stale", () => {
    expect(isStale(undefined, today)).toBe(true);
    expect(isStale("not a date", today)).toBe(true);
  });
});
