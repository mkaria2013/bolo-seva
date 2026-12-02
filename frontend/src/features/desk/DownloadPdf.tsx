import { useEffect, useState, type MutableRefObject } from "react";

import { api, type PreflightCheck } from "@/lib/api";
import { lastSessionId } from "@/lib/callLog";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { useToast } from "@/components/ui/Toast";
import { useI18n } from "@/i18n";
import type { ConversationState } from "@/features/desk/conversation/reducer";
import { announceDelivered } from "@/features/desk/kiosk";

/**
 * "Download the filled PDF" (work order C4.2), through the forms and PDF side's
 * POST /api/sessions/{id}/render. Before the helper presses it, the desk asks
 * the server's own preflight (GET .../render/preflight) and shows any problem
 * that would stop the download, with what to do, under the button. A refusal
 * after pressing stays on screen the same way, never only in a toast.
 */
export function DownloadPdf({
  conv,
  sessionRef,
  className,
}: {
  conv: ConversationState;
  /** The live session id from useDeskConversation; the last session is the fallback. */
  sessionRef?: MutableRefObject<string | null>;
  className?: string;
}) {
  const { m, fmt } = useI18n();
  const g = m.desk.guide;
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [checks, setChecks] = useState<PreflightCheck[]>([]);

  // Ask the server whether it will print, as soon as the form is complete.
  const sid = conv.mode === "live" ? (sessionRef?.current ?? lastSessionId()) : null;
  useEffect(() => {
    if (!sid) return;
    const ctrl = new AbortController();
    api
      .preflight(sid, ctrl.signal)
      .then((r) => {
        const blocker = r.findings.find((f) => f.severity === "blocker");
        setProblem(r.ok || !blocker ? null : blocker.message);
        setChecks(r.ok ? (r.checks ?? []) : []);
      })
      .catch(() => undefined); // the download press reports anything else
    return () => ctrl.abort();
  }, [sid, conv.messages.length]);

  const download = async () => {
    if (conv.mode !== "live" || !sid) {
      toast(g.downloadDemo);
      return;
    }
    setBusy(true);
    try {
      const r = await api.renderPdf(sid);
      if (r.ok) {
        setProblem(null);
        const url = URL.createObjectURL(r.blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = r.filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        // Give the browser time to start the save before the blob goes away.
        window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
        toast(g.downloaded);
        announceDelivered(); // kiosk mode: the customer has the PDF, the desk may clear soon
      } else if (r.reason === "not_built") {
        toast(g.downloadSoon);
      } else if (r.reason === "refused") {
        setProblem(r.message);
      } else {
        toast(m.common.serverDown);
      }
    } catch {
      // Reading the PDF failed half way (the connection dropped): say so, never fail silently.
      toast(m.common.serverDown);
    } finally {
      setBusy(false);
    }
  };

  const passed = checks.filter((c) => c.status === "pass").length;
  const ready = checks.length > 0 && !checks.some((c) => c.status === "fail" || c.status === "todo");
  const checkText = (c: PreflightCheck) => {
    const own = (g.checks as Record<string, string | undefined>)[c.id];
    return own ? fmt(own, { n: c.count ?? "" }) : c.label;
  };

  return (
    <div className={className}>
      {/* One plain line for the customer; the list is there for the helper who wants it. */}
      {ready && (
        <details className="mb-2 rounded-xl border border-ok bg-ok-soft p-3 text-left text-sm">
          <summary className="flex min-h-10 cursor-pointer items-center gap-2 text-base font-semibold leading-snug">
            <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-ok text-white" aria-hidden="true">
              <Icon name="check" size={16} />
            </span>
            <span>{fmt(g.ready, { n: passed })}</span>
            <span className="sr-only">{g.readyDetails}</span>
          </summary>
          <ul className="mt-2 grid gap-1.5 text-ink-2">
            {checks.map((c) => (
              <li key={c.id} className="flex items-start gap-2 leading-snug">
                <span aria-hidden="true" className="w-4 shrink-0 text-center font-bold">
                  {c.status === "pass" ? "✓" : "!"}
                </span>
                <span>
                  {checkText(c)}
                  {c.status === "warn" && <span className="text-warn"> · {g.checkWarn}</span>}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
      <Button variant="primary" size="lg" icon="download" onClick={() => void download()} disabled={busy} className="w-full py-2 text-center leading-tight">
        {busy ? g.preparing : g.download}
      </Button>
      {problem && (
        <div role="alert" className="mt-2 grid gap-1 rounded-xl border border-warn bg-warn-soft p-3 text-left text-sm text-warn">
          <b className="inline-flex items-center gap-1.5">
            <Icon name="info" size={16} />
            {g.cannotPrint}
          </b>
          <span className="[overflow-wrap:anywhere]">{problem}</span>
          <span className="text-ink-2">{g.cannotPrintFix}</span>
        </div>
      )}
    </div>
  );
}
