import type { FieldDef, LocalizedText } from "@/lib/contracts";
import { FIELD_INFO } from "@/features/desk/conversation/script";

export interface FieldInfo {
  what: LocalizedText;
  why: LocalizedText;
  print: LocalizedText;
  example?: string;
  tip?: LocalizedText;
}

const WHY: LocalizedText = {
  gu: "બેંક ખાતું ખોલવા માટે આ પૂછે છે.",
  en: "The bank asks for this to open the account.",
  hi: "बैंक खाता खोलने के लिए यह पूछता है।",
  mr: "खाते उघडण्यासाठी बँक हे विचारते.",
};

/** How a value prints, read from the field's placement on the PDF. */
function printOf(f: FieldDef): LocalizedText {
  switch (f.placement.type) {
    case "comb": {
      const n = f.placement.cells;
      return {
        gu: `મોટા અંગ્રેજી અક્ષરે, એક ખાનામાં એક અક્ષર, ${n} ખાના.`,
        en: `Block capitals, one character per box, ${n} boxes.`,
        hi: `बड़े अंग्रेज़ी अक्षरों में, एक खाने में एक अक्षर, ${n} खाने।`,
        mr: `इंग्रजी मोठ्या अक्षरांत, एका रकान्यात एक अक्षर, ${n} रकाने.`,
      };
    }
    case "checkbox_group":
      return { gu: "સાચા ખાનામાં X નું નિશાન.", en: "An X in the right box.", hi: "सही खाने में X का निशान।", mr: "बरोबर रकान्यात X ची खूण." };
    default:
      return { gu: "લીટી પર મોટા અંગ્રેજી અક્ષરે.", en: "In block capitals on the line.", hi: "लाइन पर बड़े अंग्रेज़ी अक्षरों में।", mr: "ओळीवर इंग्रजी मोठ्या अक्षरांत." };
  }
}

/**
 * The explanation for a box: the hand-written one for the demo form, or one
 * built from the form pack itself (its label and its placement) for any other
 * form. Nothing is invented: it says only what the pack says.
 */
export function fieldInfo(id: string, field?: FieldDef | null, formId?: string | null): FieldInfo | undefined {
  // The hand-written texts describe the demo form's boxes ("10 digits, one per box").
  // Another form's "mobile" can differ (Bank of Baroda's comb has 13 cells), so it
  // gets the text built from its own pack.
  const known = !formId || formId === "mock_demo_form" ? FIELD_INFO[id] : undefined;
  if (known) return known;
  if (!field) return undefined;
  return { what: field.label, why: WHY, print: printOf(field) };
}
