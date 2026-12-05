import { useCallback, useEffect, useRef, useState } from "react";

import { Link } from "@/app/router";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { LangSwitch } from "@/components/ui/LangSwitch";
import { Logo } from "@/components/ui/Logo";
import { useI18n } from "@/i18n";
import { cx } from "@/lib/cx";
import {
  HASH_MARK,
  extractCode,
  humanizeFieldId,
  verifyCode,
  type CodeValue,
  type VerifiedPayload,
  type VerifyFailure,
} from "@/lib/verifyCode";

/**
 * The public demo key (backend app/forms/verify_qr.py, load_key). It is fixed,
 * so a demo sheet still checks when the server cannot be reached.
 */
const DEMO_PUBLIC_KEY = "PVt25yqUwCeuhCshJH_scQSEuPTyADUsbhHM16yI58g";

interface FieldInfo {
  label: string;
  page: number;
}

type State =
  | { kind: "idle" }
  | { kind: "busy" }
  | { kind: "ok"; payload: VerifiedPayload; humanCode: string; fields: Record<string, FieldInfo> }
  | { kind: "fail"; reason: VerifyFailure };

/** The key this server signs with. Null when the server cannot be reached. */
async function servedKey(): Promise<string | null> {
  try {
    const response = await fetch("/api/verify/public-key");
    if (!response.ok) return null;
    const body = (await response.json()) as { public_key?: unknown };
    return typeof body.public_key === "string" ? body.public_key : null;
  } catch {
    return null;
  }
}

/** English labels and page numbers for the form's boxes. Only the form id is sent, never a value. */
async function fieldInfo(formId: string): Promise<Record<string, FieldInfo>> {
  try {
    const response = await fetch(`/api/forms/${encodeURIComponent(formId)}`);
    if (!response.ok) return {};
    const body = (await response.json()) as { fields?: { id: string; page: number; label?: { en?: string } }[] };
    const out: Record<string, FieldInfo> = {};
    for (const f of body.fields ?? []) out[f.id] = { label: f.label?.en ?? humanizeFieldId(f.id), page: f.page };
    return out;
  } catch {
    return {};
  }
}

/**
 * Branch Verify (plan item N1). A bank clerk scans the QR on the last page of a
 * Bolo Seva form; the phone opens this page with the signed code after "#".
 * The signature is checked here, in the browser. The code is never uploaded and
 * never written to the console: it holds a person's form values.
 */
export default function VerifyPage() {
  const { m, fmt } = useI18n();
  const [state, setState] = useState<State>({ kind: "idle" });
  const [text, setText] = useState("");
  const [copied, setCopied] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);

  const run = useCallback(async (input: string) => {
    const code = extractCode(input);
    if (!code) {
      setState({ kind: "fail", reason: "bad_format" });
      return;
    }
    setState({ kind: "busy" });
    const served = await servedKey();
    const keys = [...new Set([served, DEMO_PUBLIC_KEY].filter((k): k is string => Boolean(k)))];
    let failure: VerifyFailure = "bad_signature";
    for (const key of keys) {
      const result = await verifyCode(code, key);
      if (result.ok) {
        const fields = await fieldInfo(result.payload.f);
        setState({ kind: "ok", payload: result.payload, humanCode: result.humanCode, fields });
        return;
      }
      failure = result.reason;
      if (result.reason !== "bad_signature") break;
    }
    setState({ kind: "fail", reason: failure });
  }, []);

  // A phone camera opens "/verify#BS1:...". Check it at once, then take the
  // code out of the address bar so it does not stay in the browser history.
  useEffect(() => {
    const hash = window.location.hash.slice(1);
    if (!hash) return;
    window.history.replaceState(null, "", window.location.pathname);
    void run(hash);
  }, [run]);

  useEffect(() => {
    if (state.kind === "ok" || state.kind === "fail") heading.current?.focus();
  }, [state.kind]);

  const show = (value: CodeValue): string => {
    if (typeof value === "boolean") return value ? m.verify.yes : m.verify.no;
    if (typeof value === "string" && value.startsWith(HASH_MARK)) return m.verify.hashed;
    return String(value);
  };

  const rows =
    state.kind === "ok"
      ? Object.entries(state.payload.d).map(([id, value]) => ({
          id,
          label: state.fields[id]?.label ?? humanizeFieldId(id),
          page: state.fields[id]?.page,
          value: show(value),
        }))
      : [];

  const copy = async () => {
    if (state.kind !== "ok") return;
    const lines = rows.map((r) => `${r.label}: ${r.value}`);
    try {
      await navigator.clipboard.writeText(lines.join("\n"));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  const reset = () => {
    setText("");
    setState({ kind: "idle" });
  };

  const failText = (reason: VerifyFailure): { title: string; body: string } => {
    if (reason === "bad_format") return { title: m.verify.invalid, body: m.verify.badFormat };
    if (reason === "unsupported") return { title: m.verify.invalid, body: m.verify.unsupported };
    return { title: m.verify.invalid, body: m.verify.invalidBody };
  };

  return (
    <div className="min-h-dvh bg-bg text-ink">
      <header className="page-x flex items-center gap-3 py-3">
        <Link to="/" aria-label={m.nav.home} className="mr-auto inline-flex min-h-12 items-center">
          <Logo />
        </Link>
        <LangSwitch />
      </header>

      <main className="page-x grid max-w-3xl grid-cols-1 gap-6 pb-[max(1.5rem,env(safe-area-inset-bottom,0px))] pt-4 sm:py-8">
        <div className="grid gap-2">
          <h1 className="font-display text-[clamp(1.5rem,6vw,1.875rem)] font-bold leading-tight">{m.verify.title}</h1>
          <p className="text-ink-2">{m.verify.intro}</p>
        </div>

        {state.kind === "busy" && (
          <div role="status" className="flex items-center gap-3 rounded-2xl bg-surface-2 p-4 text-ink-2">
            <span className="h-7 w-7 animate-spin rounded-full border-[3px] border-line border-t-now" aria-hidden="true" />
            {m.verify.checking}
          </div>
        )}

        {state.kind === "ok" && (
          <section aria-live="polite" className="grid gap-5">
            <div className="pop-in grid gap-2 rounded-3xl border-2 border-ok bg-ok-soft p-5 sm:p-7">
              <div className="flex items-start gap-3">
                <span className="grid h-12 w-12 shrink-0 place-items-center rounded-full bg-ok text-white">
                  <Icon name="check" />
                </span>
                <div className="grid min-w-0 gap-1">
                  <h2 ref={heading} tabIndex={-1} className="font-display text-2xl font-bold leading-tight outline-none">
                    {m.verify.valid}
                  </h2>
                  <p className="text-ink-2">{m.verify.validBody}</p>
                </div>
              </div>
            </div>

            {state.payload.demo && (
              <p className="flex items-start gap-2 rounded-2xl border border-warn bg-warn-soft p-3 font-semibold leading-snug text-warn">
                {m.verify.demoKey}
              </p>
            )}
            {state.payload.auto && (
              <p className="flex items-start gap-2 rounded-2xl border border-warn bg-warn-soft p-3 font-semibold leading-snug text-warn">
                {m.verify.autoMapped}
              </p>
            )}

            <dl className="grid gap-2 rounded-2xl border border-line p-3.5 text-sm sm:grid-cols-2">
              <Meta label={m.verify.form} value={state.payload.f} />
              {state.payload.s && <Meta label={m.verify.service} value={state.payload.s} />}
              <Meta label={m.verify.generated} value={new Date(state.payload.t).toLocaleString()} />
              <Meta label={m.verify.checkCode} value={state.humanCode} hint={m.verify.checkCodeHint} mono />
            </dl>

            <div className="grid gap-3 rounded-3xl border border-line bg-surface p-4 shadow-card sm:p-6">
              <h3 className="label-caps">{m.verify.values}</h3>
              <ul className="grid gap-2">
                {rows.map((row) => (
                  <li key={row.id} className="grid gap-0.5 rounded-2xl bg-surface-2 p-3">
                    <span className="text-sm text-ink-2 [overflow-wrap:anywhere]">
                      {row.label}
                      {row.page ? <span className="text-ink-3"> · {fmt(m.verify.page, { n: row.page })}</span> : null}
                    </span>
                    <span className="font-mono text-lg leading-snug [overflow-wrap:anywhere]">{row.value}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="grid gap-2 sm:grid-cols-2">
              <Button variant="primary" size="lg" onClick={() => void copy()}>
                {copied ? m.verify.copied : m.verify.copy}
              </Button>
              <Button variant="secondary" size="lg" onClick={reset}>
                {m.verify.again}
              </Button>
            </div>
          </section>
        )}

        {state.kind === "fail" && (
          <div
            role="alert"
            className="pop-in grid gap-1 rounded-3xl border-2 border-danger bg-danger-soft p-5 text-danger sm:p-7"
          >
            <h2 ref={heading} tabIndex={-1} className="font-display text-2xl font-bold leading-tight outline-none">
              {failText(state.reason).title}
            </h2>
            <p className="font-semibold leading-snug">{failText(state.reason).body}</p>
          </div>
        )}

        {state.kind !== "ok" && state.kind !== "busy" && (
          <form
            className="grid gap-3 rounded-3xl border border-line bg-surface p-4 shadow-card sm:p-6"
            onSubmit={(event) => {
              event.preventDefault();
              void run(text);
            }}
          >
            <label htmlFor="verify-code" className="font-semibold">
              {m.verify.pasteLabel}
            </label>
            <textarea
              id="verify-code"
              value={text}
              onChange={(event) => setText(event.target.value)}
              placeholder={m.verify.pastePlaceholder}
              rows={4}
              autoComplete="off"
              spellCheck={false}
              className={cx(
                "w-full rounded-2xl border border-line bg-bg p-3 font-mono text-sm [overflow-wrap:anywhere]",
                "focus:outline-none focus:ring-4 focus:ring-now",
              )}
            />
            <Button type="submit" variant="primary" size="lg" disabled={!text.trim()}>
              {m.verify.check}
            </Button>
          </form>
        )}
      </main>
    </div>
  );
}

function Meta({ label, value, hint, mono }: { label: string; value: string; hint?: string; mono?: boolean }) {
  return (
    <div className="grid min-w-0 gap-0.5">
      <dt className="text-ink-3">{label}</dt>
      <dd className={cx("[overflow-wrap:anywhere]", mono && "font-mono text-base font-semibold tracking-widest")}>{value}</dd>
      {hint ? <dd className="text-xs text-ink-3">{hint}</dd> : null}
    </div>
  );
}
