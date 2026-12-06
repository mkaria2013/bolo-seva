import type { AgentState, FormDetail, FormSummary, LanguageCode, LocalizedText, Progress } from "@/lib/contracts";
import { BLANK, CONDITIONAL, REQUIRED, SCRIPT, SIDE, SKIPPED, type CardKind, type SideKey } from "@/features/desk/conversation/script";

/**
 * The helper-desk conversation as a pure reducer. Screens only read this
 * state, so the demo engine can be swapped for the backend turn API later
 * without touching any component. Time-based effects (typing delay, form
 * fetch) live in the hook that wraps this reducer.
 */

export type Who = "customer" | "helper" | "agent";
export type Source = "voice" | "typed" | "helper";

export interface Message {
  id: number;
  who: "agent" | "user";
  text: LocalizedText;
  source?: Source;
  card?: CardKind;
  field?: string;
  value?: string;
  side?: boolean;
}

export interface LogEntry { n: number; who: Who; text: LocalizedText }

/** 0 none · 1 trying the official link · 2 using the bundled copy · 3 form open */
export type FetchPhase = 0 | 1 | 2 | 3;

export interface ConversationState {
  /** "demo": the scripted, keyless demo. "live": the conversation engine's engine through /api/sessions. */
  mode: "demo" | "live";
  step: number;
  state: AgentState;
  current: string | null;
  values: Record<string, string>;
  card: "GLOBAL" | null;
  messages: Message[];
  pending: { field: string; value: string } | null;
  corrected: boolean;
  explainOn: boolean;
  /** Box labels of the form on screen, from the form pack. Live forms are not the demo's four boxes. */
  labels: Record<string, { gu: string; en: string; hi?: string; mr?: string }>;
  fetch: FetchPhase;
  justFilled: string | null;
  log: LogEntry[];
  nextId: number;
  /** Live: a value heard but not yet confirmed with a "yes". */
  heard: string | null;
  /** Live: the form is made and the agent still asks where to send it: the answer box and the microphone stay. */
  deliveryOpen: boolean;
  /** Live: the same question failed twice, so typing is offered. */
  offerTyping: boolean;
  /** Live: failed answers per field. */
  fails: Record<string, number>;
  /** Live: the conversation language from the engine. */
  language: LanguageCode | null;
  /** Live: the form and service the engine chose (GET /api/sessions/{id}). */
  bankCode: string | null;
  /** Live: the name box being spelled after two "no"s, and the spelling the agent last read back. */
  spelling: string | null;
  /** Live: the account explanation before filling ("area" or "decide"). */
  productStage: string | null;
  /** Live: optional boxes the customer can still add (email, PAN...). */
  optionalFields: string[];
  lastHeard: string | null;
  formId: string | null;
  serviceId: string | null;
  /** Live: the engine's own count; a box counts after its "yes". */
  progress: Progress | null;
  /** Live: the form packs on the server, for the bank and service buttons. */
  forms: FormSummary[];
}

export type Action =
  | { type: "labels"; labels: ConversationState["labels"] }
  | { type: "start" }
  | { type: "next"; source: Source }
  | { type: "side"; key: SideKey }
  | { type: "fetch"; phase: FetchPhase }
  | { type: "explainOn"; on: boolean }
  | { type: "showExplain"; field: string; by: Who }
  | { type: "helperFix"; field: string; value: string }
  | { type: "answerPending"; yes: boolean }
  | { type: "reset" };

export const initialState: ConversationState = {
  mode: "demo",
  step: -1,
  state: "GREETING",
  current: null,
  values: {},
  card: null,
  messages: [],
  pending: null,
  corrected: false,
  explainOn: false,
  labels: {},
  fetch: 0,
  justFilled: null,
  log: [],
  nextId: 1,
  heard: null,
  deliveryOpen: false,
  offerTyping: false,
  fails: {},
  language: null,
  bankCode: null,
  spelling: null,
  productStage: null,
  optionalFields: [],
  lastHeard: null,
  formId: null,
  serviceId: null,
  progress: null,
  forms: [],
};

export const say = (s: ConversationState, m: Omit<Message, "id">): ConversationState => ({ ...s, messages: [...s.messages, { ...m, id: s.nextId }], nextId: s.nextId + 1 });
export const log = (s: ConversationState, who: Who, text: LocalizedText): ConversationState => ({ ...s, log: [...s.log, { n: s.log.length, who, text }] });

const boxLabel = (n: number, gu: string, en: string): LocalizedText => ({ gu: `ખાનું ${n}: ${gu}`, en: `Box ${n}: ${en}`, hi: `खाना ${n}: ${en}` });
export const LABELS: Record<string, { gu: string; en: string }> = {
  full_name: { gu: "પૂરું નામ", en: "Full Name" }, dob: { gu: "જન્મ તારીખ", en: "Date of Birth" },
  gender: { gu: "જાતિ", en: "Gender" }, mobile: { gu: "મોબાઇલ નંબર", en: "Mobile Number" },
};

/** A box's label: the form pack's, then the demo's, never the raw field id. */
export const labelOf = (s: ConversationState, id: string): { gu: string; en: string; hi?: string } =>
  s.labels[id] ?? LABELS[id] ?? { gu: id.replace(/_/g, " "), en: id.replace(/_/g, " ") };

/** "This box: <label>" in each language. */
const thisBox = (l: { gu: string; en: string; hi?: string }): LocalizedText => ({ gu: `આ ખાનું: ${l.gu}`, en: `This box: ${l.en}`, hi: `यह खाना: ${l.hi ?? l.en}` });

/** Apply step `index` of the script: state, values, the agent message, and the box explanation if enabled. */
function applyStep(s: ConversationState, index: number): ConversationState {
  const step = SCRIPT[index];
  if (!step) return s;
  let next: ConversationState = { ...s, step: index, state: step.state, justFilled: null };
  if (step.current !== undefined && step.current !== s.current) {
    next = { ...next, current: step.current };
    if (step.current && next.explainOn) {
      const n = REQUIRED.indexOf(step.current as (typeof REQUIRED)[number]) + 1;
      const l = LABELS[step.current] ?? { gu: step.current, en: step.current };
      next = say(next, { who: "agent", text: boxLabel(n, l.gu, l.en), card: "explain", field: step.current });
    }
  }
  if (step.update) next = { ...next, values: { ...next.values, ...step.update }, justFilled: Object.keys(step.update)[0] ?? null };
  if (step.set?.card) next = { ...next, card: step.set.card };
  next = say(next, { who: "agent", text: step.agent, card: step.card });
  next = log(next, "agent", step.agent);
  if (step.fetch) next = { ...next, fetch: 1 };
  return next;
}

export function reducer(s: ConversationState, a: Action): ConversationState {
  switch (a.type) {
    case "start": {
      const base = log({ ...initialState, explainOn: s.explainOn }, "customer", { gu: "સંમતિ આપી (બોલીને + ચેકબોક્સ)", en: "Gave consent (spoken + checkbox)", hi: "सहमति दी (बोलकर + चेकबॉक्स)" });
      return applyStep(base, 0);
    }
    case "next": {
      const step = SCRIPT[s.step + 1];
      if (!step || s.pending || s.fetch === 1 || s.fetch === 2) return s;
      let next = s;
      if (step.user) {
        next = say(next, { who: "user", text: step.user, source: a.source });
        next = log(next, a.source === "helper" ? "helper" : "customer", step.user);
      }
      return applyStep(next, s.step + 1);
    }
    case "side": {
      const side = SIDE[a.key];
      let next = say(s, { who: "user", text: side.user, source: "voice", side: true });
      next = log(next, "customer", side.user);
      if (a.key === "explain" && s.current) {
        const l = labelOf(s, s.current);
        next = say(next, { who: "agent", text: thisBox(l), card: "explain", field: s.current, side: true });
      } else if (side.agent) {
        next = say(next, { who: "agent", text: side.agent, card: side.card, side: true });
      }
      const here = SCRIPT[s.step];
      if (here && (a.key === "compare" || a.key === "explain")) next = say(next, { who: "agent", text: here.agent, side: true });
      return next;
    }
    case "fetch": {
      const next = { ...s, fetch: a.phase };
      if (a.phase === 2) return log(next, "agent", { gu: "સત્તાવાર લિંક ૨ સેકન્ડમાં ન ખૂલી", en: "Official link did not answer in 2 s", hi: "आधिकारिक लिंक 2 सेकंड में नहीं खुला" });
      if (a.phase === 3) return applyStep(log(next, "agent", { gu: "સાથે રાખેલી નકલ વાપરી · SHA-256 બરાબર", en: "Used the bundled copy · SHA-256 matches", hi: "साथ रखी प्रति इस्तेमाल की · SHA-256 सही" }), s.step + 1);
      return next;
    }
    case "labels":
      return { ...s, labels: a.labels };
    case "explainOn": {
      let next = { ...s, explainOn: a.on };
      if (a.on && s.current && !s.pending) {
        const l = labelOf(s, s.current);
        next = say(next, { who: "agent", text: thisBox(l), card: "explain", field: s.current, side: true });
      }
      return next;
    }
    case "showExplain": {
      const l = labelOf(s, a.field);
      const next = say(s, { who: "agent", text: thisBox(l), card: "explain", field: a.field, side: true });
      return log(next, a.by, { gu: "ગ્રાહકને ખાનાની સમજ બતાવી", en: "Showed the box explanation to the customer", hi: "ग्राहक को खाने की समझ दिखाई" });
    }
    case "helperFix": {
      if (s.values[a.field] === a.value) return s;
      const l = labelOf(s, a.field);
      let next: ConversationState = { ...s, pending: { field: a.field, value: a.value } };
      next = say(next, { who: "agent", text: { gu: `તમારા મદદગારે ${l.gu} બદલ્યું. આ બદલાવ સાચો છે?`, en: `Your helper changed the ${l.en.toLowerCase()}. Is this change correct?`, hi: `आपके सहायक ने ${l.en} बदला। क्या यह बदलाव सही है?` }, card: "pending", field: a.field, value: a.value });
      return log(next, "helper", { gu: `${l.gu} સુધાર્યું, ગ્રાહકની હા માંગી`, en: `Fixed ${l.en}, asked the customer to confirm`, hi: `${l.en} सुधारा, ग्राहक से पुष्टि माँगी` });
    }
    case "answerPending": {
      if (!s.pending) return s;
      const { field, value } = s.pending;
      let next: ConversationState = { ...s, pending: null };
      next = say(next, { who: "user", text: a.yes ? { gu: "હા, સાચું છે", en: "Yes, it's correct", hi: "हाँ, सही है" } : { gu: "ના", en: "No", hi: "नहीं" }, source: "voice" });
      if (a.yes) next = { ...next, values: { ...next.values, [field]: value }, justFilled: field, corrected: next.corrected || field === "mobile" };
      next = log(next, "customer", a.yes ? { gu: "બદલાવને હા કહી", en: "Said yes to the change", hi: "बदलाव को हाँ कहा" } : { gu: "બદલાવ નકાર્યો", en: "Rejected the change", hi: "बदलाव अस्वीकार किया" });
      const here = SCRIPT[s.step];
      return here ? say(next, { who: "agent", text: here.agent, side: true }) : next;
    }
    case "reset":
      return { ...initialState, mode: s.mode, explainOn: s.explainOn };
  }
}

/* ---------- derived helpers used by the panels ---------- */

export type BoxStatus = "ok" | "now" | "todo" | "skip" | "cond" | "sign" | "confirm" | "optional";

export function boxStatus(s: ConversationState, field: string, form?: FormDetail | null): BoxStatus {
  if (s.pending?.field === field || s.heard === field) return "confirm";
  // Live, with the form and service known: read the service's own plan.
  const svc = s.mode === "live" && form && s.serviceId ? form.services[s.serviceId] : undefined;
  if (svc) {
    const def = form?.fields.find((f) => f.id === field);
    if (def?.render.leave_blank) return "sign";
    // A box the customer added (optional) is asked and filled like any other.
    if (field === s.current) return "now";
    if (s.values[field] != null) return "ok";
    if (s.optionalFields.includes(field)) return "optional"; // may be added, not asked
    if (svc.optional?.includes(field)) return "todo"; // added: waiting for its turn
    if (svc.skip.includes(field) || field in svc.force) return "skip";
    if (svc.require.includes(field)) return "todo";
    if (field in svc.ask_only_if) return "cond";
    return "skip";
  }
  if ((REQUIRED as readonly string[]).includes(field)) return field === s.current ? "now" : s.values[field] != null ? "ok" : "todo";
  if ((SKIPPED as readonly string[]).includes(field)) return "skip";
  if ((CONDITIONAL as readonly string[]).includes(field)) return "cond";
  if ((BLANK as readonly string[]).includes(field)) return "sign";
  return "skip";
}

/** Boxes filled and confirmed. A value heard but still waiting for its "yes" does not count. */
export const filledCount = (s: ConversationState) =>
  s.mode === "live" && s.progress ? s.progress.filled : REQUIRED.filter((f) => s.values[f] != null && s.heard !== f).length;
/** Boxes this service needs: from the engine when live, the demo's four otherwise. */
export const requiredCount = (s: ConversationState) => (s.mode === "live" && s.progress ? s.progress.required : REQUIRED.length);
export const isDone = (s: ConversationState) => s.state === "DELIVER" || (s.mode === "live" && s.state === "RENDER_PDF");
export const nextStep = (s: ConversationState) => SCRIPT[s.step + 1];
/** The helper may type the next answer, except the final "yes", which only the customer may give. */
export const helperMayType = (s: ConversationState) => {
  if (s.mode === "live") return false;
  const n = nextStep(s);
  return Boolean(n?.user) && n?.state !== "DELIVER" && !s.pending && s.fetch !== 1 && s.fetch !== 2;
};
