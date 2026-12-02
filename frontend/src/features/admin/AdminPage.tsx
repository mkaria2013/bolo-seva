import { lazy, Suspense, useEffect, useState, type FormEvent, type ReactNode } from "react";

const FormStudio = lazy(() => import("@/features/admin/FormStudio"));

import { api, ApiError } from "@/lib/api";
import { clearCalls, lastSessionId, useCallLog } from "@/lib/callLog";
import type { SessionView } from "@/lib/contracts";
import { cx } from "@/lib/cx";
import { useAsync } from "@/lib/useAsync";
import { Link } from "@/app/router";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { LangSwitch } from "@/components/ui/LangSwitch";
import { ImpactStrip } from "@/components/status/ImpactStrip";
import { Logo } from "@/components/ui/Logo";
import { Pill } from "@/components/ui/Pill";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { useI18n } from "@/i18n";

/**
 * Admin (work order C5.5): which provider serves each capability, every API
 * call this browser made with its time, and a session as the engine sees it.
 * Per-stage server timings (stt_ms, llm_ms, tts_ms) need the server's
 * provider log, which is not built yet; the page says so instead of guessing.
 */
export default function AdminPage() {
  const { m } = useI18n();
  const a = m.admin;
  useEffect(() => {
    document.title = `${a.title} · Bolo Seva`;
    return () => {
      document.title = "Bolo Seva";
    };
  }, [a.title]);

  return (
    <div className="min-h-screen bg-bg text-ink">
      <header className="border-b border-line bg-surface pt-[env(safe-area-inset-top,0px)]">
        <div className="page-x flex h-16 items-center gap-2 sm:gap-3">
          <Link to="/" aria-label={m.nav.home} className="mr-auto flex items-center gap-3">
            <Logo withWordmark={false} className="sm:hidden" />
            <Logo className="max-sm:hidden" />
            <span className="rounded-md bg-ink px-2 py-0.5 font-mono text-xs font-semibold text-bg">ADMIN</span>
          </Link>
          <ThemeToggle />
          <LangSwitch compact />
          <Link to="/desk" className="inline-flex min-h-11 min-w-11 items-center justify-center gap-2 rounded-xl bg-coral px-3 font-semibold text-navy sm:px-4">
            <Icon name="mic" size={18} />
            <span className="max-sm:sr-only">{m.desk.title}</span>
          </Link>
        </div>
      </header>
      <main className="page-x grid grid-cols-1 gap-10 pb-[max(2.5rem,env(safe-area-inset-bottom,0px))] pt-8 sm:pt-10">
        <div className="grid gap-2">
          <h1 className="text-[clamp(2rem,4vw,3rem)] font-bold leading-tight">{a.title}</h1>
          <p className="max-w-[60ch] text-ink-2">{a.lede}</p>
        </div>
        <ImpactStrip always className="!px-0" />
        <Providers />
        <Calls />
        <SessionLookup />
        {/* Form Studio (plan item N5): a curator saves a reviewed upload as a form pack. Loaded when shown: it draws PDF pages. */}
        <Suspense fallback={<p className="text-ink-3">{m.common.loading}</p>}>
          <FormStudio />
        </Suspense>
      </main>
    </div>
  );
}

function Panel({ title, note, action, children }: { title: string; note?: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="grid gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b-[1.5px] border-ink pb-2">
        <div>
          <h2 className="text-[clamp(1.375rem,5vw,1.5rem)] font-bold leading-tight">{title}</h2>
          {note && <p className="text-sm text-ink-3">{note}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

const MODE_TONE = { keyless: "ok", local_key: "now", key_not_set: "neutral" } as const;

function Providers() {
  const { m } = useI18n();
  const a = m.admin;
  const { state, retry } = useAsync((signal) => api.status(signal));
  return (
    <Panel title={a.providers} note={a.providersNote} action={<Button size="sm" icon="restart" onClick={retry}>{m.common.retry}</Button>}>
      {state.status === "loading" && <p className="text-ink-3">{m.common.loading}</p>}
      {state.status === "error" && <p className="rounded-xl bg-warn-soft p-4 text-warn">{state.error instanceof ApiError && state.error.code === "network_error" ? m.status.demoCopy : m.status.unreachable}</p>}
      {state.status === "ok" && (
        <div className="overflow-x-auto rounded-2xl border border-line bg-surface">
          <table className="w-full min-w-[640px] text-left text-sm">
            <thead className="border-b border-line text-ink-3">
              <tr>
                <th className="px-4 py-3 font-semibold">{a.capability}</th>
                <th className="px-4 py-3 font-semibold">{a.active}</th>
                <th className="px-4 py-3 font-semibold">{a.mode}</th>
                <th className="px-4 py-3 font-semibold">{a.chain}</th>
              </tr>
            </thead>
            <tbody>
              {state.data.capabilities.map((c) => (
                <tr key={c.capability} className="border-b border-line last:border-0">
                  <td className="px-4 py-3 font-mono font-semibold">{c.capability}</td>
                  <td className="px-4 py-3">{c.active_provider ?? "—"}</td>
                  <td className="px-4 py-3"><Pill tone={MODE_TONE[c.mode]}>{c.mode === "keyless" ? a.keylessMode : c.mode === "local_key" ? m.status.localKey : m.status.keyNotSet}</Pill></td>
                  <td className="px-4 py-3">
                    <span className="flex flex-wrap gap-1.5">
                      {c.chain.map((p) => (
                        <span key={p.provider} title={p.reason} className={cx("rounded-md border px-2 py-0.5 font-mono text-xs", p.ready ? "border-ok text-ok" : "border-line text-ink-3 line-through")}>
                          {p.provider}
                        </span>
                      ))}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

function Calls() {
  const { m } = useI18n();
  const a = m.admin;
  const calls = useCallLog();
  const slow = calls.length ? Math.max(...calls.map((c) => c.ms)) : 0;
  return (
    <Panel title={a.calls} note={a.callsNote} action={<Button size="sm" icon="x" onClick={clearCalls} disabled={!calls.length}>{a.clear}</Button>}>
      {calls.length === 0 ? (
        <p className="rounded-xl border border-dashed border-line p-5 text-ink-3">{a.noCalls}</p>
      ) : (
        <div className="max-h-[420px] overflow-auto rounded-2xl border border-line bg-surface">
          <table className="w-full min-w-[640px] text-left text-sm">
            <thead className="sticky top-0 border-b border-line bg-surface text-ink-3">
              <tr>
                <th className="px-4 py-3 font-semibold">{a.time}</th>
                <th className="px-4 py-3 font-semibold">{a.call}</th>
                <th className="px-4 py-3 font-semibold">{a.result}</th>
                <th className="px-4 py-3 font-semibold">{a.answeredBy}</th>
                <th className="px-4 py-3 text-right font-semibold">ms</th>
              </tr>
            </thead>
            <tbody className="font-mono">
              {calls.map((c) => (
                <tr key={c.id} className="border-b border-line last:border-0">
                  <td className="px-4 py-2 text-ink-3">{new Date(c.at).toLocaleTimeString()}</td>
                  <td className="px-4 py-2"><b>{c.method}</b> {c.path}</td>
                  <td className={cx("px-4 py-2", c.status === "network" || (typeof c.status === "number" && c.status >= 400) ? "text-danger" : "text-ok")}>{c.status}</td>
                  <td className="px-4 py-2">{c.by}</td>
                  <td className="px-4 py-2 text-right">
                    <span className="inline-flex items-center justify-end gap-2">
                      <span className="hidden h-1.5 w-16 overflow-hidden rounded-full bg-ink/10 sm:block">
                        <span className="block h-full rounded-full bg-now" style={{ width: `${slow ? Math.max(4, (c.ms / slow) * 100) : 0}%` }} />
                      </span>
                      {c.ms}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="flex gap-2 rounded-xl bg-surface-2 p-3 text-sm text-ink-2 [&>svg]:mt-0.5 [&>svg]:shrink-0">
        <Icon name="info" size={18} />
        {a.stageNote}
      </p>
    </Panel>
  );
}

function SessionLookup() {
  const { m } = useI18n();
  const a = m.admin;
  const [id, setId] = useState(lastSessionId() ?? "");
  const [view, setView] = useState<SessionView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const look = async (e?: FormEvent) => {
    e?.preventDefault();
    if (!id.trim()) return;
    setBusy(true);
    setError(null);
    try {
      setView(await api.session(id.trim()));
    } catch (err) {
      setView(null);
      setError(err instanceof ApiError && err.status === 404 ? a.notFound : err instanceof ApiError && err.code === "network_error" ? m.status.demoCopy : m.common.serverDown);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Panel title={a.session} note={a.sessionNote}>
      <form onSubmit={look} className="flex flex-wrap gap-2">
        <input value={id} onChange={(e) => setId(e.target.value)} placeholder="session id" aria-label={a.session} className="min-h-12 min-w-0 flex-1 rounded-xl border border-line bg-surface px-4 font-mono" />
        <Button type="submit" variant="primary" icon="send" disabled={!id.trim() || busy}>{a.look}</Button>
      </form>
      {error && <p className="rounded-xl bg-warn-soft p-4 text-warn">{error}</p>}
      {view && (
        <div className="grid gap-4 rounded-2xl border border-line bg-surface p-5 md:grid-cols-2">
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
            <dt className="text-ink-3">{a.state}</dt><dd className="font-mono font-semibold">{view.state}</dd>
            <dt className="text-ink-3">{a.language}</dt><dd className="font-mono">{view.language}{view.language_locked ? " · locked" : ""}</dd>
            <dt className="text-ink-3">{a.form}</dt><dd className="font-mono">{view.form_id ?? "—"} / {view.service_id ?? "—"}</dd>
            <dt className="text-ink-3">{a.current}</dt><dd className="font-mono">{view.current_field ?? "—"}</dd>
            <dt className="text-ink-3">{a.progress}</dt><dd className="font-mono">{view.progress.filled} / {view.progress.required} · skipped {view.progress.skipped}</dd>
          </dl>
          <div className="grid content-start gap-2">
            <span className="label-caps">{a.values}</span>
            {Object.keys(view.values).length === 0 && <span className="text-ink-3">—</span>}
            {Object.entries(view.values).map(([k, v]) => (
              <div key={k} className="flex justify-between gap-3 border-b border-dashed border-line pb-1 font-mono text-sm">
                <span className="text-ink-3">{k}</span>
                <b className="text-pen">{String(v)}</b>
              </div>
            ))}
          </div>
        </div>
      )}
    </Panel>
  );
}
