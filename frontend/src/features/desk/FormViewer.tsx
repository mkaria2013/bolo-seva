import * as pdfjs from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { api } from "@/lib/api";
import type { FieldDef, FormDetail, PageSize } from "@/lib/contracts";
import { cx } from "@/lib/cx";
import { displayTexts, fieldGeometry, toPercent, type PdfBox, derivedSource } from "@/lib/overlay";
import { boxStatus, type BoxStatus, type ConversationState } from "@/features/desk/conversation/reducer";
import { useI18n } from "@/i18n";

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;

/** One loading task per PDF, shared by its pages, so a 3-page form downloads once. */
const docs = new Map<string, pdfjs.PDFDocumentLoadingTask>();
function loadDoc(url: string) {
  let task = docs.get(url);
  if (!task) {
    task = pdfjs.getDocument(url);
    docs.set(url, task);
    task.promise.catch(() => docs.delete(url)); // a failed load may be retried
  }
  return task;
}

/** Renders one PDF page into a canvas that tracks its container's width. */
export function PdfPage({ url, page, onError }: { url: string; page: number; onError: () => void }) {
  const wrap = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [width, setWidth] = useState(0);
  // Keep the latest handler without re-running the render effect when it changes.
  const onErrorRef = useRef(onError);
  onErrorRef.current = onError;

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(([entry]) => setWidth(Math.round(entry!.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    if (!width || !canvas.current) return;
    let cancelled = false;
    const task = loadDoc(url);
    let render: pdfjs.RenderTask | null = null;
    task.promise
      .then((doc) => doc.getPage(page))
      .then((p) => {
        if (cancelled || !canvas.current) return;
        const base = p.getViewport({ scale: 1 });
        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        const viewport = p.getViewport({ scale: (width / base.width) * dpr });
        const c = canvas.current;
        c.width = viewport.width;
        c.height = viewport.height;
        render = p.render({ canvasContext: c.getContext("2d")!, viewport });
        return render.promise;
      })
      .catch((err: Error) => !cancelled && err.name !== "RenderingCancelledException" && onErrorRef.current());
    return () => {
      cancelled = true;
      render?.cancel();
    };
  }, [url, page, width]);

  return (
    <div ref={wrap} className="absolute inset-0">
      <canvas ref={canvas} className="h-full w-full" aria-hidden="true" />
    </div>
  );
}

const ZONE: Record<BoxStatus, string> = {
  now: "shadow-[0_0_0_.6cqw_rgb(var(--c-now)/.8)] animate-[blink_1.4s_ease-in-out_infinite]",
  ok: "shadow-[0_0_0_.4cqw_rgb(var(--c-ok)/.35)]",
  todo: "shadow-[0_0_0_.4cqw_rgb(var(--c-ok)/.25)]",
  confirm: "shadow-[0_0_0_.6cqw_rgb(var(--c-warn)/.75)]",
  skip: "bg-[repeating-linear-gradient(-45deg,rgb(110_114_124/.16)_0_.6cqw,transparent_.6cqw_1.2cqw)]",
  cond: "outline outline-[.3cqw] outline-dashed outline-[rgb(110_114_124/.7)] outline-offset-[.5cqw]",
  sign: "bg-[rgb(var(--c-ink)/.05)]",
  optional: "outline outline-[.25cqw] outline-dotted outline-[rgb(var(--c-ok)/.6)] outline-offset-[.4cqw]",
};

function Rect({ box, page, className, children, onClick, label, fieldId }: { box: PdfBox; page: PageSize; className?: string; children?: ReactNode; onClick?: () => void; label?: string; fieldId?: string }) {
  const r = toPercent(box, page);
  const style = { left: `${r.left}%`, top: `${r.top}%`, width: `${r.width}%`, height: `${r.height}%` };
  if (onClick) {
    return (
      <button type="button" data-field={fieldId} onClick={onClick} aria-label={label} title={label} style={style} className={cx("absolute rounded-[2px] transition-colors hover:bg-now/10", className)}>
        {children}
      </button>
    );
  }
  return <div style={style} className={cx("absolute", className)}>{children}</div>;
}

/** The values printed on the page: one character per comb cell, an X in the chosen tick box. */
function FieldOverlay({
  field,
  page,
  conv,
  text,
  status,
  animate,
  picked,
  onPick,
}: {
  field: FieldDef;
  page: PageSize;
  conv: ConversationState;
  text: string;
  status: BoxStatus;
  animate: boolean;
  picked: boolean;
  onPick: (id: string) => void;
}) {
  const { pick } = useI18n();
  const g = fieldGeometry(field);
  if (!g) return null;
  const value = conv.pending?.field === field.id ? undefined : conv.values[field.id];
  const p = field.placement;
  // A line or region box: the text on one line, left-aligned, in the form's font size.
  const lineText = (p.type === "line" || p.type === "region") && text;
  return (
    <>
      {g.cells.map((cell, i) =>
        text[i] && text[i] !== " " ? (
          <Rect key={i} box={cell} page={page} className="grid place-items-center font-mono text-[2cqw] font-semibold text-pen">
            <span className={animate ? "ink-in" : undefined} style={animate ? { animationDelay: `${i * 90}ms` } : undefined}>
              {text[i]}
            </span>
          </Rect>
        ) : null,
      )}
      {Object.entries(g.options).map(([code, box]) =>
        value === code ? (
          <Rect key={code} box={box} page={page} className="grid place-items-center font-sans text-[2cqw] font-bold text-pen">
            <span className={animate ? "ink-in" : undefined}>X</span>
          </Rect>
        ) : null,
      )}
      {lineText && (
        <Rect box={g.outline} page={page} className="flex items-center overflow-hidden whitespace-nowrap pl-[.2cqw] font-mono font-semibold leading-none text-pen">
          <span className={animate ? "ink-in" : undefined} style={{ fontSize: `${(field.render.size / page.width) * 100}cqw` }}>
            {lineText}
          </span>
        </Rect>
      )}
      <Rect box={g.outline} page={page} fieldId={field.id} onClick={() => onPick(field.id)} label={pick(field.label)} className={cx(ZONE[status], picked && "outline outline-[.45cqw] outline-now outline-offset-[.4cqw]")} />
    </>
  );
}

/** The bank's real PDF from the backend, with the conversation's values drawn on top. Every page with a field is shown. */
export function FormViewer({ form, conv, zoom, picked, onPick, active = true }: { form: FormDetail; conv: ConversationState; zoom: number; picked: string | null; onPick: (id: string) => void; active?: boolean }) {
  const { m, digits } = useI18n();
  const [failed, setFailed] = useState(false);
  const pages = [...new Set(form.fields.map((f) => f.page))].sort((x, y) => x - y);
  // A value waiting for its "yes" in the helper's fix (demo) is not drawn yet.
  const shown = conv.pending ? { ...conv.values, [conv.pending.field]: undefined } : conv.values;
  const texts = displayTexts(form.fields, shown);
  // Continuation lines and derived boxes (the slip's amount in words) take their source's status.
  const parentOf = new Map([
    ...form.fields.flatMap((f) => (f.render.wrap_to ?? []).map((c) => [c, f.id] as const)),
    ...form.fields.flatMap((f) => (derivedSource(f) ? [[f.id, derivedSource(f)!] as const] : [])),
  ]);
  const statusOf = (id: string) => boxStatus(conv, parentOf.get(id) ?? id, form);
  const refs = useRef<Record<number, HTMLDivElement | null>>({});
  const root = useRef<HTMLDivElement | null>(null);

  // Keep the box being filled (or the one the helper tapped) in view.
  const focus = picked ?? conv.current;
  const focusPage = form.fields.find((f) => f.id === focus)?.page;
  useEffect(() => {
    // A hidden pane (the chat is showing on a phone) cannot scroll: wait until it shows.
    if (focus == null || !active) return;
    const centre = (behavior: ScrollBehavior) => {
      // The box itself, centred, so it is in view when zoomed in on a phone too.
      const box = root.current?.querySelector<HTMLElement>(`[data-field="${CSS.escape(focus)}"]`);
      if (box) {
        // Up and down: the box in the middle (its top in view if it is taller than the pane).
        // Sideways: its start in view, a little room for its printed label, so a wide box
        // zoomed in on a phone shows its first letters.
        // One scroll for both directions: two smooth scrolls on one element cancel each other.
        const scroller = root.current?.parentElement;
        if (scroller) {
          const b = box.getBoundingClientRect();
          const v = scroller.getBoundingClientRect();
          scroller.scrollTo({
            top: scroller.scrollTop + b.top - v.top - Math.max(12, (scroller.clientHeight - b.height) / 2),
            left: scroller.scrollLeft + b.left - v.left - 24,
            behavior,
          });
        } else box.scrollIntoView({ behavior, block: "center" });
      } else if (focusPage != null && pages.length > 1) refs.current[focusPage]?.scrollIntoView({ behavior, block: "start" });
    };
    centre("smooth");
    // The phone turned, or the pane changed size (the keyboard, a bar): bring the box back.
    const scroller = root.current?.parentElement;
    if (!scroller) return;
    let last = `${scroller.clientWidth}x${scroller.clientHeight}`;
    let timer = 0;
    const ro = new ResizeObserver(() => {
      const now = `${scroller.clientWidth}x${scroller.clientHeight}`;
      if (now === last) return;
      last = now;
      window.clearTimeout(timer);
      timer = window.setTimeout(() => centre("auto"), 150);
    });
    ro.observe(scroller);
    return () => {
      ro.disconnect();
      window.clearTimeout(timer);
    };
  }, [focus, focusPage, zoom, active]);

  if (pages.length === 0) return null;
  return (
    <div ref={root} className="mx-auto grid gap-4 sm:gap-5" style={{ width: `${zoom * 100}%`, minWidth: "min(280px, 100%)" }}>
      {pages.map((n) => {
        const size = form.page_sizes.find((p) => p.page === n) ?? form.page_sizes[n - 1] ?? form.page_sizes[0];
        if (!size) return null;
        return (
          <div key={n} ref={(el) => (refs.current[n] = el)} className="grid scroll-mt-4 gap-1.5">
            {pages.length > 1 && <span className="label-caps">{m.desk.pageOf.replace("{n}", digits(n)).replace("{total}", digits(form.source.pages))}</span>}
            <div className="relative w-full overflow-hidden rounded-sm bg-sheet shadow-lift [container-type:inline-size]" style={{ aspectRatio: `${size.width} / ${size.height}` }}>
              {failed ? (
                <p className="grid h-full place-items-center p-6 text-center text-sm text-danger">{m.desk.pdfError}</p>
              ) : (
                <PdfPage url={api.formPdfUrl(form.form_id)} page={n} onError={() => setFailed(true)} />
              )}
              {form.fields.filter((f) => f.page === n).map((f) => (
                <FieldOverlay
                  key={f.id}
                  field={f}
                  page={size}
                  conv={conv}
                  text={texts[f.id] ?? ""}
                  status={statusOf(f.id)}
                  animate={conv.justFilled === (parentOf.get(f.id) ?? f.id)}
                  picked={picked === f.id}
                  onPick={(id) => onPick(parentOf.get(id) ?? id)}
                />
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}
