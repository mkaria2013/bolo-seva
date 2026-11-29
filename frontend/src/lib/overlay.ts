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

/** The characters printed into a comb, one per cell. ISO dates print as DDMMYYYY. */
export function combText(field: FieldDef, value: unknown): string {
  if (value == null || value === "") return "";
  let text = String(value);
  if (field.type === "date" && /^\d{4}-\d{2}-\d{2}$/.test(text)) {
    const [y, m, d] = text.split("-");
    text = `${d}${m}${y}`;
  }
  if (field.render.case === "upper") text = text.toUpperCase();
  return text;
}
