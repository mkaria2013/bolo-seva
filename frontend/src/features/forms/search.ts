import type { FormSummary, LocalizedText } from "@/lib/contracts";

/**
 * Finding a bank form by what people type or say: "બરોડા બચત ખાતું", "BOB NEFT",
 * "मुझे बड़ौदा में खाता खोलना है". Pure functions, so they are unit-tested.
 *
 * A word counts when it is (part of) a keyword of the entry, or a keyword is part
 * of it ("બેંકમાં" contains "બેંક"). Words that say nothing about which form
 * ("મારે", "want", "है") and words every bank has ("bank", "બેંક") are ignored.
 */
export interface FormEntry {
  kind: "form";
  formId: string;
  serviceId: string;
  bankCode: string;
  bank: LocalizedText;
  title: LocalizedText;
  service: LocalizedText;
  keywords: string[];
}

export interface UpcomingEntry {
  kind: "upcoming";
  bankCode: string;
  bank: LocalizedText;
  keywords: string[];
}

export type Entry = FormEntry | UpcomingEntry;

/** Banks we have no form for yet: shown as "coming soon", never selectable. */
export const UPCOMING_BANKS: UpcomingEntry[] = [
  { code: "SBIN", en: "State Bank of India", gu: "સ્ટેટ બેંક ઓફ ઇન્ડિયા", hi: "भारतीय स्टेट बैंक", k: ["sbi", "state bank", "એસબીઆઈ", "स्टेट बैंक", "एसबीआई"] },
  { code: "HDFC", en: "HDFC Bank", gu: "એચડીએફસી બેંક", hi: "एचडीएफसी बैंक", k: ["hdfc", "એચડીએફસી", "एचडीएफसी"] },
  { code: "ICIC", en: "ICICI Bank", gu: "આઈસીઆઈસીઆઈ બેંક", hi: "आईसीआईसीआई बैंक", k: ["icici", "આઈસીઆઈસીઆઈ", "आईसीआईसीआई"] },
  { code: "PUNB", en: "Punjab National Bank", gu: "પંજાબ નેશનલ બેંક", hi: "पंजाब नेशनल बैंक", k: ["pnb", "punjab", "પંજાબ", "पंजाब"] },
  { code: "UTIB", en: "Axis Bank", gu: "એક્સિસ બેંક", hi: "एक्सिस बैंक", k: ["axis", "એક્સિસ", "एक्सिस"] },
  { code: "BKID", en: "Bank of India", gu: "બેંક ઓફ ઇન્ડિયા", hi: "बैंक ऑफ़ इंडिया", k: ["boi", "bank of india", "બેંક ઓફ ઇન્ડિયા"] },
  { code: "UBIN", en: "Union Bank of India", gu: "યુનિયન બેંક ઓફ ઇન્ડિયા", hi: "यूनियन बैंक ऑफ़ इंडिया", k: ["union", "યુનિયન", "यूनियन"] },
  { code: "CNRB", en: "Canara Bank", gu: "કેનેરા બેંક", hi: "केनरा बैंक", k: ["canara", "કેનેરા", "केनरा"] },
].map((b) => ({ kind: "upcoming", bankCode: b.code, bank: { en: b.en, gu: b.gu, hi: b.hi }, keywords: [b.en, b.gu, b.hi, ...b.k] }));

/** How people name a bank we have forms for, besides its name. */
const BANK_KEYWORDS: Record<string, string[]> = {
  BARB: ["bob", "baroda", "bank of baroda", "બરોડા", "બડૌદા", "बड़ौदा", "बड़ोदा", "बडौदा", "बडोदा", "बरोडा"],
  DEMO: ["demo", "ડેમો", "डेमो", "test"],
};

/** How people name a service, besides its label. The last words of each list are Marathi. */
const SERVICE_KEYWORDS: Record<string, string[]> = {
  savings_regular: ["savings", "saving", "account", "open", "bachat", "khatu", "બચત", "ખાતું", "ખાતુ", "બચત ખાતું", "बचत", "खाता", "खोलना", "खाते", "उघडायचे"],
  savings_minor_guardian: ["minor", "child", "kid", "daughter", "son", "સગીર", "બાળક", "દીકરી", "દીકરો", "નાબાલિગ", "नाबालिग", "बच्चा", "बेटी", "बेटा", "બચત", "बचत", "ખાતું", "खाता", "खाते", "मूल", "मुलगा", "मुलगी", "लहान"],
  ckyc_declaration: ["ckyc", "kyc", "કેવાયસી", "केवाईसी", "declaration", "ઘોષણા", "घोषणा", "केवायसी"],
  neft_transfer: ["neft", "rtgs", "transfer", "send money", "money", "પૈસા", "મોકલો", "મોકલવા", "ટ્રાન્સફર", "पैसे", "भेजना", "भेजें", "ट्रांसफर", "पाठवा", "पाठवायचे", "ट्रान्सफर"],
  demo: ["demo", "ડેમો", "डेमो", "savings", "બચત"],
};

/** Words that say nothing about which form, or that every bank has. */
const IGNORE = new Set(
  ["મારે", "મને", "છે", "માં", "નું", "ની", "નો", "ના", "કરવું", "ખોલવું", "ભરવું", "ફોર્મ", "જોઈએ", "બેંક", "બેન્ક",
    "मुझे", "है", "में", "का", "की", "के", "करना", "फॉर्म", "फ़ॉर्म", "चाहिए", "बैंक",
    "मला", "आहे", "मध्ये", "चा", "ची", "चे", "भरायचा", "भरायचे", "पाहिजे", "हवे", "बँक", "बॅंक", // Marathi
    "i", "want", "to", "a", "the", "in", "of", "for", "form", "bank", "please", "my", "need", "fill"].map(norm),
);

export function norm(text: string): string {
  return text.normalize("NFC").toLowerCase().replace(/[.,!?;:()'"।\-_/]/g, " ").replace(/\s+/g, " ").trim();
}

/** One entry per service of every form the server has. */
export function entriesFrom(forms: FormSummary[]): FormEntry[] {
  return forms.flatMap((f) =>
    f.services.map((sv) => ({
      kind: "form" as const,
      formId: f.form_id,
      serviceId: sv.id,
      bankCode: f.bank.code,
      bank: f.bank.name,
      title: f.title,
      service: sv.label,
      keywords: [
        f.bank.code,
        ...Object.values(f.bank.name),
        ...Object.values(f.title),
        ...Object.values(sv.label),
        ...(BANK_KEYWORDS[f.bank.code] ?? []),
        ...(SERVICE_KEYWORDS[sv.id] ?? []),
      ].filter((k): k is string => Boolean(k)),
    })),
  );
}

/** How many words of the query name this entry. */
export function score(query: string, entry: Entry): number {
  const words = norm(query).split(" ").filter((w) => w.length >= 2 && !IGNORE.has(w));
  const keys = entry.keywords.map(norm).flatMap((k) => [k, ...k.split(" ")]).filter((k) => k.length >= 2 && !IGNORE.has(k));
  let hits = 0;
  for (const w of words) if (keys.some((k) => k === w || k.includes(w) || (k.length >= 3 && w.includes(k)))) hits += 1;
  return hits;
}

/** The entries a query names, best first; every entry for an empty query. */
export function search<T extends Entry>(query: string, entries: T[]): T[] {
  if (!norm(query)) return entries;
  const scored = entries.map((e, i) => ({ e, i, s: score(query, e) })).filter((x) => x.s > 0);
  // Only the close matches: "બરોડા બચત ખાતું" names the savings forms; that every
  // Baroda form shares the word "બરોડા" does not make the NEFT slip an answer.
  const best = Math.max(0, ...scored.map((x) => x.s));
  return scored
    .filter((x) => x.s >= Math.max(1, best - 1))
    .sort((a, b) => b.s - a.s || a.i - b.i)
    .map((x) => x.e);
}
