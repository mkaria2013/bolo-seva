import type { FormDetail, FormSummary, LanguageCode, LocalizedText, SessionCreated, SessionView, TurnResponse } from "@/lib/contracts";
import {
  labelOf, initialState, log, reducer as demoReducer, say, type Action, type ConversationState, type Source,
} from "@/features/desk/conversation/reducer";

/**
 * The live conversation: the conversation engine's engine (POST /api/sessions, /turn) drives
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
  /** The form packs on the server, for the bank and service buttons. */
  | { type: "liveForms"; forms: FormSummary[] }
  /** The session as the engine sees it: which form and service were chosen. */
  | { type: "liveSession"; view: SessionView }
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
        forms: s.forms,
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
      let next: ConversationState = { ...s, state: r.state, language: r.language, progress: r.progress, justFilled: null };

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

      // The form opens when the engine has chosen one (liveSession), not before.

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
          // The label from the form pack, so every bank's form reads right (not "applicant_first_name").
          const l = labelOf(next, current);
          next = say(next, {
            who: "agent",
            text: { gu: `ખાનું: ${l.gu}`, en: `Box: ${l.en}`, hi: `खाना: ${l.hi ?? l.en}` },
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
    case "liveForms":
      return { ...s, forms: a.forms };
    case "liveSession": {
      const { form_id, service_id, bank_code, spelling_field, last_heard, product_stage, optional_fields, delivery_open } = a.view;
      const next = { ...s, deliveryOpen: delivery_open === true, bankCode: bank_code ?? null, formId: form_id, serviceId: service_id, spelling: spelling_field ?? null, lastHeard: last_heard ?? null, productStage: product_stage ?? null, optionalFields: optional_fields ?? [] };
      // Open the form pane as soon as the engine knows which form it is.
      return form_id && s.fetch !== 3 ? { ...next, fetch: 3 } : next;
    }
    case "liveLanguage":
      return log({ ...s, language: a.language }, "helper", { gu: `ભાષા બદલી: ${a.language}`, en: `Language set: ${a.language}`, hi: `भाषा बदली: ${a.language}` });
    case "reset":
      return { ...liveInitial, forms: s.forms, explainOn: s.explainOn };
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

type Sample = Record<"gu" | "en" | "hi" | "mr", string>;
const YES: Sample = { gu: "હા", en: "Yes", hi: "हाँ", mr: "हो" };
const NO: Sample = { gu: "ના", en: "No", hi: "नहीं", mr: "नाही" };
const MAKE_IT: Sample = { gu: "હા, ફોર્મ બનાવો", en: "Yes, make the form", hi: "हाँ, फ़ॉर्म बनाओ", mr: "हो, फॉर्म बनवा" };
/** One answer, the same in every language (numbers, and free text the PDF prints in Latin capitals). */
const all = (t: string): Sample => ({ gu: t, en: t, hi: t, mr: t });

/**
 * Example answers, in forms the engine accepts (tested 30 Nov against both packs).
 * Free text in Gujarati is fine: the engine stores it in Latin capitals for the
 * form ("12 ગાંધી રોડ" → "12 GANDHI ROD") and reads both back to the customer.
 */
const FIELD_SAMPLES: Record<string, Sample[]> = {
  full_name: [{ gu: "રમેશભાઈ પટેલ", en: "Ramesh Patel", hi: "रमेश पटेल", mr: "सुप्रिया देशपांडे" }],
  dob: [{ gu: "17 એપ્રિલ 1991", en: "17 April 1991", hi: "17 अप्रैल 1991", mr: "17 एप्रिल 1991" }],
  gender: [{ gu: "પુરુષ", en: "Male", hi: "पुरुष", mr: "पुरुष" }, { gu: "સ્ત્રી", en: "Female", hi: "स्त्री", mr: "स्त्री" }],
  mobile: [all("9876543210")],
  // The NEFT slip asks the amount once; the words are printed from it.
  amount: [{ gu: "પચીસ હજાર", en: "25000", hi: "पच्चीस हज़ार", mr: "पंचवीस हजार" }],
  // Bank of Baroda account opening form
  applicant_first_name: [{ gu: "રમેશ", en: "Ramesh", hi: "रमेश", mr: "सुप्रिया" }],
  applicant_last_name: [{ gu: "પટેલ", en: "Patel", hi: "पटेल", mr: "देशपांडे" }],
  father_first_name: [{ gu: "મહેશ", en: "Mahesh", hi: "महेश", mr: "रमेश" }],
  father_last_name: [{ gu: "પટેલ", en: "Patel", hi: "पटेल", mr: "देशपांडे" }],
  address_line_1: [{ gu: "12 ગાંધી રોડ", en: "12 Gandhi Road", hi: "12 गांधी रोड", mr: "12 टिळक रोड" }],
  city_state: [{ gu: "અમદાવાદ, ગુજરાત", en: "Ahmedabad, Gujarat", hi: "अहमदाबाद, गुजरात", mr: "पुणे, महाराष्ट्र" }],
  // The permanent and communication address: "same as the current one" fills the block.
  // Marathi: "हो, तोच" is read as a yes, which the engine takes as "the same" today.
  perm_line_1: [{ gu: "એ જ", en: "Same", hi: "वही", mr: "हो, तोच" }],
  comm_line_1: [{ gu: "એ જ", en: "Same", hi: "वही", mr: "हो, तोच" }],
  // A Pune PIN code for Marathi, so it agrees with the sample city above.
  address_pincode: [{ ...all("388001"), mr: "411030" }],
  marital_status: [{ gu: "પરિણીત", en: "Married", hi: "विवाहित", mr: "विवाहित" }, { gu: "અપરિણીત", en: "Single", hi: "अविवाहित", mr: "अविवाहित" }],
  // The Bank of Baroda form ticks one column; these answers each pick one (the engine's synonyms).
  occupation: [
    { gu: "ખેડૂત", en: "Farmer", hi: "किसान", mr: "शेतकरी" },
    { gu: "નોકરી", en: "Salaried", hi: "नौकरी", mr: "नोकरी" },
    { gu: "ગૃહિણી", en: "Housewife", hi: "गृहिणी", mr: "गृहिणी" },
    { gu: "વિદ્યાર્થી", en: "Student", hi: "विद्यार्थी", mr: "विद्यार्थी" },
  ],
  annual_income: [{ gu: "દોઢ લાખ", en: "1,50,000", hi: "डेढ़ लाख", mr: "दीड लाख" }],
};

const short = (lang: LanguageCode | null): "gu" | "en" | "hi" | "mr" =>
  lang === "en-IN" ? "en" : lang === "hi-IN" ? "hi" : lang === "mr-IN" ? "mr" : "gu";

/** One-tap answers for what the engine is asking now. The customer can always speak or type instead. */
/** Branch areas, as the engine understands them (Bank of Baroda's minimum balance depends on it). */
const AREA = {
  city: { gu: "મોટું શહેર", en: "City or metro", hi: "बड़ा शहर", mr: "मोठे शहर" },
  town: { gu: "નાનું શહેર", en: "Small town", hi: "छोटा शहर", mr: "छोटे शहर" },
  village: { gu: "ગામ", en: "Village", hi: "गाँव", mr: "गाव" },
} as const;

/** More choices than this are a list to read, not buttons to tap. */
const MAX_CHOICE_BUTTONS = 6;

/**
 * The answers offered as buttons under the chat. `form` is the form on screen:
 * with it, a box that has fixed choices (marital status, occupation, any choice
 * on any form) offers exactly those choices, so the customer can tap one or say it.
 */
export function liveSuggestions(s: ConversationState, form?: Pick<FormDetail, "fields"> | null): string[] {
  const l = short(s.language);
  if (s.state === "GREETING" || s.state === "CONSENT" || s.state === "SECTION_READ_BACK") return [YES[l], NO[l]];
  // The engine matches the bank's full name from its pack, so offer exactly that.
  // One button per bank: a bank can have several forms (Bank of Baroda has three).
  if (s.state === "BANK_PICK") {
    const seen = new Set<string>();
    return s.forms.filter((f) => !seen.has(f.bank.code) && seen.add(f.bank.code)).map((f) => f.bank.name[l] ?? f.bank.name.en);
  }
  // The chosen form's services, or every service of the chosen bank's forms.
  if (s.state === "SERVICE_PICK") {
    const forms = s.formId ? s.forms.filter((f) => f.form_id === s.formId) : s.forms.filter((f) => f.bank.code === s.bankCode);
    return forms.flatMap((f) => f.services.map((sv) => sv.label[l] ?? sv.label.en));
  }
  if (s.state === "FINAL_CONFIRM") return [MAKE_IT[l], NO[l]];
  // "Anything else to fill?": the first few optional boxes by name, and "no".
  if (s.state === "OPTIONAL_PICK") {
    return [NO[l], ...s.optionalFields.slice(0, 4).map((id) => s.labels[id]?.[l] ?? s.labels[id]?.en ?? id)];
  }
  // The account, before the form: where the branch is, then "open this account?".
  if (s.state === "EXPLAIN_PRODUCT") {
    if (s.productStage === "area") return [AREA.city[l], AREA.town[l], AREA.village[l]];
    return [YES[l], NO[l]];
  }
  if (s.state === "FILLING") {
    if (s.heard) return [YES[l], NO[l]];
    if (s.spelling) return []; // spelling a name: sample answers would be wrong here
    const field = s.current ? form?.fields.find((f) => f.id === s.current) : undefined;
    if (field?.type === "bool") return [YES[l], NO[l]];
    if (field?.type === "enum" && field.options) {
      // The form's own choices, in its own order: the same words the agent says.
      const choices = Object.values(field.options).map((label) => label[l] ?? label.en);
      if (choices.length >= 2 && choices.length <= MAX_CHOICE_BUTTONS) return choices;
    }
    return (s.current && FIELD_SAMPLES[s.current]?.map((x) => x[l])) || [];
  }
  return [];
}
