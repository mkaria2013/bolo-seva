/**
 * The home page reads like a bank form: each section is a lettered "Part".
 * One list keeps the nav, the section headers and the numbering in step.
 */
export const PARTS = [
  { id: "problem", letter: "A", nav: "problem" },
  { id: "story", letter: "B", nav: "how" },
  { id: "desk", letter: "C", nav: "desk" },
  { id: "safety", letter: "D", nav: "safety" },
  { id: "who", letter: "E", nav: null },
  { id: "forms", letter: "F", nav: "forms" },
  { id: "about", letter: "G", nav: "about" },
] as const;

export type PartId = (typeof PARTS)[number]["id"];

/** Letter, position (1-based) and total for a section's header. */
export function part(id: PartId) {
  const index = PARTS.findIndex((p) => p.id === id);
  return { part: PARTS[index]?.letter ?? "", index: index + 1, total: PARTS.length };
}
