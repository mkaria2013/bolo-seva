import type { CardKind } from "@/features/desk/conversation/script";

/**
 * Whether a live reply is said aloud. Every reply is the agent talking, also the
 * read-back, "which box?" and the closing line, which come with the details panel.
 * Only a box's explanation card is not: it has its own play button. Before, a reply
 * with any panel was silent, so the whole read-back was (test of 10 December 2026).
 */
export function speaksAloud(card: CardKind | undefined): boolean {
  return card !== "explain";
}
