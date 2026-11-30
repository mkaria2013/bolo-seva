import { describe, expect, it } from "vitest";

import type { FieldDef, Render } from "@/lib/contracts";
import { boxRoom, combText, displayTexts, fieldGeometry, toPercent } from "@/lib/overlay";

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

describe("continuation lines, the same rule as the server's filler", () => {
  const line = (id: string, extra: Partial<FieldDef> = {}) =>
    ({ id, page: 2, type: "text", label: { gu: id, en: id, hi: id }, verified: false,
       placement: { type: "line", x: 348.3, y: 537.6, dx: 0, dy: 0, width: 200, height: 14 },
       render: { font: "mono", size: 10, align: "left", case: "upper", wrap_to: [], leave_blank: false }, ...extra }) as unknown as FieldDef;
  const l1 = line("address_line_1", { max_chars: 48 } as Partial<FieldDef>);
  (l1.render as { wrap_to: string[] }).wrap_to = ["address_line_2", "address_line_3"];
  const fields = [l1, line("address_line_2"), line("address_line_3")];

  it("holds 33 letters on 200 pt of 10 pt Courier, not max_chars (48)", () => {
    expect(boxRoom(l1)).toBe(33);
  });
  it("splits a long address at a space, exactly like the server did", () => {
    // Server output for this made-up address (backend test_a_long_address_continues_on_the_next_lines_at_a_space).
    expect(displayTexts(fields, { address_line_1: "PLOT 14 SARDAR PATEL NAGAR NEAR RAM MANDIR ROAD" })).toEqual({
      address_line_1: "PLOT 14 SARDAR PATEL NAGAR NEAR",
      address_line_2: "RAM MANDIR ROAD",
    });
  });
  it("keeps a too-long value whole instead of cutting it", () => {
    expect(displayTexts(fields, { address_line_1: "X".repeat(120) })).toEqual({ address_line_1: "X".repeat(120) });
  });
  it("leaves a short value on its own line", () => {
    expect(displayTexts(fields, { address_line_1: "12 gandhi road" })).toEqual({ address_line_1: "12 GANDHI ROAD" });
  });
});

describe("combText dates", () => {
  const base = { id: "d", page: 1, type: "date", label: { en: "Date" }, placement: { type: "comb", x: 0, y: 0, cells: 10, cell_width: 10, height: 10 }, render: {} } as unknown as FieldDef;
  it("uses the box's layout, like the server", () => {
    expect(combText({ ...base, render: { format: "DD/MM/YYYY" } } as unknown as FieldDef, "1991-04-17")).toBe("17/04/1991");
    expect(combText(base, "1991-04-17")).toBe("17041991");
  });
});

describe("name sections", () => {
  it("puts first, middle and last in their sections, like the server", async () => {
    const { segmented } = await import("@/lib/overlay");
    const t = segmented("segments:4+10,15+8,24+6", "RAMESH KUMAR PATEL");
    expect(t.slice(4, 10)).toBe("RAMESH");
    expect(t.slice(15, 20)).toBe("KUMAR");
    expect(t.slice(24, 29)).toBe("PATEL");
    expect(t[14]).toBe(" ");
  });
});

describe("amounts in words, the same as the server", () => {
  it("matches filler.rupees_in_words", async () => {
    const { rupeesInWords } = await import("@/lib/overlay");
    // Taken from the server's output for the same amounts.
    expect(rupeesInWords(25000)).toBe("RUPEES TWENTY FIVE THOUSAND ONLY");
    expect(rupeesInWords(150000)).toBe("RUPEES ONE LAKH FIFTY THOUSAND ONLY");
    expect(rupeesInWords(105)).toBe("RUPEES ONE HUNDRED FIVE ONLY");
    expect(rupeesInWords(1234567)).toBe("RUPEES TWELVE LAKH THIRTY FOUR THOUSAND FIVE HUNDRED SIXTY SEVEN ONLY");
    expect(rupeesInWords(99999999)).toBe("RUPEES NINE CRORE NINETY NINE LAKH NINETY NINE THOUSAND NINE HUNDRED NINETY NINE ONLY");
    expect(rupeesInWords(120000000)).toBe("RUPEES TWELVE CRORE ONLY");
  });
});
