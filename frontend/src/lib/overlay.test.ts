import { describe, expect, it } from "vitest";

import type { FieldDef, Render } from "@/lib/contracts";
import { combText, fieldGeometry, toPercent } from "@/lib/overlay";

// A4 page and fields copied from backend/app/form_packs/mock_demo_form/fieldmap.json
const A4 = { page: 1, width: 595.28, height: 841.89 };
const render: Render = { font: "mono", size: 11, align: "left", wrap_to: [], leave_blank: false };
const base = { page: 1, verified: true, label: { en: "x" }, render };

const fullName: FieldDef = { ...base, id: "full_name", type: "name", render: { ...render, case: "upper" },
  placement: { type: "comb", x: 200, y: 680, dx: 0, dy: 0, cells: 24, cell_width: 14, height: 18 } };
const dob: FieldDef = { ...base, id: "dob", type: "date",
  placement: { type: "comb", x: 200, y: 625, dx: 0, dy: 0, cells: 8, cell_width: 16, height: 18 } };
const gender: FieldDef = { ...base, id: "gender", type: "enum", placement: { type: "checkbox_group", options: {
  M: { x: 200, y: 573, dx: 0, dy: 0, size: 12 }, F: { x: 290, y: 573, dx: 0, dy: 0, size: 12 } } } };

describe("toPercent", () => {
  it("flips the y axis from bottom-left to top-left", () => {
    const r = toPercent({ x: 0, y: A4.height - 100, w: A4.width, h: 100 }, A4);
    expect(r.top).toBeCloseTo(0);
    expect(r.width).toBeCloseTo(100);
  });

  it("places the full-name comb where the PDF draws it", () => {
    const r = toPercent({ x: 200, y: 680, w: 336, h: 18 }, A4);
    expect(r.left).toBeCloseTo((200 / 595.28) * 100, 5);
    expect(r.top).toBeCloseTo(((841.89 - 680 - 18) / 841.89) * 100, 5);
  });
});

describe("fieldGeometry", () => {
  it("gives one cell per comb character, side by side", () => {
    const g = fieldGeometry(fullName)!;
    expect(g.cells).toHaveLength(24);
    expect(g.cells[1]!.x - g.cells[0]!.x).toBe(14);
    expect(g.outline.w).toBe(24 * 14);
  });

  it("wraps a tick-box group in one outline with every option inside", () => {
    const g = fieldGeometry(gender)!;
    expect(Object.keys(g.options)).toEqual(["M", "F"]);
    expect(g.outline.x).toBeLessThan(200);
    expect(g.outline.x + g.outline.w).toBeGreaterThan(302);
  });

  it("returns null for an anchor placement that the browser cannot resolve", () => {
    const anchored: FieldDef = { ...fullName, placement: { type: "comb", anchor: { text: "Name", occurrence: 1 }, dx: 0, dy: -18, cells: 5, cell_width: 10, height: 10 } };
    expect(fieldGeometry(anchored)).toBeNull();
  });
});

describe("combText", () => {
  it("prints dates as DDMMYYYY and names in capitals", () => {
    expect(combText(dob, "1991-04-17")).toBe("17041991");
    expect(combText(fullName, "Ramesh Patel")).toBe("RAMESH PATEL");
    expect(combText(fullName, null)).toBe("");
  });
});
