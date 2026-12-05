import { useEffect, useRef, useState, type MutableRefObject } from "react";

import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import type { ConversationState } from "@/features/desk/conversation/reducer";
import { isDone } from "@/features/desk/conversation/reducer";
import { announceDelivered } from "@/features/desk/kiosk";
import { cleanAddress, newSendKey, readyChannels, sendErrorKey, spaced, type SendErrorKey } from "@/features/desk/delivery";
import { useI18n } from "@/i18n";
import { ApiError, api, type DeliveryChannel, type DeliveryStatus, type SendOutcome } from "@/lib/api";
import { lastSessionId } from "@/lib/callLog";

type Step =
  | { kind: "closed" }
  | { kind: "choose"; channel: DeliveryChannel } // the customer's own number, or another
  | { kind: "type"; channel: DeliveryChannel; typed: string; bad: boolean }
  | { kind: "check"; channel: DeliveryChannel; to: string } // read back before it is used
  | { kind: "sending"; channel: DeliveryChannel }
  | { kind: "sent"; outcome: SendOutcome }
  | { kind: "failed"; channel: DeliveryChannel; error: SendErrorKey };

/**
 * "Send to WhatsApp" and "Send by email" under the download button (plan item
 * D-4). A button shows only for a channel that is set up on this server, and
 * only once the form is confirmed.
 *
 * One step at a time, with large text: choose the customer's own number or
 * give another; another one is shown spaced out and must be agreed to before
 * anything is sent. The result stays on screen. The number or address is not
 * kept after the send and is never written to the console.
 */
export function DeliverPdf({
  conv,
  sessionRef,
  className,
}: {
  conv: ConversationState;
  sessionRef?: MutableRefObject<string | null>;
  className?: string;
}) {
  const { m } = useI18n();
  const d = m.desk.deliver;
  const [status, setStatus] = useState<DeliveryStatus | null>(null);
  const [step, setStep] = useState<Step>({ kind: "closed" });
  const sendKey = useRef(newSendKey());

  const sid = conv.mode === "live" ? (sessionRef?.current ?? lastSessionId()) : null;
  const done = isDone(conv);

  // Ask which channels work here, and again after the conversation itself sent the form.
  useEffect(() => {
    if (!sid || !done) return;
    const ctrl = new AbortController();
    api.delivery(sid, ctrl.signal).then(setStatus, () => undefined);
    return () => ctrl.abort();
  }, [sid, done, conv.messages.length]);

  const channels = readyChannels(status);
  if (!sid || !done || channels.length === 0) return null;

  const send = async (channel: DeliveryChannel, to: string | null) => {
    setStep({ kind: "sending", channel });
    try {
      const outcome = await api.sendForm(sid, channel, to, sendKey.current);
      sendKey.current = newSendKey(); // the next send is a new one
      setStep({ kind: "sent", outcome });
      if (outcome.ok) announceDelivered(); // kiosk mode: the customer has the PDF, the desk may clear soon
      api.delivery(sid).then(setStatus, () => undefined);
    } catch (err) {
      const error = err instanceof ApiError ? sendErrorKey(err.status, err.code) : "noServer";
      setStep({ kind: "failed", channel, error });
    }
  };

  const open = (channel: DeliveryChannel) =>
    setStep(channel === "whatsapp" ? { kind: "choose", channel } : { kind: "type", channel, typed: "", bad: false });

  const lastSent = [...(status?.deliveries ?? [])].reverse().find((x) => x.ok);

  return (
    <div className={className}>
      {step.kind === "closed" && (
        <div className="grid gap-2">
          {channels.map((channel) => (
            <Button key={channel} variant="secondary" size="lg" icon="send" onClick={() => open(channel)} className="w-full py-2 text-center leading-tight">
              {channel === "whatsapp" ? d.whatsapp : d.email}
            </Button>
          ))}
          {lastSent && (
            <p className="text-sm text-ink-2">
              {d.alreadySent.replace("{to}", lastSent.masked_to)}
            </p>
          )}
        </div>
      )}

      {step.kind === "choose" && (
        <Panel title={d.whoTitle}>
          <Button variant="primary" size="lg" onClick={() => void send(step.channel, null)} className="w-full py-2 leading-tight">
            {d.ownNumber}
          </Button>
          <Button variant="secondary" size="lg" onClick={() => setStep({ kind: "type", channel: step.channel, typed: "", bad: false })} className="w-full py-2 leading-tight">
            {d.otherNumber}
          </Button>
          <Cancel label={d.cancel} onClick={() => setStep({ kind: "closed" })} />
        </Panel>
      )}

      {step.kind === "type" && (
        <Panel title={step.channel === "whatsapp" ? d.typeNumber : d.typeEmail}>
          <form
            className="grid gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              const to = cleanAddress(step.channel, step.typed);
              setStep(to ? { kind: "check", channel: step.channel, to } : { ...step, bad: true });
            }}
          >
            <input
              autoFocus
              value={step.typed}
              onChange={(event) => setStep({ ...step, typed: event.target.value, bad: false })}
              inputMode={step.channel === "whatsapp" ? "numeric" : "email"}
              autoComplete="off"
              aria-label={step.channel === "whatsapp" ? d.typeNumber : d.typeEmail}
              aria-invalid={step.bad}
              className="min-h-14 w-full rounded-xl border border-line bg-bg px-3 font-mono text-xl tracking-wider focus:outline-none focus:ring-4 focus:ring-now"
            />
            {step.bad && (
              <p role="alert" className="text-sm font-semibold text-danger">
                {step.channel === "whatsapp" ? d.badNumber : d.badEmail}
              </p>
            )}
            <Button type="submit" variant="primary" size="lg" disabled={!step.typed.trim()} className="w-full py-2">
              {d.next}
            </Button>
          </form>
          <Cancel label={d.cancel} onClick={() => setStep({ kind: "closed" })} />
        </Panel>
      )}

      {step.kind === "check" && (
        <Panel title={d.checkTitle}>
          <p aria-label={step.to} className="rounded-xl bg-surface-2 p-3 text-center font-mono text-2xl font-bold leading-relaxed tracking-widest [overflow-wrap:anywhere]">
            {spaced(step.to)}
          </p>
          <Button variant="primary" size="lg" onClick={() => void send(step.channel, step.to)} className="w-full py-2 leading-tight">
            {d.yesSend}
          </Button>
          <Button variant="secondary" size="lg" onClick={() => setStep({ kind: "type", channel: step.channel, typed: step.to, bad: false })} className="w-full py-2 leading-tight">
            {d.change}
          </Button>
        </Panel>
      )}

      {step.kind === "sending" && (
        <div role="status" className="flex items-center gap-3 rounded-xl bg-surface-2 p-4 text-ink-2">
          <span className="h-6 w-6 animate-spin rounded-full border-[3px] border-line border-t-now" aria-hidden="true" />
          {d.sending}
        </div>
      )}

      {step.kind === "sent" && (
        <div role="status" className="grid gap-2 rounded-xl border border-ok bg-ok-soft p-3 text-left">
          <b className="flex items-center gap-2 text-base leading-snug">
            <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-ok text-white" aria-hidden="true">
              <Icon name="check" size={16} />
            </span>
            {d.sent.replace("{to}", step.outcome.masked_to)}
          </b>
          {step.outcome.password_rule && (
            <p className="text-sm text-ink-2">{step.outcome.password_rule === "dob" ? d.ruleDob : d.ruleMobile}</p>
          )}
          <Cancel label={d.close} onClick={() => setStep({ kind: "closed" })} />
        </div>
      )}

      {step.kind === "failed" && (
        <div role="alert" className="grid gap-2 rounded-xl border border-warn bg-warn-soft p-3 text-left text-sm text-warn">
          <b className="text-base leading-snug">{d.errors[step.error]}</b>
          <span className="text-ink-2">{d.downloadInstead}</span>
          <Button variant="secondary" size="lg" onClick={() => open(step.channel)} className="w-full py-2">
            {d.tryAgain}
          </Button>
          <Cancel label={d.close} onClick={() => setStep({ kind: "closed" })} />
        </div>
      )}
    </div>
  );
}

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-2 rounded-xl border border-line bg-surface p-3 text-left">
      <b className="text-base leading-snug">{title}</b>
      {children}
    </div>
  );
}

function Cancel({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} className="min-h-11 justify-self-start font-semibold underline decoration-ink/30 underline-offset-4">
      {label}
    </button>
  );
}
