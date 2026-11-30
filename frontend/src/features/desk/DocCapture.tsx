import { useEffect, useRef, useState, type ChangeEvent } from "react";

import { cx } from "@/lib/cx";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { useI18n } from "@/i18n";

/**
 * Document capture (work order C6.2): the rear camera on a phone, with a card
 * outline to line the document up. Reading the document (OCR, POST
 * /api/sessions/{id}/documents) is the forms and PDF side's and not built yet, so the photo
 * stays on this device, is never sent, and is thrown away when the dialog closes.
 *
 * Browsers allow the camera only on HTTPS or localhost. Elsewhere, and when the
 * camera is refused, the phone's own camera app opens through a file picker.
 */
export function DocCapture({ onClose }: { onClose: () => void }) {
  const { m } = useI18n();
  const c = m.capture;
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const [live, setLive] = useState(false);
  const [problem, setProblem] = useState<"insecure" | "denied" | "none" | null>(null);
  const [photo, setPhoto] = useState<string | null>(null);

  // Each start gets a number; an answer that arrives after a newer start (or a close) is dropped.
  const token = useRef(0);

  const stop = () => {
    token.current += 1;
    stream.current?.getTracks().forEach((t) => t.stop());
    stream.current = null;
    setLive(false);
  };

  const start = async () => {
    stop();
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
        <p className="text-[.95rem] leading-snug text-ink-2 sm:text-base">{c.lede}</p>

        {/* 4:3, but never taller than half a short screen, so the buttons stay in reach. */}
        <div className="relative mx-auto aspect-[4/3] max-h-[45dvh] w-full max-w-[calc(45dvh*4/3)] overflow-hidden rounded-2xl bg-[#0b0f1f]">
          {photo ? (
            <img src={photo} alt={c.preview} className="h-full w-full object-contain" />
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

        <div className="flex flex-wrap gap-2">
          {live && <Button variant="primary" size="lg" icon="check" onClick={snap} className="flex-1">{c.take}</Button>}
          {photo && <Button size="lg" icon="restart" onClick={() => void start()} className="flex-1">{c.again}</Button>}
          {!live && (
            <label className="inline-flex min-h-14 flex-1 basis-full cursor-pointer items-center justify-center gap-2.5 rounded-2xl border border-line bg-surface px-4 py-2 text-center text-base font-semibold leading-tight hover:bg-surface-2 focus-within:ring-2 focus-within:ring-now sm:basis-0 sm:px-6 sm:text-lg">
              <Icon name="doc" />
              {c.useCameraApp}
              <input type="file" accept="image/*" capture="environment" onChange={fromFile} className="sr-only" />
            </label>
          )}
        </div>

        <p className="flex gap-2 rounded-xl bg-warn-soft p-3 text-sm text-warn">
          <Icon name="shield" size={18} />
          <span className="min-w-0">{c.privacy}</span>
        </p>
      </div>
    </div>
  );
}
