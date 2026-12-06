import { lazy, Suspense, useEffect, useRef, useState, type ChangeEvent, type DragEvent, type RefObject } from "react";

import { Link, useRouter } from "@/app/router";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { LangSwitch } from "@/components/ui/LangSwitch";
import { Logo } from "@/components/ui/Logo";
import { afterUpload, canReview, checkFile, deskTarget, groupSkipped, resultCounts, uploadErrorKey } from "@/features/desk/upload";
import { useI18n } from "@/i18n";
import { api } from "@/lib/api";
import type { UploadResult } from "@/lib/contracts";
import { cx } from "@/lib/cx";

// The review screen draws the PDF with pdf.js (about 1 MB): load it only when it is opened.
const ReviewMap = lazy(() => import("@/features/desk/ReviewMap"));

/** Reading (0) and finding boxes (1) happen in one server call; the second step shows after this long. */
const FINDING_AFTER_MS = 900;
/** A form we already support opens the desk by itself after this long. */
const MATCHED_OPEN_MS = 2500;

type Phase = "pick" | "busy" | "result" | "review";

/**
 * "Fill any form" (plan item N12.6): upload a PDF the app has never seen. The
 * server finds its boxes and gives back a temporary form (up_...); this page
 * shows what was found, offers a review of the boxes, and opens the desk on it.
 * The file name, the box names and the answers are never written to the console.
 */
export default function UploadForm() {
  const { m, code } = useI18n();
  const u = m.upload;
  const { navigate } = useRouter();
  const [phase, setPhase] = useState<Phase>("pick");
  const [step, setStep] = useState(0);
  const [problem, setProblem] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const [result, setResult] = useState<UploadResult | null>(null);
  const inflight = useRef<AbortController | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    document.title = `${u.title} · Bolo Seva`;
    return () => {
      document.title = "Bolo Seva";
    };
  }, [u.title]);
  useEffect(() => () => inflight.current?.abort(), []);

  const outcome = result ? afterUpload(result) : null;
  const start = (formId: string) => navigate(deskTarget(formId));

  // A form we already know: say so, then open the desk on our checked version. No review.
  useEffect(() => {
    if (phase !== "result" || outcome?.kind !== "matched") return;
    const formId = outcome.formId;
    const t = window.setTimeout(() => start(formId), MATCHED_OPEN_MS);
    return () => window.clearTimeout(t);
    // Only when a new result arrives.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase, result]);

  // Bring the result to the top for screen readers and keyboards.
  useEffect(() => {
    if (phase === "result") heading.current?.focus();
  }, [phase]);

  const send = async (file: File) => {
    setProblem(null);
    // Checked here first: a file the server cannot read, or one that is too big, never reaches it.
    const bad = checkFile(file, { photos: true });
    if (bad) {
      setProblem(bad === "photo" ? u.photo : bad === "not_pdf" ? u.errors.not_a_pdf : bad === "too_large" ? u.errors.too_large : u.errors.empty);
      return;
    }
    inflight.current?.abort();
    const ctrl = new AbortController();
    inflight.current = ctrl;
    setPhase("busy");
    setStep(0);
    const timer = window.setTimeout(() => setStep(1), FINDING_AFTER_MS);
    try {
      const res = await api.uploadForm(file, code, ctrl.signal);
      setResult(res);
      setStep(2);
      setPhase("result");
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setProblem(u.errors[uploadErrorKey(err)]);
      setPhase("pick");
    } finally {
      window.clearTimeout(timer);
    }
  };

  const onPick = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = ""; // the same file can be chosen again after an error
    if (file) void send(file);
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    const file = e.dataTransfer.files?.[0];
    if (file && phase === "pick") void send(file);
  };

  /** Start over with another file; the upload left behind is thrown away on the server. */
  const another = () => {
    const id = result?.upload_id;
    if (id) void api.deleteUpload(id).catch(() => undefined);
    setResult(null);
    setProblem(null);
    setPhase("pick");
  };

  return (
    <div className="min-h-dvh bg-bg text-ink">
      <header className="sticky top-0 z-10 border-b border-line bg-band pt-[env(safe-area-inset-top,0px)] text-band-fg">
        <div className={cx("page-x flex min-h-14 items-center gap-3 py-2", phase !== "review" && "max-w-3xl")}>
          <Link to="/" aria-label={m.nav.home} className="shrink-0"><Logo withWordmark={false} /></Link>
          <b className="mr-auto min-w-0 truncate font-display text-lg leading-tight">{phase === "review" ? u.reviewScreen.title : u.title}</b>
          <LangSwitch compact />
        </div>
      </header>

      {phase === "review" && outcome && canReview(outcome) ? (
        <Suspense fallback={<p className="page-x py-10 text-ink-3">{u.reviewScreen.loading}</p>}>
          <ReviewMap uploadId={outcome.uploadId} onBack={() => setPhase("result")} onStart={start} onSaved={setResult} />
        </Suspense>
      ) : (
        <main className="page-x grid max-w-3xl grid-cols-1 gap-6 pb-[max(1.5rem,env(safe-area-inset-bottom,0px))] pt-6 sm:py-10">
          {phase !== "result" && (
            <div className="grid gap-2">
              <h1 className="font-display text-[clamp(1.5rem,6vw,1.875rem)] font-bold leading-tight">{u.heading}</h1>
              <p className="text-ink-2">{u.lede}</p>
            </div>
          )}

          {phase === "pick" && (
            <>
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setOver(true);
                }}
                onDragLeave={() => setOver(false)}
                onDrop={onDrop}
                className={cx("grid justify-items-center gap-3 rounded-3xl border-2 border-dashed bg-surface p-5 text-center transition-colors sm:p-8", over ? "border-now bg-now-soft" : "border-ink-3")}
              >
                <span className="grid h-16 w-16 place-items-center rounded-2xl bg-ink text-bg"><Icon name="upload" size={32} /></span>
                <p className="text-lg font-semibold max-sm:hidden">{u.drop}</p>
                <p className="text-sm text-ink-3 max-sm:hidden">{u.or}</p>
                {/* On a phone this opens the camera itself: one tap, then the picture of the paper form. */}
                <label className="inline-flex min-h-14 w-full max-w-sm cursor-pointer items-center justify-center gap-2.5 rounded-2xl bg-coral px-6 py-2 text-center text-lg font-semibold leading-tight text-navy shadow-[0_8px_24px_-8px_rgb(var(--c-coral)/.6)] hover:brightness-105 focus-within:ring-4 focus-within:ring-now">
                  <Icon name="camera" />
                  {u.takePhoto}
                  <input type="file" accept="image/*" capture="environment" onChange={onPick} aria-describedby="upload-limits" className="sr-only" />
                </label>
                <label className="inline-flex min-h-14 w-full max-w-sm cursor-pointer items-center justify-center gap-2.5 rounded-2xl border-2 border-ink bg-surface px-6 py-2 text-center text-lg font-semibold leading-tight text-ink hover:bg-surface-2 focus-within:ring-4 focus-within:ring-now">
                  <Icon name="doc" />
                  {u.choose}
                  <input type="file" accept="application/pdf,image/jpeg,image/png" onChange={onPick} aria-describedby="upload-limits" className="sr-only" />
                </label>
                <p id="upload-limits" className="text-sm text-ink-2">{u.limits}</p>
                <p className="text-sm text-ink-2">{u.photoTip}</p>
              </div>
              {problem && (
                <p role="alert" className="flex items-start gap-2 rounded-2xl border border-danger bg-danger-soft p-4 text-[1.05rem] font-semibold leading-snug text-danger">
                  <Icon name="info" size={20} className="mt-0.5 shrink-0" />
                  <span className="min-w-0">{problem}</span>
                </p>
              )}
              <p className="flex items-start gap-2 rounded-2xl bg-surface-2 p-4 text-sm text-ink-2">
                <Icon name="shield" size={18} className="mt-0.5 shrink-0" />
                <span className="min-w-0">{u.privacy}</span>
              </p>
              <Link to="/forms" className="inline-flex min-h-12 w-fit items-center gap-2 font-semibold underline decoration-ink/30 underline-offset-4">
                <Icon name="arrowLeft" size={18} />
                {m.finder.title}
              </Link>
            </>
          )}

          {phase === "busy" && <Steps step={step} />}

          {phase === "result" && result && outcome?.kind === "matched" && (
            <section role="status" className="pop-in grid gap-4 rounded-3xl border-2 border-ok bg-ok-soft p-5 sm:p-7">
              <div className="flex items-start gap-3">
                <span className="grid h-12 w-12 shrink-0 place-items-center rounded-full bg-ok text-white"><Icon name="check" size={26} /></span>
                <span className="grid min-w-0 gap-1">
                  <h1 ref={heading} tabIndex={-1} className="font-display text-2xl font-bold leading-tight outline-none">{u.matchedTitle}</h1>
                  <span className="text-[1.05rem] text-ink-2">{u.matchedBody}</span>
                  <span className="text-sm font-semibold text-ok">{u.opening}</span>
                </span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-ink/10"><div className="h-full origin-left animate-[fill_2.5s_linear_forwards] rounded-full bg-ok" /></div>
              <Button variant="primary" size="lg" iconRight="arrowRight" onClick={() => start(outcome.formId)} className="w-full">{u.start}</Button>
            </section>
          )}

          {phase === "result" && result && outcome?.kind === "mapped" && (
            <ResultCard
              result={result}
              headingRef={heading}
              onStart={() => start(outcome.formId)}
              onReview={canReview(outcome) ? () => setPhase("review") : undefined}
              onAnother={another}
            />
          )}
        </main>
      )}
    </div>
  );
}

/** Reading → Finding boxes → Ready. */
function Steps({ step }: { step: number }) {
  const { m, digits } = useI18n();
  return (
    <ol aria-label={m.upload.progress} aria-live="polite" className="grid gap-3">
      {m.upload.steps.map((label, i) => {
        const state = i < step ? "done" : i === step ? "busy" : "wait";
        return (
          <li key={label} aria-current={state === "busy" ? "step" : undefined} className={cx("grid grid-cols-[32px_1fr] items-center gap-3 rounded-2xl border border-line bg-surface p-4 text-lg", state === "wait" && "opacity-50")}>
            {state === "busy" && <span className="h-7 w-7 animate-spin rounded-full border-[3px] border-line border-t-now" aria-hidden="true" />}
            {state === "done" && <span className="grid h-7 w-7 place-items-center rounded-full bg-ok text-white"><Icon name="check" size={16} /></span>}
            {state === "wait" && <span className="grid h-7 w-7 place-items-center font-mono text-ink-3">{digits(i + 1)}</span>}
            <b className={cx(state !== "busy" && "font-semibold")}>{label}</b>
          </li>
        );
      })}
    </ol>
  );
}

/** What was found: how many boxes are asked, which stay blank and why, and the two ways on. */
function ResultCard({
  result,
  headingRef,
  onStart,
  onReview,
  onAnother,
}: {
  result: UploadResult;
  headingRef: RefObject<HTMLHeadingElement>;
  onStart: () => void;
  onReview?: () => void;
  onAnother: () => void;
}) {
  const { m, fmt, digits } = useI18n();
  const u = m.upload;
  const counts = resultCounts(result);
  const groups = groupSkipped(result.skipped);
  return (
    <section aria-labelledby="upload-result" className="pop-in grid gap-5 rounded-3xl border border-line bg-surface p-5 shadow-card sm:p-7">
      <div className="flex items-start gap-3">
        <span className="grid h-12 w-12 shrink-0 place-items-center rounded-full bg-ok text-white"><Icon name="check" size={26} /></span>
        <span className="grid min-w-0 gap-1">
          <span className="label-caps">{u.resultTitle}</span>
          <h1 id="upload-result" ref={headingRef} tabIndex={-1} className="font-display text-[clamp(1.4rem,6vw,1.875rem)] font-bold leading-tight outline-none">{fmt(u.counts, counts)}</h1>
        </span>
      </div>

      {counts.unsure > 0 && (
        <p className="flex items-start gap-2 rounded-2xl border border-warn bg-warn-soft p-3 text-[1.05rem] font-semibold leading-snug text-warn">
          <Icon name="info" size={20} className="mt-0.5 shrink-0" />
          <span className="min-w-0">{fmt(u.unsure, { n: counts.unsure })}</span>
        </p>
      )}

      <div className="grid gap-2 sm:grid-cols-2">
        <Button autoFocus variant="primary" size="lg" icon="mic" onClick={onStart} className="w-full py-2 text-center leading-tight sm:col-span-2 sm:min-h-16 sm:text-xl">{u.start}</Button>
        {onReview && <Button size="lg" icon="search" onClick={onReview} className="w-full py-2 text-center leading-tight">{u.review}</Button>}
        <Button size="lg" icon="upload" onClick={onAnother} className={cx("w-full py-2 text-center leading-tight", !onReview && "sm:col-span-2")}>{u.another}</Button>
      </div>

      {groups.length > 0 && (
        <div className="grid gap-3">
          <h2 className="label-caps">{u.leftBlankTitle}</h2>
          <ul className="grid gap-2">
            {groups.map((g) => (
              <li key={g.reason} className="grid gap-1.5 rounded-2xl bg-surface-2 p-3.5">
                <b className="flex items-start gap-2 leading-snug">
                  <Icon name={g.reason === "signature" ? "pen" : g.reason === "office_use" ? "bank" : g.reason === "secret" ? "lock" : "minus"} size={18} className="mt-0.5 shrink-0 text-ink-2" />
                  <span className="min-w-0">{u.reasons[g.reason]}</span>
                  <span className="ml-auto shrink-0 rounded-full bg-surface px-2 text-sm font-semibold text-ink-2">{digits(g.labels.length)}</span>
                </b>
                <ul className="flex flex-wrap gap-1.5 pl-[26px]">
                  {g.labels.map((label, i) => (
                    <li key={i} className="max-w-full rounded-lg border border-line bg-surface px-2 py-0.5 text-sm text-ink-2 [overflow-wrap:anywhere]">{label}</li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </div>
      )}

      {result.warnings.length > 0 && (
        <div className="grid gap-1.5 rounded-2xl border border-line p-3.5 text-sm text-ink-2">
          <b className="text-ink">{u.notes}</b>
          <ul className="grid list-disc gap-1 pl-5">
            {result.warnings.map((w, i) => <li key={i} className="[overflow-wrap:anywhere]">{w}</li>)}
          </ul>
        </div>
      )}
    </section>
  );
}
