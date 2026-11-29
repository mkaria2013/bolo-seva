import { useState } from "react";

import { api } from "@/lib/api";
import { lastSessionId } from "@/lib/callLog";
import { Button } from "@/components/ui/Button";
import { useToast } from "@/components/ui/Toast";
import { useI18n } from "@/i18n";
import type { ConversationState } from "@/features/desk/conversation/reducer";

/**
 * "Download the filled PDF" (work order C4.2), through Person A's
 * POST /api/sessions/{id}/render. The desk shows it only after the final yes;
 * the server checks that again and runs its preflight before it renders.
 * Every outcome is said in words: no server, not built yet, refused (with
 * the server's reason), or saved.
 */
export function DownloadPdf({ conv, className }: { conv: ConversationState; className?: string }) {
  const { m } = useI18n();
  const g = m.desk.guide;
  const toast = useToast();
  const [busy, setBusy] = useState(false);

  const download = async () => {
    const id = lastSessionId();
    if (conv.mode !== "live" || !id) {
      toast(g.downloadDemo);
      return;
    }
    setBusy(true);
    try {
      const r = await api.renderPdf(id);
      if (r.ok) {
        const url = URL.createObjectURL(r.blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = r.filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
        toast(g.downloaded);
      } else if (r.reason === "not_built") {
        toast(g.downloadSoon);
      } else if (r.reason === "refused") {
        toast(g.downloadRefused.replace("{reason}", r.message));
      } else {
        toast(m.common.serverDown);
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <Button variant="primary" size="lg" icon="download" onClick={() => void download()} disabled={busy} className={className}>
      {busy ? g.preparing : g.download}
    </Button>
  );
}
