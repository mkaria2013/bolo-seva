import type { FieldDef, PageSize } from "@/lib/contracts";

/**
 * Overlay geometry. The field map gives boxes in PDF points with the origin
 * at the bottom-left of the page. The browser places from the top-left, so
 * the y axis flips:  top = page.height - y - height.
 *
 * Results are percentages of the page, so the overlay scales with the
 * rendered page at any zoom without recomputing anything.
 */

export interface PdfBox { x: number; y: number; w: number; h: number }
export interface PercentRect { left: number; top: number; width: number; height: number }

export function toPercent(box: PdfBox, page: PageSize): PercentRect {
  return {
    left: (box.x / page.width) * 100,
    top: ((page.height - box.y - box.h) / page.height) * 100,
    width: (box.w / page.width) * 100,
    height: (box.h / page.height) * 100,
  };
}

export interface FieldGeometry {
  /** The whole area of the field, for the highlight and the click target. */
  outline: PdfBox;
  /** One box per character cell, for comb fields. */
  cells: PdfBox[];
  /** One box per option code, for tick-box groups. */
  options: Record<string, PdfBox>;
}

const hasXY = (p: { x?: number | null; y?: number | null }): p is { x: number; y: number } =>
  typeof p.x === "number" && typeof p.y === "number";

/**
 * Geometry for one field, or null when the field has no absolute position.
 * Anchor-relative placements need the PDF text layer; the backend resolves
 * those before they reach the browser.
 */
export function fieldGeometry(field: FieldDef): FieldGeometry | null {
  const p = field.placement;
  switch (p.type) {
    case "comb": {
      if (!hasXY(p)) return null;
      const cells = Array.from({ length: p.cells }, (_, i) => ({ x: p.x + i * p.cell_width, y: p.y, w: p.cell_width, h: p.height }));
      return { outline: { x: p.x, y: p.y, w: p.cells * p.cell_width, h: p.height }, cells, options: {} };
    }
    case "line":
      if (!hasXY(p)) return null;
      return { outline: { x: p.x, y: p.y, w: p.width, h: p.height }, cells: [], options: {} };
    case "region":
      if (!hasXY(p)) return null;
      return { outline: { x: p.x, y: p.y, w: p.w, h: p.h }, cells: [], options: {} };
    case "checkbox_group": {
      const entries = Object.entries(p.options);
      if (!entries.length) return null;
      const options: Record<string, PdfBox> = {};
      for (const [code, o] of entries) {
        if (!hasXY(o)) return null;
        options[code] = { x: o.x, y: o.y, w: o.size, h: o.size };
      }
      const boxes = Object.values(options);
      const pad = 4;
      const x0 = Math.min(...boxes.map((b) => b.x)) - pad;
      const y0 = Math.min(...boxes.map((b) => b.y)) - pad;
      const x1 = Math.max(...boxes.map((b) => b.x + b.w)) + pad;
      const y1 = Math.max(...boxes.map((b) => b.y + b.h)) + pad;
      return { outline: { x: x0, y: y0, w: x1 - x0, h: y1 - y0 }, cells: [], options };
    }
    case "acroform":
      return null;
  }
}

/**
 * The characters printed into a box. An ISO date takes the box's layout
 * (render.format, DDMMYYYY by default), the same rule as the server's
 * filler._format_date, so the preview shows what the PDF prints ("17/04/1991").
 */
export function combText(field: FieldDef, value: unknown): string {
  if (value == null || value === "") return "";
  let text = String(value);
  if (field.type === "date" && /^\d{4}-\d{2}-\d{2}$/.test(text)) {
    const [y, m, d] = text.split("-") as [string, string, string];
    text = (field.render.format ?? "DDMMYYYY").toUpperCase().replace("DD", d).replace("MM", m).replace("YYYY", y).replace("YY", y.slice(2));
  }
  if (field.render.case === "upper") text = text.toUpperCase();
  if (field.render.format?.startsWith("segments:")) text = segmented(field.render.format, text);
  return text;
}

/**
 * A name in its sections ("segments:4+10,15+8,24+6": first, middle, last), the
 * same rule as the server's filler._segmented: the prefix and the grey separator
 * cells stay empty. A part longer than its section is cut here only for the
 * preview; the server refuses it.
 */
export function segmented(layout: string, text: string): string {
  const sections = layout.slice(layout.indexOf(":") + 1).split(",").map((p) => p.split("+").map(Number) as [number, number]);
  const words = text.trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return "";
  const parts = sections.length === 2 ? [words[0]!, words.slice(1).join(" ")] : [words[0]!, words.slice(1, -1).join(" "), words.length > 1 ? words[words.length - 1]! : ""];
  const width = Math.max(...sections.map(([s, n]) => s + n));
  const cells = Array<string>(width).fill(" ");
  sections.forEach(([start, size], i) => [...(parts[i] ?? "").slice(0, size)].forEach((ch, j) => (cells[start + j] = ch)));
  return cells.join("").trimEnd();
}

/*
 * Continuation lines (render.wrap_to), the same rule as the server's
 * filler._split_for_boxes, so the preview shows what the PDF will print.
 * The server measures Courier, which is 0.6 of the font size per letter.
 */
const COURIER_EM = 0.6;

/** How many letters a box holds: comb cells, or what fits a line's width (and max_chars). */
export function boxRoom(field: FieldDef): number {
  const p = field.placement;
  if (p.type === "comb") return field.max_chars ? Math.min(p.cells, field.max_chars) : p.cells;
  if (p.type === "line" && field.render.font === "mono") {
    const fit = Math.floor(p.width / (field.render.size * COURIER_EM) + 1e-9);
    return field.max_chars ? Math.min(fit, field.max_chars) : fit;
  }
  return field.max_chars ?? Number.POSITIVE_INFINITY;
}

/** Share a text across boxes: split at a space where possible, inside a word only when one word is too long. */
export function splitForBoxes(text: string, chain: FieldDef[]): string[] {
  const parts: string[] = [];
  let rest = text;
  chain.forEach((fld, i) => {
    if (!rest) return parts.push("");
    const room = boxRoom(fld);
    if (i === chain.length - 1 || rest.length <= room) {
      parts.push(rest.slice(0, room));
      rest = rest.slice(room);
      return;
    }
    let cut = rest.lastIndexOf(" ", room);
    if (cut <= 0) cut = room;
    parts.push(rest.slice(0, cut).trimEnd());
    rest = rest.slice(cut).trimStart();
  });
  return parts;
}

/**
 * The text each box shows: a long value is shared with its wrap_to boxes, but
 * only when all of it fits. Otherwise it stays whole on its own box, as the
 * server keeps it whole (and its preflight then asks for a shorter answer).
 */
const ONES = ["", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE", "TEN", "ELEVEN", "TWELVE", "THIRTEEN", "FOURTEEN", "FIFTEEN", "SIXTEEN", "SEVENTEEN", "EIGHTEEN", "NINETEEN"];
const TENS = ["", "", "TWENTY", "THIRTY", "FORTY", "FIFTY", "SIXTY", "SEVENTY", "EIGHTY", "NINETY"];
const belowHundred = (n: number): string => (n < 20 ? ONES[n]! : TENS[Math.floor(n / 10)]! + (n % 10 ? ` ${ONES[n % 10]}` : ""));
const wordsOf = (n: number): string => {
  const parts: string[] = [];
  let rest = n;
  for (const [size, name] of [[1e7, "CRORE"], [1e5, "LAKH"], [1e3, "THOUSAND"], [100, "HUNDRED"]] as const) {
    const count = Math.floor(rest / size);
    rest %= size;
    if (count) parts.push(`${count >= 100 ? wordsOf(count) : belowHundred(count)} ${name}`);
  }
  if (rest) parts.push(belowHundred(rest));
  return parts.join(" ");
};

/** 150000 -> "RUPEES ONE LAKH FIFTY THOUSAND ONLY", the same words as the server's filler.rupees_in_words. */
export function rupeesInWords(amount: number): string {
  return amount <= 0 ? "RUPEES ZERO ONLY" : `RUPEES ${wordsOf(amount)} ONLY`;
}

/**
 * Boxes that repeat another answer (render.format "copy_of:<id>" or "words_of:<id>"),
 * as the server's filler.apply_derived: the preview shows what the PDF prints.
 */
export function withDerived(fields: FieldDef[], values: Record<string, unknown>): Record<string, unknown> {
  const out = { ...values };
  for (const f of fields) {
    const [kind, source] = (f.render.format ?? "").split(":");
    if ((kind !== "copy_of" && kind !== "words_of") || !source) continue;
    const raw = out[source];
    if (raw == null || raw === "") continue;
    if (kind === "copy_of") out[f.id] = raw;
    else if (/^\d+$/.test(String(raw))) out[f.id] = rupeesInWords(Number(raw));
  }
  return out;
}

/** Where the format names another box: a derived box follows that box's status. */
export const derivedSource = (f: FieldDef): string | null => {
  const [kind, source] = (f.render.format ?? "").split(":");
  return (kind === "copy_of" || kind === "words_of") && source ? source : null;
};

export function displayTexts(fields: FieldDef[], given: Record<string, unknown>): Record<string, string> {
  const byId = new Map(fields.map((f) => [f.id, f]));
  const values = withDerived(fields, given);
  const out: Record<string, string> = {};
  for (const f of fields) {
    const text = combText(f, values[f.id]);
    if (text) out[f.id] = text;
  }
  for (const f of fields) {
    const text = out[f.id];
    if (!text || !f.render.wrap_to?.length) continue;
    const chain = [f, ...f.render.wrap_to.map((id) => byId.get(id)).filter((x): x is FieldDef => !!x)];
    const parts = splitForBoxes(text, chain);
    if (parts.join("").replace(/ /g, "") !== text.replace(/ /g, "")) continue;
    chain.forEach((c, i) => {
      if (parts[i]) out[c.id] = parts[i]!;
      else delete out[c.id];
    });
  }
  return out;
}
