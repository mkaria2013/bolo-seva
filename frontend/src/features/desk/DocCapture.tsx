import { useEffect, useMemo, useRef, useState, type ChangeEvent } from "react";

import { cx } from "@/lib/cx";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { looksLikeSecureQr, qrDetector, qrProblem, qrVerdict, readAadhaarQr, type AadhaarQrResult, type QrProblem } from "@/features/desk/aadhaarQr";
import { useI18n } from "@/i18n";

type QrState =
  | { phase: "idle" }
  | { phase: "scanning" }
  | { phase: "reading" }
  | { phase: "done"; result: AadhaarQrResult }
  | { phase: "error"; problem: QrProblem | "notFound" };

/** How long the camera looks for the code before it says "not found". */
const QR_LOOK_MS = 20_000;

/**
 * Document capture (work order C6.2): the rear camera on a phone, with a card
 * outline to line the document up. Reading the document (OCR, POST
 * /api/sessions/{id}/documents) is the forms and PDF side's and not built yet, so the photo
 * stays on this device, is never sent, and is thrown away when the dialog closes.
 *
 * The QR code on an Aadhaar card (plan item F-6) is read here: the browser's own
 * BarcodeDetector finds the code, the server decodes it, and `onPrefill` hands the
 * name, date of birth, gender and address to the conversation, which still reads each
 * one back for a yes. Where the browser has no BarcodeDetector, a plain line says so.
 *
 * Browsers allow the camera only on HTTPS or localhost. Elsewhere, and when the
 * camera is refused, the phone's own camera app opens through a file picker.
 */
export function DocCapture({
  onClose,
  sessionId = null,
  onPrefill,
}: {
  onClose: () => void;
  /** The live session, or null when there is no server (the scripted demo). */
  sessionId?: string | null;
  /** The answers read from the Aadhaar QR, by the form's field id. */
  onPrefill?: (values: Record<string, string>, sessionId: string) => void;
}) {
  const { m } = useI18n();
  const c = m.capture;
  const q = m.aadhaarQr;
  const video = useRef<HTMLVideoElement>(null);
  const photoEl = useRef<HTMLImageElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const [live, setLive] = useState(false);
  const [problem, setProblem] = useState<"insecure" | "denied" | "none" | null>(null);
  const [photo, setPhoto] = useState<string | null>(null);
  const [qr, setQr] = useState<QrState>({ phase: "idle" });
  const detector = useMemo(qrDetector, []);
  const canQr = Boolean(detector && sessionId && onPrefill);

  // Each start gets a number; an answer that arrives after a newer start (or a close) is dropped.
  const token = useRef(0);
  // The same for a QR scan: "Cancel", a new scan and closing the dialog all end the one running.
  const qrRun = useRef(0);

  const stop = () => {
    token.current += 1;
    stream.current?.getTracks().forEach((t) => t.stop());
    stream.current = null;
    setLive(false);
  };

  const start = async () => {
    stop();
    qrRun.current += 1;
    setQr({ phase: "idle" });
    const run = token.current;
    setPhoto(null);
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      setProblem("insecure");
      return;
    }
    try {
      const s = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 } }, audio: false });
      if (run !== token.current) {
        s.getTracks().forEach((t) => t.stop()); // closed or restarted meanwhile: release the camera
        return;
      }
      stream.current = s;
      if (video.current) {
        video.current.srcObject = s;
        void video.current.play().catch(() => undefined); // autoplay muted; never wait on it
      }
      setProblem(null);
      setLive(true);
    } catch (err) {
      if (run !== token.current) return;
      setProblem(err instanceof DOMException && (err.name === "NotAllowedError" || err.name === "SecurityError") ? "denied" : "none");
    }
  };

  useEffect(() => {
    void start();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      qrRun.current += 1;
      stop();
    };
    // Start once when the dialog opens.
  }, []);

  // Release the photo's memory when it is replaced or the dialog closes.
  useEffect(() => () => { if (photo?.startsWith("blob:")) URL.revokeObjectURL(photo); }, [photo]);

  const snap = () => {
    const v = video.current;
    if (!v || !v.videoWidth) return;
    const canvas = document.createElement("canvas");
    canvas.width = v.videoWidth;
    canvas.height = v.videoHeight;
    canvas.getContext("2d")?.drawImage(v, 0, 0);
    setPhoto(canvas.toDataURL("image/jpeg", 0.85));
    stop();
  };

  const fromFile = (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    if (f) setPhoto(URL.createObjectURL(f));
    e.target.value = "";
  };

  /**
   * Look for the Aadhaar QR: in the photo when there is one, else in the live
   * picture for up to 20 seconds. Only a code that looks like a Secure QR (one
   * long number) is sent to the server; any other code stays on this device.
   */
  const scanQr = async () => {
    if (!detector || !sessionId) return;
    const run = ++qrRun.current;
    setQr({ phase: "scanning" });
    const until = Date.now() + QR_LOOK_MS;
    let otherCode = false;
    let found: string | null = null;
    while (run === qrRun.current && Date.now() < until && !found) {
      const still = photoEl.current;
      const source = still ?? (video.current?.videoWidth ? video.current : null);
      if (source) {
        try {
          const codes = await detector.detect(source);
          found = codes.find((code) => looksLikeSecureQr(code.rawValue))?.rawValue.trim() ?? null;
          if (!found && codes.length) otherCode = true;
        } catch {
          /* a frame that could not be read: try the next one */
        }
      }
      if (found || still) break; // a photo does not change: one look is enough
      await new Promise((r) => window.setTimeout(r, 300));
    }
    if (run !== qrRun.current) return;
    if (!found) {
      setQr({ phase: "error", problem: otherCode ? "notAadhaar" : "notFound" });
      return;
    }
    stop(); // the camera is no longer needed
    setQr({ phase: "reading" });
    try {
      const result = await readAadhaarQr(sessionId, found);
      if (run === qrRun.current) setQr({ phase: "done", result });
    } catch (err) {
      if (run === qrRun.current) setQr({ phase: "error", problem: qrProblem(err) });
    }
  };

  const cancelQr = () => {
    qrRun.current += 1;
    setQr({ phase: "idle" });
  };

  const use = (result: AadhaarQrResult) => {
    if (sessionId) onPrefill?.(result.prefill, sessionId);
    onClose();
  };

  const done = qr.phase === "done" ? qr.result : null;

  return (
    // Padding clears the notch and the home bar; the card scrolls inside it on a short screen.
    <div
      className="fixed inset-0 z-[80] grid place-items-center bg-navy/80 backdrop-blur-sm"
      style={{ padding: "max(.5rem, env(safe-area-inset-top)) max(.5rem, env(safe-area-inset-right)) max(.5rem, env(safe-area-inset-bottom)) max(.5rem, env(safe-area-inset-left))" }}
      role="dialog"
      aria-modal="true"
      aria-labelledby="capture-title"
    >
      <div className="pop-in grid max-h-full w-full max-w-xl gap-3 overflow-y-auto overscroll-contain rounded-2xl bg-surface p-4 text-ink shadow-lift sm:gap-4 sm:rounded-3xl sm:p-5">
        <div className="flex items-center justify-between gap-2">
          <h2 id="capture-title" className="min-w-0 text-lg font-bold leading-tight sm:text-xl">{c.title}</h2>
          <Button size="sm" icon="x" onClick={onClose} className="!min-h-11 shrink-0">{m.common.close}</Button>
        </div>

        {done ? (
          <QrResult result={done} onUse={() => use(done)} onAgain={() => void start()} />
        ) : (
          <>
            <p className="text-[.95rem] leading-snug text-ink-2 sm:text-base">{canQr ? q.lede : c.lede}</p>

            {/* 4:3, but never taller than half a short screen, so the buttons stay in reach. */}
            <div className="relative mx-auto aspect-[4/3] max-h-[45dvh] w-full max-w-[calc(45dvh*4/3)] overflow-hidden rounded-2xl bg-[#0b0f1f]">
              {photo ? (
                <img ref={photoEl} src={photo} alt={c.preview} className="h-full w-full object-contain" />
              ) : (
                <>
                  <video ref={video} playsInline muted className={cx("h-full w-full object-cover", !live && "opacity-0")} />
                  {/* Card outline: an ID card is about 85.6 × 54 mm. */}
                  {live && <span aria-hidden="true" className="pointer-events-none absolute left-1/2 top-1/2 aspect-[85.6/54] w-[78%] -translate-x-1/2 -translate-y-1/2 rounded-xl border-[3px] border-dashed border-white/80 shadow-[0_0_0_999px_rgb(0_0_0/.35)]" />}
                  {!live && (
                    <div className="absolute inset-0 grid place-items-center overflow-y-auto p-4 text-center text-sm text-[#e9e6dd] sm:p-6 sm:text-base">
                      <div className="grid justify-items-center gap-2 sm:gap-3">
                        <Icon name="doc" size={32} />
                        <p>{problem === "insecure" ? c.insecure : problem === "denied" ? c.denied : problem === "none" ? c.noCamera : m.common.loading}</p>
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>

            {/* The Aadhaar QR: the one big action when this browser can read a code. */}
            {canQr && (live || photo) && (
              qr.phase === "scanning" || qr.phase === "reading" ? (
                <div className="flex flex-wrap items-center gap-2 rounded-2xl border-2 border-now bg-now-soft p-3">
                  <p role="status" className="min-w-0 flex-1 text-base font-semibold leading-snug">{qr.phase === "scanning" ? q.scanning : q.reading}</p>
                  {qr.phase === "scanning" && <Button size="md" icon="x" onClick={cancelQr}>{q.cancel}</Button>}
                </div>
              ) : (
                <Button variant="primary" size="lg" icon="search" onClick={() => void scanQr()} className="w-full py-2 text-center leading-tight">{q.scan}</Button>
              )
            )}
            {qr.phase === "error" && (
              <p role="alert" className="flex items-start gap-2 rounded-xl border border-danger bg-danger-soft p-3 text-[.95rem] font-semibold leading-snug text-danger">
                <Icon name="info" size={18} className="mt-0.5 shrink-0" />
                <span className="min-w-0">{q.errors[qr.problem]}</span>
              </p>
            )}
            {/* No BarcodeDetector here: say so plainly. Speaking the answers always works. */}
            {!detector && sessionId && onPrefill && <p className="rounded-xl bg-surface-2 p-3 text-[.95rem] leading-snug text-ink-2">{q.unsupported}</p>}

            <div className="flex flex-wrap gap-2">
              {live && <Button variant={canQr ? "secondary" : "primary"} size="lg" icon="check" onClick={snap} className="flex-1">{c.take}</Button>}
              {photo && <Button size="lg" icon="restart" onClick={() => void start()} className="flex-1">{c.again}</Button>}
              {!live && (
                <label className="inline-flex min-h-14 flex-1 basis-full cursor-pointer items-center justify-center gap-2.5 rounded-2xl border border-line bg-surface px-4 py-2 text-center text-base font-semibold leading-tight hover:bg-surface-2 focus-within:ring-2 focus-within:ring-now sm:basis-0 sm:px-6 sm:text-lg">
                  <Icon name="doc" />
                  {c.useCameraApp}
                  <input type="file" accept="image/*" capture="environment" onChange={fromFile} className="sr-only" />
                </label>
              )}
            </div>
          </>
        )}

        <p className="flex gap-2 rounded-xl bg-warn-soft p-3 text-sm text-warn">
          <Icon name="shield" size={18} />
          <span className="min-w-0">{canQr || done ? q.privacy : c.privacy}</span>
        </p>
      </div>
    </div>
  );
}

/** "1990-08-15" as it is printed on the card: 15-08-1990. */
const cardDate = (iso: string): string => (/^\d{4}-\d{2}-\d{2}$/.test(iso) ? iso.split("-").reverse().join("-") : iso);

/**
 * What the QR code says, with one clear line on whether its signature was
 * checked. "Not verified" is said plainly: the details may still be used, and
 * the customer hears each one and says yes, but nobody claims the card is genuine.
 */
function QrResult({ result, onUse, onAgain }: { result: AadhaarQrResult; onUse: () => void; onAgain: () => void }) {
  const { m } = useI18n();
  const q = m.aadhaarQr;
  const verdict = qrVerdict(result);
  const value = (key: string) => result.fields[key]?.value ?? "";
  const gender = value("gender");
  const rows: [string, string][] = [
    [q.name, value("full_name")],
    [q.dob, cardDate(value("dob"))],
    [q.gender, gender === "male" ? q.genders.male : gender === "female" ? q.genders.female : gender === "transgender" ? q.genders.transgender : gender],
    [q.address, value("address")],
  ];
  const usable = verdict !== "forged" && Object.keys(result.prefill).length > 0;
  return (
    <div className="grid gap-3">
      <p
        role="status"
        className={cx(
          "flex items-start gap-2 rounded-xl border-2 p-3 text-base font-bold leading-snug",
          verdict === "verified" ? "border-ok bg-ok-soft text-ok" : verdict === "forged" ? "border-danger bg-danger-soft text-danger" : "border-warn bg-warn-soft text-warn",
        )}
      >
        <Icon name={verdict === "verified" ? "check" : "info"} size={20} className="mt-0.5 shrink-0" />
        <span className="min-w-0">{q.verdict[verdict]}</span>
      </p>
      {verdict !== "forged" && (
        <dl className="grid gap-2 rounded-2xl border border-line bg-bg p-3">
          {rows.filter(([, v]) => v).map(([label, v]) => (
            <div key={label} className="grid gap-0.5">
              <dt className="text-sm font-semibold text-ink-3">{label}</dt>
              <dd className="text-lg font-semibold leading-snug [overflow-wrap:anywhere]">{v}</dd>
            </div>
          ))}
        </dl>
      )}
      {verdict !== "forged" && <p className="text-[.95rem] leading-snug text-ink-2">{usable ? q.useHint : q.nothingToFill}</p>}
      <div className="flex flex-wrap gap-2">
        {usable && <Button autoFocus variant="primary" size="lg" icon="check" onClick={onUse} className="flex-1 basis-full py-2 text-center leading-tight sm:basis-0">{q.use}</Button>}
        <Button size="lg" icon="restart" onClick={onAgain} className="flex-1">{q.again}</Button>
      </div>
    </div>
  );
}
