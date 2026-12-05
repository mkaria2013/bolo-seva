import { useState, type ReactNode, type MutableRefObject } from "react";

import type { FormDetail } from "@/lib/contracts";
import { cx } from "@/lib/cx";
import { speak } from "@/lib/speech";
import { combText } from "@/lib/overlay";
import { Button } from "@/components/ui/Button";
import { CombCells } from "@/components/ui/CombCells";
import { Icon } from "@/components/ui/Icon";
import { Pill, type Tone } from "@/components/ui/Pill";
import { Tabs } from "@/components/ui/Tabs";
import { useToast } from "@/components/ui/Toast";
import { useI18n } from "@/i18n";
import { REQUIRED } from "@/features/desk/conversation/script";
import { fieldInfo } from "@/features/desk/conversation/fieldInfo";
import { DeliverPdf } from "@/features/desk/DeliverPdf";
import { DownloadPdf } from "@/features/desk/DownloadPdf";
import { boxStatus, helperMayType, isDone, nextStep, type Action, type BoxStatus, type ConversationState } from "@/features/desk/conversation/reducer";

export type GuideTab = "guide" | "fields" | "log";

const STATUS_TONE: Record<BoxStatus, Tone> = { ok: "ok", now: "now", todo: "neutral", skip: "off", cond: "off", sign: "off", confirm: "warn", optional: "neutral" };
const STATUS_MARK: Record<BoxStatus, string> = { ok: "✓", now: "▶", todo: "", skip: "–", cond: "?", sign: "✎", confirm: "!", optional: "+" };
const FLOW = ["GREETING", "SERVICE_PICK", "FORM_FETCH", "EXPLAIN_REQUIREMENTS", "EXPLAIN_PRODUCT", "FILLING", "FINAL_CONFIRM", "DELIVER"] as const;
/** the conversation engine's engine, step by step (live mode). */
const LIVE_FLOW = ["GREETING", "BANK_PICK", "SERVICE_PICK", "EXPLAIN_PRODUCT", "FILLING", "OPTIONAL_PICK", "SECTION_READ_BACK", "FINAL_CONFIRM", "RENDER_PDF"] as const;

function shown(field: string, v: string | undefined): string {
  if (!v) return "";
  if (field === "dob") { const [y, m, d] = v.split("-"); return `${d}/${m}/${y}`; }
  if (field === "gender") return { M: "MALE", F: "FEMALE", T: "THIRD GENDER" }[v] ?? v;
  if (field === "mobile") return `${v.slice(0, 5)} ${v.slice(5)}`;
  return v;
}

/** Validate a helper's fix before asking the customer. Returns an error message, or null. */
function validate(field: string, raw: string, msgs: { mobile: string; date: string; gender: string }): { value: string } | { error: string } {
  const v = raw.trim();
  if (field === "full_name") return { value: v.toUpperCase().slice(0, 24) };
  if (field === "mobile") { const d = v.replace(/\D/g, ""); return d.length === 10 ? { value: d } : { error: msgs.mobile }; }
  if (field === "dob") return /^\d{4}-\d{2}-\d{2}$/.test(v) ? { value: v } : { error: msgs.date };
  if (field === "gender") { const g = v.toUpperCase(); return ["M", "F", "T"].includes(g) ? { value: g } : { error: msgs.gender }; }
  return { value: v };
}

function Card({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cx("grid gap-3 rounded-2xl border border-line bg-surface p-4", className)}>{children}</div>;
}

function FlowCard({ conv }: { conv: ConversationState }) {
  const { m, digits } = useI18n();
  const live = conv.mode === "live";
  const steps = live ? m.desk.liveFlow : m.desk.flow;
  const idx = live ? LIVE_FLOW.indexOf(conv.state as (typeof LIVE_FLOW)[number]) : FLOW.indexOf(conv.state as (typeof FLOW)[number]);
  return (
    <Card>
      <b>{m.desk.guide.flowTitle}</b>
      <ol className="grid gap-1">
        {steps.map((label, i) => (
          <li key={i} className={cx("grid grid-cols-[26px_minmax(0,1fr)] items-center gap-2 text-sm", i < idx ? "text-ink-2" : i === idx ? "font-bold text-ink" : "text-ink-3")}>
            <span className={cx("grid h-6 w-6 place-items-center rounded-full border font-mono text-[.7rem]", i < idx ? "border-transparent bg-ok-soft text-ok" : i === idx ? "border-now bg-now text-white" : "border-line")}>
              {i < idx ? "✓" : digits(i + 1)}
            </span>
            {label}
          </li>
        ))}
      </ol>
    </Card>
  );
}

function FactsCard({ conv }: { conv: ConversationState }) {
  const { m, code } = useI18n();
  const f = m.desk.facts;
  return (
    <Card>
      <div className="flex items-center justify-between gap-2">
        <b className="min-w-0">{f.title}</b>
        <button type="button" onClick={() => speak(f.speech, code)} aria-label={m.common.readAloud} className="grid h-11 w-11 shrink-0 place-items-center rounded-full border border-line"><Icon name="speaker" size={18} /></button>
      </div>
      <div className="grid grid-cols-2 gap-2 text-sm [overflow-wrap:anywhere]">
        <div className="rounded-xl border border-line p-2.5"><small className="label-caps">{f.interest}</small><b className="block">{f.interestValue}</b><span className="text-xs text-ink-3">{f.interestNote}</span></div>
        <div className="rounded-xl border border-line p-2.5"><small className="label-caps">{f.minBalance}</small><b className="block">{f.minBalanceValue}</b><span className="text-xs text-ink-3">{f.minBalanceNote}</span></div>
        <div className="col-span-2 rounded-xl border border-line p-2.5"><small className="label-caps">{f.card}</small><b className="block">{conv.card ? f.cardChosen : f.cardNotChosen}</b><span className="text-xs text-ink-3">{conv.card ? f.cardFee : f.cardFees}</span></div>
      </div>
      <small className="text-ink-3">{f.source}</small>
    </Card>
  );
}

function GuideTabView({ conv, form, picked, onFollow, act, sessionRef }: { conv: ConversationState; form: FormDetail | null; picked: string | null; onFollow: () => void; act: (a: Action) => void; sessionRef?: MutableRefObject<string | null> }) {
  const { m, pick, code, fmt, lang } = useI18n();
  const g = m.desk.guide;
  if (isDone(conv)) {
    return (
      <>
        <Card>
          <b>{g.nextSteps}</b>
          <ol className="grid list-decimal gap-1.5 pl-5">{g.steps.map((s) => <li key={s}>{s}</li>)}</ol>
          <DownloadPdf conv={conv} sessionRef={sessionRef} />
          {/* Shows nothing unless WhatsApp or email is set up on this server. */}
          <DeliverPdf conv={conv} sessionRef={sessionRef} />
        </Card>
        {conv.mode === "demo" && <FactsCard conv={conv} />}
      </>
    );
  }
  const id = conv.fetch === 3 ? picked ?? conv.current : null;
  const field = id ? form?.fields.find((f) => f.id === id) : undefined;
  const info = id ? fieldInfo(id, field, form?.form_id) : undefined;
  if (!id || !info || !field) {
    return (
      <>
        <FlowCard conv={conv} />
        {conv.mode === "demo" && (conv.state === "EXPLAIN_PRODUCT" || conv.card) ? <FactsCard conv={conv} /> : <Card><b>{g.title}</b><p className="text-ink-3">{conv.fetch === 3 ? g.tapBox : g.beforeForm}</p></Card>}
      </>
    );
  }
  const status = boxStatus(conv, id, form);
  const plan: readonly string[] = (conv.mode === "live" && form && conv.serviceId ? form.services[conv.serviceId]?.require : undefined) ?? REQUIRED;
  const n = plan.indexOf(id) + 1;
  const value = conv.values[id];
  const example = value != null ? combText(field, value) : info.example ?? "";
  const cells = field.placement.type === "comb" ? field.placement.cells : 0;
  return (
    <>
      <div key={id} className="pop-in">
          <Card>
            <div className="flex flex-wrap items-center gap-2">
              <Pill tone={STATUS_TONE[status]}>{m.desk.status[status]}</Pill>
              {n > 0 && <span className="text-sm text-ink-3">{fmt(m.desk.box, { n, total: plan.length })}</span>}
              {picked && picked !== conv.current && conv.current && <button type="button" onClick={onFollow} className="ml-auto min-h-11 rounded-lg border border-line px-3 text-sm">{g.backToCurrent}</button>}
            </div>
            <div className="flex items-center justify-between gap-2">
              <b className="min-w-0 text-lg leading-snug [overflow-wrap:anywhere]">{pick(field.label)}{lang !== "en" && <small className="ml-1.5 font-normal text-ink-3">· {field.label.en}</small>}</b>
              <button type="button" onClick={() => speak(`${pick(field.label)}. ${pick(info.what)} ${pick(info.why)}`, code)} aria-label={m.common.readAloud} className="grid h-11 w-11 shrink-0 place-items-center rounded-full border border-line"><Icon name="speaker" size={18} /></button>
            </div>
            <dl className="grid gap-2">
              {[[g.what, info.what], [g.why, info.why], [g.print, info.print]].map(([t, v], i) => (
                <div key={i}><dt className="label-caps">{t as string}</dt><dd className="leading-relaxed [overflow-wrap:anywhere]">{pick(v as never)}</dd></div>
              ))}
            </dl>
            {cells > 0 && (
              <div className="grid gap-1">
                <small className="text-ink-3">{value != null ? g.onFormNow : m.common.example}</small>
                <CombCells text={example} cells={cells} cellClassName="text-[clamp(.5rem,1vw,.8rem)]" />
              </div>
            )}
            {info.tip && <p className="flex gap-2 rounded-xl bg-surface-2 p-2.5 text-sm text-ink-2"><Icon name="info" size={18} className="shrink-0" /><span className="min-w-0">{pick(info.tip)}</span></p>}
            {id === conv.current && !conv.explainOn && (
              <Button icon="info" size="sm" className="!min-h-11" onClick={() => act({ type: "showExplain", field: id, by: "helper" })}>{g.showCustomer}</Button>
            )}
          </Card>
      </div>
      <FlowCard conv={conv} />
    </>
  );
}

function FieldsTabView({ conv, form, onPick, act, send }: { conv: ConversationState; form: FormDetail | null; onPick: (id: string) => void; act: (a: Action) => void; send?: (text: string, source: "typed" | "voice") => void }) {
  const { m, pick } = useI18n();
  const toast = useToast();
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const d = m.desk;
  if (!form || conv.fetch !== 3) return <Card><p className="text-ink-3">{d.guide.beforeForm}</p></Card>;
  const canType = helperMayType(conv);
  // Continuation lines hold the rest of another box (the address on 3 lines): not listed on their own.
  const continuations = new Set(form.fields.flatMap((f) => f.render.wrap_to ?? []));
  const nextAnswer = pick(nextStep(conv)?.user);
  return (
    <>
      {/* A size container: on a narrow panel (every phone, the laptop's third column) the
          Change / Add / Fix buttons go under the box's name instead of squeezing it. */}
      <div className="overflow-hidden rounded-2xl border border-line bg-surface [container-type:inline-size]">
        <ul>
          {form.fields.filter((f) => !continuations.has(f.id)).map((f) => {
            const status = boxStatus(conv, f.id, form);
            const value = conv.pending?.field === f.id ? conv.pending.value : conv.values[f.id];
            const editable = conv.mode === "demo" && (REQUIRED as readonly string[]).includes(f.id) && conv.values[f.id] != null && !conv.pending && !isDone(conv);
            // C4.1, live: "<box> બદલો" is a correction the engine understands; it asks the customer again.
            const changeable = conv.mode === "live" && !!send && conv.values[f.id] != null && !conv.pending;
            const addable = conv.mode === "live" && !!send && status === "optional";
            const wide = addable || changeable || (editable && editing !== f.id);
            return (
              <li key={f.id} className={cx("grid grid-cols-[28px_minmax(0,1fr)_auto] items-center gap-x-3 gap-y-2 border-t border-line px-3 py-3 first:border-t-0 [@container(min-width:360px)]:px-4", status === "now" && "bg-now-soft", status === "confirm" && "bg-warn-soft")}>
                <span className={cx("grid h-6 w-6 place-items-center rounded-full text-xs font-bold", status === "ok" && "bg-ok-soft text-ok", status === "now" && "bg-now text-white", status === "confirm" && "bg-warn text-white", status === "todo" && "border border-dashed border-ink-3", ["skip", "cond", "sign"].includes(status) && "bg-surface-2 text-ink-3")}>{STATUS_MARK[status]}</span>
                <div className="min-w-0">
                  <div className="text-sm text-ink-3 [overflow-wrap:anywhere]">{pick(f.label)}</div>
                  <div className={cx("[overflow-wrap:anywhere]", value ? "font-mono font-semibold text-pen" : "text-ink-3")}>{value ? shown(f.id, value) : d.status[status]}</div>
                </div>
                <span className={cx("flex flex-wrap justify-end gap-1.5", wide && "[@container(max-width:399px)]:col-span-2 [@container(max-width:399px)]:col-start-2 [@container(max-width:399px)]:justify-start")}>
                  <button type="button" onClick={() => onPick(f.id)} aria-label={`${d.explain}: ${pick(f.label)}`} className="grid h-11 w-11 place-items-center rounded-lg border border-line"><Icon name="info" size={18} /></button>
                  {addable && (
                    <button
                      type="button"
                      onClick={() => {
                        send(`${pick(f.label)} ${d.addWord}`, "typed");
                        toast(d.addAsked);
                      }}
                      className="inline-flex min-h-11 items-center gap-1 rounded-lg border border-ok/50 px-3 text-sm font-semibold text-ok"
                    >
                      <Icon name="plus" size={14} />
                      {d.addBox}
                    </button>
                  )}
                  {changeable && (
                    <button
                      type="button"
                      onClick={() => {
                        send?.(`${pick(f.label)} ${d.changeWord}`, "typed");
                        toast(d.changeAsked);
                      }}
                      className="inline-flex min-h-11 items-center gap-1 rounded-lg border border-line px-3 text-sm"
                    >
                      <Icon name="edit" size={14} />
                      {d.changeBox}
                    </button>
                  )}
                  {editable && editing !== f.id && (
                    <button type="button" onClick={() => { setEditing(f.id); setDraft(conv.values[f.id] ?? ""); }} className="inline-flex min-h-11 items-center gap-1 rounded-lg border border-line px-3 text-sm"><Icon name="edit" size={14} />{d.fix}</button>
                  )}
                </span>
                {editing === f.id && (
                  <form
                    className="col-span-3 flex flex-wrap gap-2"
                    onSubmit={(e) => {
                      e.preventDefault();
                      const r = validate(f.id, draft, { mobile: d.mobileDigits, date: d.dateFormat, gender: d.genderCodes });
                      if ("error" in r) return toast(r.error);
                      setEditing(null);
                      act({ type: "helperFix", field: f.id, value: r.value });
                      toast(d.askedToConfirm);
                    }}
                  >
                    <input autoFocus value={draft} onChange={(e) => setDraft(e.target.value)} aria-label={f.label.en} className="min-h-11 min-w-[8rem] flex-1 rounded-lg border-[1.5px] border-now bg-surface px-2.5 font-mono" />
                    <button type="submit" className="min-h-11 flex-1 rounded-lg bg-ink px-3 text-sm font-semibold text-bg">{d.askCustomer}</button>
                    <button type="button" onClick={() => setEditing(null)} aria-label={d.cancel} className="grid min-h-11 w-11 place-items-center rounded-lg border border-line"><Icon name="x" size={18} /></button>
                  </form>
                )}
              </li>
            );
          })}
        </ul>
      </div>
      {conv.mode === "live" ? (
        <Card>
          <b>{d.typeFor}</b>
          <p className="flex gap-2 rounded-xl bg-surface-2 p-2.5 text-sm leading-relaxed text-ink-2">
            <Icon name="info" size={18} />
            <span className="min-w-0">{d.liveHelperNote}</span>
          </p>
        </Card>
      ) : (
      <Card>
        <b>{d.typeFor}</b>
        <div className="grid grid-cols-[minmax(0,1fr)_auto] gap-2">
          <input readOnly value={canType ? nextAnswer : ""} placeholder={d.typePlaceholder} aria-label={d.typeFor} className="min-h-11 min-w-0 rounded-xl border border-line bg-bg px-3" />
          <Button size="sm" icon="send" className="!min-h-11" disabled={!canType} onClick={() => act({ type: "next", source: "helper" })}>{d.type}</Button>
        </div>
        <p className="flex gap-2 rounded-xl bg-surface-2 p-2.5 text-sm text-ink-2">
          <Icon name="shield" size={18} />
          <span className="min-w-0">{nextStep(conv)?.state === "DELIVER" ? d.guardFinal : d.guardType}</span>
        </p>
      </Card>
      )}
    </>
  );
}

function LogTabView({ conv }: { conv: ConversationState }) {
  const { m, pick } = useI18n();
  const who = { customer: "text-ok", helper: "text-warn", agent: "text-ink-2" } as const;
  return (
    <div className="overflow-hidden rounded-2xl border border-line bg-surface">
      <ul className="text-sm">
        {[...conv.log].reverse().map((e) => (
          <li key={e.n} className="grid grid-cols-[minmax(0,5.5rem)_minmax(0,1fr)] gap-2 border-t border-line px-3 py-2.5 first:border-t-0 min-[360px]:px-4">
            <span className={cx("font-semibold", who[e.who])}>{m.desk.who[e.who]}</span>
            <span className="[overflow-wrap:anywhere]">{pick(e.text)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function GuidePanel({ conv, form, tab, setTab, picked, setPicked, act, sessionRef, send }: { conv: ConversationState; form: FormDetail | null; tab: GuideTab; setTab: (t: GuideTab) => void; picked: string | null; setPicked: (id: string | null) => void; act: (a: Action) => void; sessionRef?: MutableRefObject<string | null>; send?: (text: string, source: "typed" | "voice") => void }) {
  const { m } = useI18n();
  return (
    <section aria-label={m.desk.title} className="flex h-full min-h-0 flex-1 flex-col bg-bg">
      <Tabs<GuideTab>
        className="shrink-0 overflow-x-auto overscroll-x-contain [&>[role=tab]]:min-h-11 [&>[role=tab]]:min-w-max"
        value={tab}
        onChange={setTab}
        items={[
          { key: "guide", label: m.desk.tabs.guide },
          { key: "fields", label: m.desk.tabs.fields, badge: Boolean(conv.pending) },
          { key: "log", label: m.desk.tabs.log },
        ]}
      />
      {/* auto-rows-max: each card keeps its full height. Without it a card with
          overflow-hidden (All boxes, Log) shrank to the space left and its rows were cut off, so
          this area had nothing to scroll. */}
      <div className="grid min-h-0 flex-1 auto-rows-max grid-cols-[minmax(0,1fr)] content-start gap-3 overflow-y-auto overflow-x-hidden overscroll-contain p-3 pb-[max(.75rem,env(safe-area-inset-bottom))] min-[360px]:gap-4 min-[360px]:p-4 min-[360px]:pb-[max(1rem,env(safe-area-inset-bottom))]">
        {tab === "guide" && <GuideTabView sessionRef={sessionRef} conv={conv} form={form} picked={picked} onFollow={() => setPicked(null)} act={act} />}
        {tab === "fields" && <FieldsTabView conv={conv} form={form} onPick={(id) => { setPicked(id); setTab("guide"); }} act={act} send={send} />}
        {tab === "log" && <LogTabView conv={conv} />}
      </div>
    </section>
  );
}
