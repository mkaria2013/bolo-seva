import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { Pill } from "@/components/ui/Pill";
import { PdfPage } from "@/features/desk/FormViewer";
import { boxTone, changedFields, editField, isLocked, isUnsure, reasonKey, reviewErrorKey, toggleAsk, UPLOAD_TYPES, uploadErrorKey, type BoxTone } from "@/features/desk/upload";
import { useI18n } from "@/i18n";
import { api } from "@/lib/api";
import type { UploadDetail, UploadField, UploadResult } from "@/lib/contracts";
import { cx } from "@/lib/cx";
import { toPercent } from "@/lib/overlay";

/** Box colours on the page. Each tone also differs by its border, never by colour alone. */
const ZONE: Record<BoxTone, string> = {
  ask: "bg-ok/15 shadow-[inset_0_0_0_.35cqw_rgb(var(--c-ok))]",
  locked: "bg-ink-3/25 shadow-[inset_0_0_0_.25cqw_rgb(var(--c-ink-3))]",
  blank: "bg-ink-3/15 shadow-[inset_0_0_0_.25cqw_rgb(var(--c-ink-3)/.7)]",
  unsure: "bg-warn/15 outline-dashed outline-[.35cqw] outline-warn -outline-offset-[.35cqw]",
};
const SWATCH: Record<BoxTone, string> = {
  ask: "bg-ok/25 shadow-[inset_0_0_0_2px_rgb(var(--c-ok))]",
  locked: "bg-ink-3/25 shadow-[inset_0_0_0_2px_rgb(var(--c-ink-3))]",
  blank: "bg-ink-3/15 shadow-[inset_0_0_0_2px_rgb(var(--c-ink-3)/.7)]",
  unsure: "bg-warn/15 outline-dashed outline-2 outline-warn -outline-offset-2",
};

/**
 * The optional review of an uploaded form (plan item N12.6): every page with
 * its boxes coloured (green = will ask, grey = left blank, amber = off and not
 * sure), and the same boxes as a list, which is what a 360 px phone uses.
 * Tap a box or its row to turn it on or off, rename it, or change the kind of
 * answer. Signature, bank-only and secret boxes are locked. Changes are saved
 * with one PATCH that carries only what changed; a failure stays on screen.
 */
export default function ReviewMap({
  uploadId,
  onBack,
  onStart,
  onSaved,
}: {
  uploadId: string;
  onBack: () => void;
  /** Open the desk on this form id. */
  onStart: (formId: string) => void;
  /** The server's new summary after a save, for the result card. */
  onSaved?: (result: UploadResult) => void;
}) {
  const { m, fmt, digits } = useI18n();
  const u = m.upload;
  const r = u.reviewScreen;
  const [detail, setDetail] = useState<UploadDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  // `saved` is what the server has; `fields` is what the screen shows.
  const [saved, setSaved] = useState<UploadField[]>([]);
  const [fields, setFields] = useState<UploadField[]>([]);
  const [picked, setPicked] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [justSaved, setJustSaved] = useState(false);
  const [pdfFailed, setPdfFailed] = useState(false);
  const rows = useRef<Record<string, HTMLLIElement | null>>({});
  const formId = useRef<string | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    setLoadError(null);
    api
      .getUpload(uploadId, ctrl.signal)
      .then((d) => {
        formId.current = d.form_id;
        setDetail(d);
        setSaved(d.fields);
        setFields(d.fields);
      })
      .catch((err: unknown) => {
        if (!ctrl.signal.aborted) setLoadError(u.errors[uploadErrorKey(err)]);
      });
    return () => ctrl.abort();
    // Load once per upload (and again on "Try again"); a language change must not reload.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [uploadId, attempt]);

  const changes = changedFields(saved, fields);
  const dirty = changes.length > 0;

  const change = (next: UploadField[]) => {
    setFields(next);
    setJustSaved(false);
  };

  /** Send only what changed. True when the server has everything on screen. */
  const save = async (): Promise<boolean> => {
    if (!dirty) return true;
    setSaving(true);
    setSaveError(null);
    try {
      const res = await api.patchUploadFields(uploadId, changes);
      if (res.form_id) formId.current = res.form_id;
      setSaved(fields);
      setJustSaved(true);
      onSaved?.(res);
      return true;
    } catch (err) {
      setSaveError(u.errors[reviewErrorKey(err)]);
      return false;
    } finally {
      setSaving(false);
    }
  };

  /** A box tapped on the page: open its row, and bring the row into view. */
  const pickFromPage = (id: string) => {
    setPicked(id);
    rows.current[id]?.scrollIntoView({ behavior: "smooth", block: "center" });
  };

  if (loadError) {
    return (
      <main className="page-x grid max-w-3xl gap-4 py-8">
        <p role="alert" className="flex items-start gap-2 rounded-2xl border border-danger bg-danger-soft p-4 text-[1.05rem] font-semibold leading-snug text-danger">
          <Icon name="info" size={20} className="mt-0.5 shrink-0" />
          <span className="min-w-0">{loadError}</span>
        </p>
        <div className="grid gap-2 sm:grid-cols-2">
          <Button variant="primary" size="lg" icon="restart" onClick={() => setAttempt((n) => n + 1)}>{m.common.retry}</Button>
          <Button size="lg" icon="arrowLeft" onClick={onBack}>{r.back}</Button>
        </div>
      </main>
    );
  }
  if (!detail) return <p className="page-x py-10 text-ink-3" role="status">{r.loading}</p>;

  const pages = [...new Set(fields.map((f) => f.page))].sort((a, b) => a - b);
  const sizeOf = (n: number) => detail.page_sizes.find((p) => p.page === n) ?? detail.page_sizes[n - 1] ?? detail.page_sizes[0];
  const pdfUrl = api.formPdfUrl(detail.form_id);
  const legend: [BoxTone, string][] = [["ask", r.willAsk], ["blank", r.leftBlank], ["unsure", r.notSure]];

  return (
    <main className="page-x grid grid-cols-1 gap-4 pb-28 pt-5 sm:pt-8">
      <div className="grid gap-2">
        <button type="button" onClick={() => void save().then((ok) => ok && onBack())} disabled={saving} className="inline-flex min-h-11 w-fit items-center gap-2 font-semibold underline decoration-ink/30 underline-offset-4">
          <Icon name="arrowLeft" size={18} />
          {r.back}
        </button>
        <h1 className="font-display text-[clamp(1.5rem,6vw,1.875rem)] font-bold leading-tight">{r.title}</h1>
        <p className="text-ink-2">{r.lede}</p>
        <ul className="flex flex-wrap gap-x-5 gap-y-1.5 text-sm text-ink-2">
          {legend.map(([tone, text]) => (
            <li key={tone} className="inline-flex items-center gap-1.5"><i className={cx("h-4 w-4 rounded-sm", SWATCH[tone])} />{text}</li>
          ))}
          <li className="inline-flex items-center gap-1.5"><Icon name="lock" size={16} />{r.locked}</li>
        </ul>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)] lg:items-start">
        {/* The pages, with every box that has a place on them. */}
        <div className="grid gap-4">
          {pages.map((n) => {
            const size = sizeOf(n);
            if (!size) return null;
            return (
              <div key={n} className="grid gap-1.5">
                <span className="label-caps">{fmt(r.page, { n })}</span>
                <div className="relative w-full overflow-hidden rounded-sm bg-sheet shadow-lift [container-type:inline-size]" style={{ aspectRatio: `${size.width} / ${size.height}` }}>
                  {pdfFailed ? (
                    <p className="grid h-full place-items-center p-6 text-center text-sm text-danger">{m.desk.pdfError}</p>
                  ) : (
                    <PdfPage url={pdfUrl} page={n} onError={() => setPdfFailed(true)} />
                  )}
                  {fields.filter((f) => f.page === n && f.box).map((f) => {
                    const p = toPercent(f.box!, size);
                    const tone = boxTone(f);
                    return (
                      <button
                        key={f.id}
                        type="button"
                        onClick={() => pickFromPage(f.id)}
                        aria-label={`${f.label}: ${toneText(tone, r)}`}
                        aria-pressed={picked === f.id}
                        title={f.label}
                        style={{ left: `${p.left}%`, top: `${p.top}%`, width: `${p.width}%`, height: `${p.height}%` }}
                        className={cx("absolute grid place-items-center rounded-[2px] text-ink-2", ZONE[tone], picked === f.id && "z-[1] ring-[length:.5cqw] ring-now")}
                      >
                        {tone === "locked" && <Icon name="lock" style={{ width: "min(2.4cqw, 90%)", height: "min(2.4cqw, 90%)" }} />}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>

        {/* The same boxes as a list: the way to work on a phone. */}
        <section aria-label={r.list} className="grid gap-3 lg:sticky lg:top-20 lg:max-h-[calc(100dvh-13rem)] lg:overflow-y-auto lg:pr-1">
          <h2 className="label-caps">{r.list} · {digits(fields.length)}</h2>
          {pages.map((n) => (
            <div key={n} className="grid gap-2">
              {pages.length > 1 && <span className="text-sm font-semibold text-ink-3">{fmt(r.page, { n })}</span>}
              <ul className="grid gap-2">
                {fields.filter((f) => f.page === n).map((f) => (
                  <Row
                    key={f.id}
                    field={f}
                    open={picked === f.id}
                    rowRef={(el) => (rows.current[f.id] = el)}
                    onOpen={() => setPicked(picked === f.id ? null : f.id)}
                    onToggle={() => change(toggleAsk(fields, f.id))}
                    onEdit={(c) => change(editField(fields, f.id, c))}
                  />
                ))}
              </ul>
            </div>
          ))}
        </section>
      </div>

      {/* Always in reach: what is unsaved, any failure, Save and Start. */}
      <div className="fixed inset-x-0 bottom-0 z-20 border-t border-line bg-surface pb-[env(safe-area-inset-bottom,0px)] shadow-lift">
        <div className="page-x grid gap-2 py-2.5">
          {saveError && (
            <p role="alert" className="flex items-start gap-2 rounded-xl border border-danger bg-danger-soft p-2.5 text-sm font-semibold leading-snug text-danger">
              <Icon name="info" size={18} className="mt-0.5 shrink-0" />
              <span className="min-w-0">{r.saveError} {saveError} {r.keepTrying}</span>
            </p>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <span role="status" className="mr-auto min-w-0 text-sm font-semibold text-ink-2">
              {saving ? r.saving : dirty ? fmt(r.unsaved, { n: changes.length }) : justSaved ? r.saved : r.noChanges}
            </span>
            <Button size="md" icon="check" disabled={!dirty || saving} onClick={() => void save()} className="max-sm:flex-1 max-sm:px-3">{r.save}</Button>
            <Button variant="primary" size="md" icon="mic" disabled={saving} onClick={() => void save().then((ok) => ok && formId.current && onStart(formId.current))} className="max-sm:flex-1 max-sm:px-3">{u.start}</Button>
          </div>
        </div>
      </div>
    </main>
  );
}

type ReviewText = ReturnType<typeof useI18n>["m"]["upload"]["reviewScreen"];
const toneText = (tone: BoxTone, r: ReviewText) => (tone === "ask" ? r.willAsk : tone === "locked" ? r.locked : tone === "unsure" ? r.notSure : r.leftBlank);

/** One box in the list: its name and state, the on/off switch (or a lock), and the editor when open. */
function Row({
  field: f,
  open,
  rowRef,
  onOpen,
  onToggle,
  onEdit,
}: {
  field: UploadField;
  open: boolean;
  rowRef: (el: HTMLLIElement | null) => void;
  onOpen: () => void;
  onToggle: () => void;
  onEdit: (change: { label?: string; type?: string }) => void;
}) {
  const { m } = useI18n();
  const u = m.upload;
  const r = u.reviewScreen;
  const tone = boxTone(f);
  const locked = isLocked(f);
  const knownType = (UPLOAD_TYPES as readonly string[]).includes(f.type ?? "");
  return (
    <li ref={rowRef} className={cx("grid scroll-mt-24 gap-2 rounded-2xl border bg-surface p-2.5", open ? "border-now shadow-card" : "border-line")}>
      <div className="flex items-center gap-2">
        <button type="button" onClick={onOpen} aria-expanded={locked ? undefined : open} aria-label={locked ? undefined : `${r.edit}: ${f.label}`} className="grid min-h-12 min-w-0 flex-1 content-center justify-items-start gap-1 rounded-xl px-1.5 text-left hover:bg-surface-2">
          <b className="max-w-full leading-snug [overflow-wrap:anywhere]">{f.label}</b>
          <span className="flex flex-wrap gap-1.5">
            <Pill tone={tone === "ask" ? "ok" : tone === "unsure" ? "warn" : "neutral"}>
              {locked && <Icon name="lock" size={13} />}
              {toneText(tone, r)}
            </Pill>
            {f.ask && isUnsure(f) && <Pill tone="warn">{r.checkThis}</Pill>}
          </span>
        </button>
        {locked ? (
          <span className="grid h-12 w-12 shrink-0 place-items-center text-ink-3" aria-hidden="true"><Icon name="lock" size={22} /></span>
        ) : (
          <label className="relative grid h-12 w-14 shrink-0 cursor-pointer place-items-center">
            <input type="checkbox" role="switch" checked={f.ask} onChange={onToggle} aria-label={`${r.ask}: ${f.label}`} className="peer sr-only" />
            <span aria-hidden="true" className={cx("flex h-7 w-12 items-center rounded-full p-[3px] transition-colors peer-focus-visible:outline peer-focus-visible:outline-[3px] peer-focus-visible:outline-offset-2 peer-focus-visible:outline-now", f.ask ? "justify-end bg-ok" : "justify-start bg-ink-3/40")}>
              <span className="h-[22px] w-[22px] rounded-full bg-white shadow" />
            </span>
          </label>
        )}
      </div>
      {/* A locked box says why, always; nothing about it can be changed. */}
      {locked && <p className="px-1.5 text-sm text-ink-2">{u.reasons[reasonKey(f.skip_reason)]}</p>}
      {!locked && !f.ask && f.skip_reason && open && <p className="px-1.5 text-sm text-ink-2">{u.reasons[reasonKey(f.skip_reason)]}</p>}
      {open && !locked && (
        <div className="grid gap-2 px-1.5 pb-1 sm:grid-cols-2">
          <label className="grid gap-1 text-sm font-semibold text-ink-2">
            {r.labelField}
            <input
              value={f.label}
              onChange={(e) => onEdit({ label: e.target.value })}
              maxLength={80}
              autoComplete="off"
              className="min-h-12 w-full rounded-xl border-2 border-line bg-bg px-3 text-base font-normal text-ink outline-none focus:border-ink"
            />
          </label>
          <label className="grid gap-1 text-sm font-semibold text-ink-2">
            {r.typeField}
            <select
              value={knownType ? f.type! : ""}
              onChange={(e) => e.target.value && onEdit({ type: e.target.value })}
              className="min-h-12 w-full rounded-xl border-2 border-line bg-bg px-2 text-base font-normal text-ink outline-none focus:border-ink"
            >
              {!knownType && <option value="">{r.typeUnknown}</option>}
              {UPLOAD_TYPES.map((t) => <option key={t} value={t}>{r.types[t]}</option>)}
            </select>
          </label>
        </div>
      )}
    </li>
  );
}
