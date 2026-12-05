import { useEffect, useRef, useState, type ChangeEvent } from "react";

import { Link } from "@/app/router";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { Pill } from "@/components/ui/Pill";
import {
  draftsFrom, editDraft, emptyMeta, listStudioUploads, promoteBody, promoteUpload, STUDIO_TYPES, studioErrorKey, studioProblems, suggestPackId,
  type FieldDraft, type PackMeta, type PromoteSummary, type StudioUpload, type Words,
} from "@/features/admin/studio";
import { PdfPage } from "@/features/desk/FormViewer";
import { boxTone, checkFile, deskTarget, isLocked, type BoxTone } from "@/features/desk/upload";
import { useI18n } from "@/i18n";
import { api, ApiError } from "@/lib/api";
import type { UploadDetail } from "@/lib/contracts";
import { cx } from "@/lib/cx";
import { toPercent } from "@/lib/overlay";

/** The same box colours as the helper's review screen (ReviewMap): green = asked, grey = blank, amber = off. */
const ZONE: Record<BoxTone, string> = {
  ask: "bg-ok/15 shadow-[inset_0_0_0_.35cqw_rgb(var(--c-ok))]",
  locked: "bg-ink-3/25 shadow-[inset_0_0_0_.25cqw_rgb(var(--c-ink-3))]",
  blank: "bg-ink-3/15 shadow-[inset_0_0_0_.25cqw_rgb(var(--c-ink-3)/.7)]",
  unsure: "bg-warn/15 outline-dashed outline-[.35cqw] outline-warn -outline-offset-[.35cqw]",
};

const INPUT = "min-h-11 w-full rounded-xl border-2 border-line bg-bg px-3 text-base font-normal text-ink outline-none focus:border-ink";
const LABEL = "grid gap-1 text-sm font-semibold text-ink-2";
const LANGS = ["en", "gu", "hi"] as const;

/**
 * Form Studio (plan item N5), a curator's tool on the admin page. Pick an
 * upload that is still in the server's memory (or upload a PDF), look at the
 * page with its boxes, give every box an id and a name in three languages,
 * try it at the desk, and save it as a form pack on the server.
 *
 * The saved pack is not a checked pack: the server marks it and every field
 * "verified: false", and this screen says so before and after the save.
 */
export default function FormStudio() {
  const { m, fmt } = useI18n();
  const s = m.studio;
  const [token, setToken] = useState("");
  const [uploads, setUploads] = useState<StudioUpload[] | null>(null);
  const [tokenRequired, setTokenRequired] = useState(false);
  const [listError, setListError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);
  const [detail, setDetail] = useState<UploadDetail | null>(null);
  const [drafts, setDrafts] = useState<FieldDraft[]>([]);
  const [meta, setMeta] = useState<PackMeta>(emptyMeta);
  const [open, setOpen] = useState<string | null>(null);
  const [pdfFailed, setPdfFailed] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saved, setSaved] = useState<PromoteSummary | null>(null);
  const rows = useRef<Record<string, HTMLLIElement | null>>({});

  const message = (err: unknown): string => {
    const lead = s.errors[studioErrorKey(err)];
    // The server's own sentence helps a curator ("fieldmap.json: ..."); it never holds a customer's value.
    return err instanceof ApiError && err.status !== 0 && err.status !== 403 && err.message ? `${lead} ${err.message}` : lead;
  };

  const refresh = async () => {
    setBusy(true);
    setListError(null);
    try {
      const res = await listStudioUploads(token);
      setUploads(res.uploads);
      setTokenRequired(res.token_required);
    } catch (err) {
      setUploads(null);
      setListError(message(err));
    } finally {
      setBusy(false);
    }
  };

  /** Open one upload: its boxes (for the page) and its form (labels, which boxes are required). */
  const openUpload = async (uploadId: string) => {
    setBusy(true);
    setListError(null);
    setSaved(null);
    setSaveError(null);
    setPdfFailed(false);
    try {
      const d = await api.getUpload(uploadId);
      const form = await api.form(d.form_id).catch(() => null);
      setPicked(uploadId);
      setDetail(d);
      setDrafts(draftsFrom(d, form));
      setOpen(null);
    } catch (err) {
      setListError(message(err));
    } finally {
      setBusy(false);
    }
  };

  const fromFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (checkFile(file)) {
      setListError(s.errors.notPdf);
      return;
    }
    setBusy(true);
    setListError(null);
    try {
      const res = await api.uploadForm(file);
      if (res.matched_pack || !res.upload_id) {
        setListError(fmt(s.alreadyPack, { id: res.matched_pack ?? res.form_id }));
        return;
      }
      await openUpload(res.upload_id);
      void refresh();
    } catch (err) {
      setListError(message(err));
    } finally {
      setBusy(false);
    }
  };

  /** Take a box out of the pack: it is turned off on the upload itself, like on the review screen. */
  const remove = async (id: string) => {
    if (!picked) return;
    setBusy(true);
    try {
      await api.patchUploadFields(picked, [{ id, ask: false }]);
      setDrafts((d) => d.filter((x) => x.id !== id));
      setDetail((d) => (d ? { ...d, fields: d.fields.map((f) => (f.id === id ? { ...f, ask: false } : f)) } : d));
    } catch (err) {
      setSaveError(message(err));
    } finally {
      setBusy(false);
    }
  };

  // The first list, without a token: enough on a development machine.
  useEffect(() => {
    void refresh();
    // Once, when the panel opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const problems = studioProblems(meta, drafts);
  const save = async () => {
    if (!picked || problems.length) return;
    setSaving(true);
    setSaveError(null);
    try {
      setSaved(await promoteUpload(picked, promoteBody(meta, drafts), token));
    } catch (err) {
      setSaveError(message(err));
    } finally {
      setSaving(false);
    }
  };

  const setWords = (key: "title" | "bankName" | "serviceLabel", lang: keyof Words, value: string) =>
    setMeta((x) => ({ ...x, [key]: { ...x[key], [lang]: value }, ...(key === "title" && lang === "en" && (!x.packId || x.packId === suggestPackId(x.title.en)) ? { packId: suggestPackId(value) } : {}) }));

  const pickBox = (id: string) => {
    setOpen(id);
    rows.current[id]?.scrollIntoView({ behavior: "smooth", block: "center" });
  };

  const pages = detail ? [...new Set(detail.fields.map((f) => f.page))].sort((a, b) => a - b) : [];
  const sizeOf = (n: number) => detail?.page_sizes.find((p) => p.page === n) ?? detail?.page_sizes[n - 1] ?? detail?.page_sizes[0];

  return (
    <section className="grid gap-4">
      <div className="border-b-[1.5px] border-ink pb-2">
        <h2 className="text-[clamp(1.375rem,5vw,1.5rem)] font-bold leading-tight">{s.title}</h2>
        <p className="text-sm text-ink-3">{s.note}</p>
      </div>

      {/* Step 1: the token (production), then an upload to work on. */}
      <div className="grid gap-3 rounded-2xl border border-line bg-surface p-4">
        <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto_auto] sm:items-end">
          <label className={LABEL}>
            {s.token}
            <input type="password" value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off" placeholder={s.tokenHint} className={cx(INPUT, "font-mono")} />
          </label>
          <Button icon="restart" onClick={() => void refresh()} disabled={busy}>{s.refresh}</Button>
          <label className={cx("inline-flex min-h-12 cursor-pointer items-center justify-center gap-2 rounded-xl border border-line bg-surface px-5 font-semibold hover:bg-surface-2 focus-within:ring-2 focus-within:ring-now", busy && "pointer-events-none opacity-45")}>
            <Icon name="upload" />
            {s.uploadPdf}
            <input type="file" accept="application/pdf,.pdf" onChange={(e) => void fromFile(e)} className="sr-only" />
          </label>
        </div>
        {tokenRequired && <p className="text-sm text-ink-3">{s.tokenNeeded}</p>}
        {listError && <p role="alert" className="rounded-xl bg-warn-soft p-3 text-warn">{listError}</p>}
        {uploads && uploads.length === 0 && !listError && <p className="rounded-xl border border-dashed border-line p-4 text-ink-3">{s.noUploads}</p>}
        {uploads && uploads.length > 0 && (
          <ul className="grid gap-2 sm:grid-cols-2">
            {uploads.map((u) => (
              <li key={u.upload_id}>
                <button
                  type="button"
                  onClick={() => void openUpload(u.upload_id)}
                  aria-pressed={picked === u.upload_id}
                  className={cx("flex min-h-12 w-full flex-wrap items-center gap-2 rounded-xl border px-3 py-2 text-left hover:bg-surface-2", picked === u.upload_id ? "border-now shadow-card" : "border-line")}
                >
                  <b className="font-mono text-sm">{u.form_id}</b>
                  <span className="text-sm text-ink-3">{fmt(s.uploadLine, { pages: u.pages, boxes: u.fields_to_ask })}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {detail && picked && (
        <>
          {/* Step 2: the page with its boxes, and every asked box with the curator's controls. */}
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] lg:items-start">
            <div className="grid gap-4">
              {pages.map((n) => {
                const size = sizeOf(n);
                if (!size) return null;
                return (
                  <div key={n} className="grid gap-1.5">
                    <span className="label-caps">{fmt(s.page, { n })}</span>
                    <div className="relative w-full overflow-hidden rounded-sm bg-sheet shadow-lift [container-type:inline-size]" style={{ aspectRatio: `${size.width} / ${size.height}` }}>
                      {pdfFailed ? <p className="grid h-full place-items-center p-6 text-center text-sm text-danger">{m.desk.pdfError}</p> : <PdfPage url={api.formPdfUrl(detail.form_id)} page={n} onError={() => setPdfFailed(true)} />}
                      {detail.fields.filter((f) => f.page === n && f.box).map((f) => {
                        const p = toPercent(f.box!, size);
                        const tone = boxTone(f);
                        return (
                          <button
                            key={f.id}
                            type="button"
                            disabled={!f.ask}
                            onClick={() => pickBox(f.id)}
                            aria-pressed={open === f.id}
                            title={f.label}
                            aria-label={f.label}
                            style={{ left: `${p.left}%`, top: `${p.top}%`, width: `${p.width}%`, height: `${p.height}%` }}
                            className={cx("absolute grid place-items-center rounded-[2px] text-ink-2", ZONE[tone], open === f.id && "z-[1] ring-[length:.5cqw] ring-now")}
                          >
                            {isLocked(f) && <Icon name="lock" style={{ width: "min(2.4cqw, 90%)", height: "min(2.4cqw, 90%)" }} />}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="grid gap-3">
              <h3 className="label-caps">{fmt(s.boxes, { n: drafts.length })}</h3>
              <ul className="grid gap-2">
                {drafts.map((d) => (
                  <li key={d.id} ref={(el) => { rows.current[d.id] = el; }} className={cx("grid scroll-mt-24 gap-2 rounded-2xl border bg-surface p-2.5", open === d.id ? "border-now shadow-card" : "border-line")}>
                    <button type="button" onClick={() => setOpen(open === d.id ? null : d.id)} aria-expanded={open === d.id} className="flex min-h-11 flex-wrap items-center gap-2 rounded-xl px-1.5 text-left hover:bg-surface-2">
                      <b className="min-w-0 leading-snug [overflow-wrap:anywhere]">{d.label.en || d.id}</b>
                      <span className="font-mono text-xs text-ink-3">{d.newId}</span>
                      <Pill tone={d.required ? "ok" : "neutral"}>{d.required ? s.required : s.optional}</Pill>
                      {!(d.label.gu.trim() && d.label.hi.trim()) && <Pill tone="warn">{s.needsWords}</Pill>}
                    </button>
                    {open === d.id && (
                      <div className="grid gap-2 px-1.5 pb-1 sm:grid-cols-2">
                        <label className={LABEL}>{s.fieldId}<input value={d.newId} onChange={(e) => setDrafts(editDraft(drafts, d.id, { newId: e.target.value }))} maxLength={60} autoComplete="off" spellCheck={false} className={cx(INPUT, "font-mono")} /></label>
                        <label className={LABEL}>
                          {s.type}
                          <select value={d.type} onChange={(e) => setDrafts(editDraft(drafts, d.id, { type: e.target.value }))} className={INPUT}>
                            {!(STUDIO_TYPES as readonly string[]).includes(d.type) && <option value={d.type}>{d.type}</option>}
                            {STUDIO_TYPES.map((t) => <option key={t} value={t}>{m.upload.reviewScreen.types[t]}</option>)}
                          </select>
                        </label>
                        {LANGS.map((lang) => (
                          <label key={lang} className={LABEL}>
                            {s.labelIn[lang]}
                            <input value={d.label[lang]} onChange={(e) => setDrafts(editDraft(drafts, d.id, { label: { ...d.label, [lang]: e.target.value } }))} maxLength={120} autoComplete="off" lang={lang} className={INPUT} />
                          </label>
                        ))}
                        <label className={LABEL}>{s.section}<input value={d.section} onChange={(e) => setDrafts(editDraft(drafts, d.id, { section: e.target.value }))} maxLength={40} placeholder={s.sectionHint} autoComplete="off" spellCheck={false} className={cx(INPUT, "font-mono")} /></label>
                        <label className={LABEL}>
                          {s.confirm}
                          <select value={d.confirm} onChange={(e) => setDrafts(editDraft(drafts, d.id, { confirm: e.target.value as FieldDraft["confirm"] }))} className={INPUT}>
                            <option value="">{s.confirmAuto}</option>
                            <option value="explicit">{s.confirmExplicit}</option>
                            <option value="implicit">{s.confirmImplicit}</option>
                          </select>
                        </label>
                        <label className="flex min-h-11 items-center gap-2.5 font-semibold">
                          <input type="checkbox" checked={d.required} onChange={(e) => setDrafts(editDraft(drafts, d.id, { required: e.target.checked }))} className="h-5 w-5" />
                          {s.requiredToggle}
                        </label>
                        <Button size="sm" icon="x" disabled={busy || drafts.length <= 1} onClick={() => void remove(d.id)} className="w-fit self-center">{s.remove}</Button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          </div>

          {/* Step 3: what the pack is called and where the form came from. */}
          <div className="grid gap-3 rounded-2xl border border-line bg-surface p-4">
            <h3 className="label-caps">{s.pack}</h3>
            <div className="grid gap-3 sm:grid-cols-3">
              {LANGS.map((lang) => <label key={lang} className={LABEL}>{s.packTitle} · {lang}<input value={meta.title[lang]} onChange={(e) => setWords("title", lang, e.target.value)} lang={lang} className={INPUT} /></label>)}
              {LANGS.map((lang) => <label key={lang} className={LABEL}>{s.bankName} · {lang}<input value={meta.bankName[lang]} onChange={(e) => setWords("bankName", lang, e.target.value)} lang={lang} className={INPUT} /></label>)}
              {LANGS.map((lang) => <label key={lang} className={LABEL}>{s.serviceLabel} · {lang}<input value={meta.serviceLabel[lang]} onChange={(e) => setWords("serviceLabel", lang, e.target.value)} lang={lang} className={INPUT} /></label>)}
              <label className={LABEL}>{s.packId}<input value={meta.packId} onChange={(e) => setMeta({ ...meta, packId: e.target.value })} maxLength={41} placeholder="bank_form_name" autoComplete="off" spellCheck={false} className={cx(INPUT, "font-mono")} /></label>
              <label className={LABEL}>{s.bankCode}<input value={meta.bankCode} onChange={(e) => setMeta({ ...meta, bankCode: e.target.value.toUpperCase() })} maxLength={4} placeholder="BARB" autoComplete="off" spellCheck={false} className={cx(INPUT, "font-mono")} /></label>
              <span className="max-sm:hidden" />
              <label className={LABEL}>{s.officialPage}<input type="url" value={meta.officialPage} onChange={(e) => setMeta({ ...meta, officialPage: e.target.value })} placeholder="https://" className={INPUT} /></label>
              <label className={cx(LABEL, "sm:col-span-2")}>{s.pdfUrl}<input type="url" value={meta.pdfUrl} onChange={(e) => setMeta({ ...meta, pdfUrl: e.target.value })} placeholder="https://" className={INPUT} /></label>
            </div>

            <p className="flex gap-2 rounded-xl bg-warn-soft p-3 text-sm text-warn"><Icon name="info" size={18} className="mt-0.5 shrink-0" /><span className="min-w-0">{s.unverifiedNote}</span></p>
            {problems.length > 0 && (
              <ul className="grid gap-1 text-sm text-ink-2">
                {problems.map((p) => <li key={p} className="flex gap-2"><Icon name="x" size={16} className="mt-0.5 shrink-0 text-danger" />{s.problems[p]}</li>)}
              </ul>
            )}
            {saveError && <p role="alert" className="rounded-xl border border-danger bg-danger-soft p-3 font-semibold text-danger [overflow-wrap:anywhere]">{saveError}</p>}
            {saved && (
              <div role="status" className="grid gap-1 rounded-xl border border-ok bg-ok-soft p-3 text-ok">
                <b>{fmt(s.saved, { id: saved.form_id })}</b>
                <span className="text-sm">{fmt(s.savedDetail, { dir: saved.directory, fields: saved.fields, required: saved.required.length, optional: saved.optional.length })}</span>
                <Link to={deskTarget(saved.form_id)} className="w-fit font-semibold underline underline-offset-4">{s.openSaved}</Link>
              </div>
            )}
            <div className="flex flex-wrap gap-2">
              <Link to={deskTarget(detail.form_id)} className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl border border-line bg-surface px-5 font-semibold hover:bg-surface-2">
                <Icon name="mic" />
                {s.tryIt}
              </Link>
              <Button variant="primary" icon="download" disabled={saving || problems.length > 0 || Boolean(saved)} onClick={() => void save()}>{saving ? s.saving : s.save}</Button>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
