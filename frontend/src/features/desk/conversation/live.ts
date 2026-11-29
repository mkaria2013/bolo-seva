import type { LanguageCode, LocalizedText, SessionCreated, TurnResponse } from "@/lib/contracts";
import {
  LABELS, initialState, log, reducer as demoReducer, say, type Action, type ConversationState, type Source,
} from "@/features/desk/conversation/reducer";
import { REQUIRED } from "@/features/desk/conversation/script";

/**
 * The live conversation: Person B's engine (POST /api/sessions, /turn) drives
 * the same ConversationState the screens already read, so no screen needs to
 * know which engine is running. Explanations, the log and reset are shared
 * with the demo reducer.
 */

export type LiveAction =
  | { type: "liveOpen"; res: SessionCreated }
  | { type: "liveUser"; text: string; source: Source }
  | { type: "liveReply"; res: TurnResponse }
  | { type: "liveFail"; text: LocalizedText }
  | { type: "liveLanguage"; language: LanguageCode }
  | Action;

/** The engine speaks one language at a time; show its text whatever the UI language is. */
const same = (t: string): LocalizedText => ({ gu: t, en: t, hi: t });

/** Two failed answers to the same question: offer the keyboard (B's note 10). */
const OFFER_TYPING_AFTER = 2;

export const liveInitial: ConversationState = { ...initialState, mode: "live" };

export function liveReducer(s: ConversationState, a: LiveAction): ConversationState {
  switch (a.type) {
    case "liveOpen": {
      let next: ConversationState = {
        ...liveInitial,
        explainOn: s.explainOn,
        state: a.res.state ?? "GREETING",
        language: a.res.language ?? null,
      };
      next = log(next, "customer", { gu: "સંમતિ આપી (બોલીને + ચેકબોક્સ)", en: "Gave consent (spoken + checkbox)", hi: "सहमति दी (बोलकर + चेकबॉक्स)" });
      if (a.res.agent_text) {
        next = say(next, { who: "agent", text: same(a.res.agent_text) });
        next = log(next, "agent", same(a.res.agent_text));
      }
      return next;
    }
    case "liveUser": {
      const next = say(s, { who: "user", text: same(a.text), source: a.source });
      return log(next, a.source === "helper" ? "helper" : "customer", same(a.text));
    }
    case "liveReply": {
      const r = a.res;
      const before = s.current;
      let next: ConversationState = { ...s, state: r.state, language: r.language, justFilled: null };

      // Values: shown as soon as heard; a "no" sends null and clears the box.
      const values = { ...next.values };
      let heard: string | null = null;
      for (const u of r.form_updates) {
        if (u.value === null || u.value === undefined) {
          delete values[u.field_id];
        } else {
          values[u.field_id] = String(u.value);
          next = { ...next, justFilled: u.field_id };
          if (r.needs_confirm) heard = u.field_id;
        }
      }
      next = { ...next, values, heard };

      // The form opens once the engine leaves the greeting (it picks the only form itself).
      if (r.state !== "GREETING" && next.fetch !== 3) next = { ...next, fetch: 3 };

      // The same question again with nothing heard counts as a failed answer.
      const failed = r.state === "FILLING" && r.current_field != null && r.current_field === before && r.form_updates.length === 0;
      const field = r.current_field ?? "";
      const fails = failed ? { ...next.fails, [field]: (next.fails[field] ?? 0) + 1 } : r.current_field !== before ? {} : next.fails;
      next = { ...next, fails, offerTyping: Boolean(field && (fails[field] ?? 0) >= OFFER_TYPING_AFTER) };

      // A new box: optionally show its explanation card first.
      const current = r.current_field ?? null;
      if (current !== before) {
        next = { ...next, current };
        if (current && next.explainOn) {
          const n = REQUIRED.indexOf(current as (typeof REQUIRED)[number]) + 1;
          const l = LABELS[current] ?? { gu: current, en: current };
          next = say(next, {
            who: "agent",
            text: { gu: `ખાનું ${n}: ${l.gu}`, en: `Box ${n}: ${l.en}`, hi: `खाना ${n}: ${l.en}` },
            card: "explain",
            field: current,
          });
        }
      }

      const card = r.state === "RENDER_PDF" ? "done" : r.state === "SECTION_READ_BACK" ? "summary" : undefined;
      next = say(next, { who: "agent", text: same(r.agent_text), card });
      return log(next, "agent", same(r.agent_text));
    }
    case "liveFail":
      return say(s, { who: "agent", text: a.text, side: true });
    case "liveLanguage":
      return log({ ...s, language: a.language }, "helper", { gu: `ભાષા બદલી: ${a.language}`, en: `Language set: ${a.language}`, hi: `भाषा बदली: ${a.language}` });
    case "reset":
      return { ...liveInitial, explainOn: s.explainOn };
    // Turn-taking belongs to the engine in live mode; the demo's scripted steps do not apply.
    case "start":
    case "next":
    case "fetch":
    case "helperFix":
    case "answerPending":
      return s;
    default:
      // explainOn, showExplain and side (the "what does this mean?" card) work the same in both modes.
      return demoReducer(s, a);
  }
}

/* ---------- answer suggestions for live mode ---------- */

type Sample = Record<"gu" | "en" | "hi", string>;
const YES: Sample = { gu: "હા", en: "Yes", hi: "हाँ" };
const NO: Sample = { gu: "ના", en: "No", hi: "नहीं" };
const MAKE_IT: Sample = { gu: "હા, ફોર્મ બનાવો", en: "Yes, make the form", hi: "हाँ, फ़ॉर्म बनाओ" };
/** Example answers for the demo form, in forms Person B's parsers accept (tested 29 Nov). */
const FIELD_SAMPLES: Record<string, Sample[]> = {
  full_name: [{ gu: "રમેશભાઈ પટેલ", en: "Ramesh Patel", hi: "रमेश पटेल" }],
  dob: [{ gu: "17 એપ્રિલ 1991", en: "17 April 1991", hi: "17 अप्रैल 1991" }],
  gender: [{ gu: "પુરુષ", en: "Male", hi: "पुरुष" }, { gu: "સ્ત્રી", en: "Female", hi: "स्त्री" }],
  mobile: [{ gu: "9876543210", en: "9876543210", hi: "9876543210" }],
};

const short = (lang: LanguageCode | null): "gu" | "en" | "hi" => (lang === "en-IN" ? "en" : lang === "hi-IN" ? "hi" : "gu");

/** One-tap answers for what the engine is asking now. The customer can always speak or type instead. */
export function liveSuggestions(s: ConversationState): string[] {
  const l = short(s.language);
  if (s.state === "GREETING" || s.state === "SECTION_READ_BACK") return [YES[l], NO[l]];
  if (s.state === "FINAL_CONFIRM") return [MAKE_IT[l], NO[l]];
  if (s.state === "FILLING") {
    if (s.heard) return [YES[l], NO[l]];
    return (s.current && FIELD_SAMPLES[s.current]?.map((x) => x[l])) || [];
  }
  return [];
}
