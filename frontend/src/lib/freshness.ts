/**
 * Staleness for bundled data (work order C5.2). A form pack or a product fact
 * carries the date it was taken; older than this, the UI shows an amber badge
 * so the helper checks it against the bank's current page.
 */
export const STALE_AFTER_DAYS = 30;

const DAY_MS = 24 * 60 * 60 * 1000;

/** Whole days from an ISO date (YYYY-MM-DD or a full timestamp) to `today`. NaN if the date is invalid. */
export function ageInDays(iso: string, today: Date = new Date()): number {
  const then = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  if (Number.isNaN(then.getTime())) return Number.NaN;
  const start = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  const from = new Date(then.getFullYear(), then.getMonth(), then.getDate());
  return Math.round((start.getTime() - from.getTime()) / DAY_MS);
}

/** True when the date is older than the limit. An unknown or invalid date counts as stale: say so rather than trust it. */
export function isStale(iso: string | null | undefined, today: Date = new Date(), limit = STALE_AFTER_DAYS): boolean {
  if (!iso) return true;
  const age = ageInDays(iso, today);
  return Number.isNaN(age) || age > limit;
}
