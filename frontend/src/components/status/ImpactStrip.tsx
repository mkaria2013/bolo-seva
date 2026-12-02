import { useEffect, useState } from "react";

import { useI18n } from "@/i18n";
import { cx } from "@/lib/cx";

/** GET /api/stats (backend app/api/stats.py): totals only, nothing about a person. */
export interface ImpactStats {
  since: string | null;
  forms_completed: number;
  by_form: Record<string, number>;
  by_language: Record<string, number>;
  median_minutes: number | null;
  median_turns: number | null;
  voice_only_percent: number | null;
  scam_warnings: number;
}

/** What the strip shows, as label and value pairs. Kept apart from the markup so it can be tested. */
export function impactFigures(stats: ImpactStats): { key: "forms" | "minutes" | "voice" | "scam"; value: string }[] {
  const out: { key: "forms" | "minutes" | "voice" | "scam"; value: string }[] = [
    { key: "forms", value: String(stats.forms_completed) },
  ];
  if (stats.median_minutes !== null) out.push({ key: "minutes", value: String(stats.median_minutes) });
  if (stats.voice_only_percent !== null) out.push({ key: "voice", value: `${stats.voice_only_percent}%` });
  if (stats.scam_warnings > 0) out.push({ key: "scam", value: String(stats.scam_warnings) });
  return out;
}

/**
 * The impact numbers of this installation (plan item N6): forms finished,
 * the usual time, how many were done by voice alone, scam warnings given.
 *
 * Real counts only. With nothing counted yet the home page shows nothing at
 * all (`always` is for the admin page, which then says so); a number is never
 * invented to fill the space.
 */
export function ImpactStrip({ always = false, className }: { always?: boolean; className?: string }) {
  const { m, digits } = useI18n();
  const [stats, setStats] = useState<ImpactStats | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    fetch("/api/stats", { signal: ctrl.signal })
      .then((r) => (r.ok ? (r.json() as Promise<ImpactStats>) : null))
      .then((data) => {
        if (data && typeof data.forms_completed === "number") setStats(data);
      })
      .catch(() => undefined); // No server (the static demo): show nothing.
    return () => ctrl.abort();
  }, []);

  if (!stats) return null;
  if (stats.forms_completed === 0 && !always) return null;

  return (
    <section aria-label={m.impact.title} className={cx("page-x py-4", className)}>
      <div className="grid gap-3 rounded-2xl border border-line bg-surface p-4 shadow-card sm:p-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="label-caps">{m.impact.title}</h2>
          {stats.since && <span className="text-xs text-ink-3">{m.impact.since.replace("{date}", stats.since)}</span>}
        </div>
        {stats.forms_completed === 0 ? (
          <p className="text-ink-2">{m.impact.none}</p>
        ) : (
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {impactFigures(stats).map((figure) => (
              <div key={figure.key} className="grid gap-0.5">
                <dd className="font-display text-3xl font-bold leading-none">{digits(figure.value)}</dd>
                <dt className="text-sm leading-snug text-ink-2">{m.impact[figure.key]}</dt>
              </div>
            ))}
          </dl>
        )}
        <p className="text-xs text-ink-3">{m.impact.note}</p>
      </div>
    </section>
  );
}
