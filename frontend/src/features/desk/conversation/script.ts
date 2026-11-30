import type { AgentState, LocalizedText } from "@/lib/contracts";

/**
 * The demo conversation, in docs/design-rules.md order:
 * greeting → service → fetch form → what is needed → product facts → filling → final yes → done.
 *
 * This is the keyless demo path. When the conversation engine's POST /api/sessions/{id}/turn
 * exists, the reducer's "next" action is replaced by that call; the screens
 * stay the same because they only read ConversationState.
 */

export type CardKind = "req" | "facts" | "compare" | "name" | "dob" | "mobile" | "summary" | "done" | "explain" | "pending";
export type AnswerAct = "next" | `side:${SideKey}` | "none";
export type SideKey = "sbi" | "da1" | "compare" | "explain";

export interface Answer extends LocalizedText { act: AnswerAct }
export interface Step {
  agent: LocalizedText;
  user?: LocalizedText;
  state: AgentState;
  current?: string | null;
  update?: Record<string, string>;
  set?: { card?: "GLOBAL" };
  card?: CardKind;
  answers: Answer[];
  fetch?: boolean;
}

const A = (gu: string, en: string, act: AnswerAct = "next", hi?: string): Answer => ({ gu, en, hi, act });

export const DEMO_FORM_ID = "mock_demo_form";
export const REQUIRED = ["full_name", "dob", "gender", "mobile"] as const;
export const SKIPPED = ["pan", "amount"] as const;
export const CONDITIONAL = ["guardian_name"] as const;
export const BLANK = ["applicant_signature"] as const;

export const SCRIPT: Step[] = [
  {
    agent: { gu: "નમસ્તે! હું બોલો સેવા. કઈ બેંકનું અને કયું ફોર્મ ભરવું છે? બોલીને કહો.", en: "Hello! I'm Bolo Seva. Which bank, and which form do you need? Just say it.", hi: "नमस्ते! मैं बोलो सेवा हूँ। कौन-सा बैंक और कौन-सा फ़ॉर्म भरना है? बोलकर बताइए।" },
    state: "GREETING",
    answers: [
      A("ડેમો બેંકમાં બચત ખાતું ખોલવું છે", "Open a savings account at Demo Bank", "next", "डेमो बैंक में बचत खाता खोलना है"),
      A("SBI નું ખાતું ખોલવાનું ફોર્મ", "SBI account opening form", "side:sbi", "SBI का खाता खोलने का फ़ॉर्म"),
      A("નોમિનેશન ફોર્મ", "Nomination form", "side:da1", "नामांकन फ़ॉर्म"),
    ],
  },
  {
    user: { gu: "મારે ડેમો બેંકમાં બચત ખાતું ખોલવું છે", en: "I want to open a savings account at Demo Bank", hi: "मुझे डेमो बैंक में बचत खाता खोलना है" },
    agent: { gu: "ડેમો બેંક, નવું બચત ખાતું, તમારા પોતાના નામે. બરાબર?", en: "Demo Bank, a new savings account in your own name. Correct?", hi: "डेमो बैंक, आपके अपने नाम पर नया बचत खाता। सही?" },
    state: "SERVICE_PICK",
    answers: [A("હા", "Yes", "next", "हाँ"), A("ના", "No", "none", "नहीं")],
  },
  {
    user: { gu: "હા", en: "Yes", hi: "हाँ" },
    agent: { gu: "સરસ. ડેમો બેંકનું સત્તાવાર ફોર્મ લાવું છું…", en: "Good. Fetching Demo Bank's official form…", hi: "ठीक है। डेमो बैंक का आधिकारिक फ़ॉर्म ला रहा हूँ…" },
    state: "FORM_FETCH",
    fetch: true,
    answers: [],
  },
  {
    agent: { gu: "ફોર્મ મળી ગયું: ૧ પાનું, ૮ ખાના. આ સેવા માટે ફક્ત ૪ ખાના ભરવાના છે; બાકીના ૪ જાણીજોઈને ખાલી રહેશે.", en: "I have the form: 1 page, 8 boxes. This service needs only 4 of them; the other 4 stay empty on purpose.", hi: "फ़ॉर्म मिल गया: 1 पेज, 8 खाने। इस सेवा के लिए सिर्फ़ 4 खाने भरने हैं; बाकी 4 जानबूझकर खाली रहेंगे।" },
    state: "EXPLAIN_REQUIREMENTS",
    card: "req",
    answers: [A("આગળ વધો", "Continue", "next", "आगे बढ़ें")],
  },
  {
    user: { gu: "આગળ વધો", en: "Continue", hi: "आगे बढ़ें" },
    agent: { gu: "ભરતા પહેલાં, તમે શું ખોલો છો તે જાણી લો. કયું ડેબિટ કાર્ડ જોઈએ?", en: "Before we fill it, here is what you are opening. Which debit card would you like?", hi: "भरने से पहले, जान लीजिए आप क्या खोल रहे हैं। कौन-सा डेबिट कार्ड चाहिए?" },
    state: "EXPLAIN_PRODUCT",
    card: "facts",
    answers: [A("ગ્લોબલ", "Global", "next", "ग्लोबल"), A("પ્લેટિનમ", "Platinum", "none", "प्लेटिनम"), A("કયું સારું?", "Which is better?", "side:compare", "कौन-सा अच्छा है?")],
  },
  {
    user: { gu: "ગ્લોબલ", en: "Global", hi: "ग्लोबल" },
    agent: { gu: "ગ્લોબલ કાર્ડ પસંદ કર્યું. હવે પહેલું ખાનું: તમારું પૂરું નામ કહો.", en: "Global card chosen. Now box one: tell me your full name.", hi: "ग्लोबल कार्ड चुना। अब पहला खाना: अपना पूरा नाम बताइए।" },
    state: "FILLING",
    current: "full_name",
    set: { card: "GLOBAL" },
    answers: [A("રમેશભાઈ પટેલ", "Rameshbhai Patel", "next", "रमेशभाई पटेल")],
  },
  {
    user: { gu: "રમેશભાઈ પટેલ", en: "Rameshbhai Patel", hi: "रमेशभाई पटेल" },
    agent: { gu: "ફોર્મ પર આમ છપાશે. બરાબર?", en: "This is how it will be printed. Correct?", hi: "फ़ॉर्म पर ऐसे छपेगा। सही?" },
    state: "FILLING",
    current: "full_name",
    update: { full_name: "RAMESHBHAI PATEL" },
    card: "name",
    answers: [A("હા", "Yes", "next", "हाँ"), A("ના", "No", "none", "नहीं")],
  },
  {
    user: { gu: "હા", en: "Yes", hi: "हाँ" },
    agent: { gu: "બીજું ખાનું: તમારી જન્મ તારીખ કહો.", en: "Box two: tell me your date of birth.", hi: "दूसरा खाना: अपनी जन्म तिथि बताइए।" },
    state: "FILLING",
    current: "dob",
    answers: [A("સત્તર એપ્રિલ ઓગણીસો એકાણું", "Seventeen April nineteen ninety-one", "next", "सत्रह अप्रैल उन्नीस सौ इक्यानवे")],
  },
  {
    user: { gu: "સત્તર એપ્રિલ ઓગણીસો એકાણું", en: "Seventeen April nineteen ninety-one", hi: "सत्रह अप्रैल उन्नीस सौ इक्यानवे" },
    agent: { gu: "૧૭ એપ્રિલ ૧૯૯૧. ઉંમર ૩૫, એટલે વાલીની જરૂર નથી. બરાબર?", en: "17 April 1991. Age 35, so no guardian is needed. Correct?", hi: "17 अप्रैल 1991। उम्र 35, इसलिए अभिभावक की ज़रूरत नहीं। सही?" },
    state: "FILLING",
    current: "dob",
    update: { dob: "1991-04-17" },
    card: "dob",
    answers: [A("હા", "Yes", "next", "हाँ"), A("ના", "No", "none", "नहीं")],
  },
  {
    user: { gu: "હા", en: "Yes", hi: "हाँ" },
    agent: { gu: "ત્રીજું ખાનું: તમે પુરુષ છો, સ્ત્રી, કે તૃતીય લિંગ?", en: "Box three: are you male, female or third gender?", hi: "तीसरा खाना: आप पुरुष हैं, महिला, या तृतीय लिंग?" },
    state: "FILLING",
    current: "gender",
    answers: [A("પુરુષ", "Male", "next", "पुरुष"), A("સ્ત્રી", "Female", "none", "महिला"), A("તૃતીય લિંગ", "Third gender", "none", "तृतीय लिंग")],
  },
  {
    user: { gu: "પુરુષ", en: "Male", hi: "पुरुष" },
    agent: { gu: "છેલ્લું ખાનું: તમારો મોબાઇલ નંબર કહો.", en: "Last box: tell me your mobile number.", hi: "आख़िरी खाना: अपना मोबाइल नंबर बताइए।" },
    state: "FILLING",
    current: "mobile",
    update: { gender: "M" },
    answers: [A("નવ આઠ સાત છ પાંચ, ચાર ત્રણ બે એક શૂન્ય", "Nine eight seven six five, four three two one zero", "next", "नौ आठ सात छह पाँच, चार तीन दो एक शून्य")],
  },
  {
    user: { gu: "નવ આઠ સાત છ પાંચ, ચાર ત્રણ બે એક શૂન્ય", en: "Nine eight seven six five, four three two one zero", hi: "नौ आठ सात छह पाँच, चार तीन दो एक शून्य" },
    agent: { gu: "એક એક આંકડો તપાસો. બરાબર?", en: "Check each digit. Correct?", hi: "हर अंक जाँचिए। सही?" },
    state: "FILLING",
    current: "mobile",
    update: { mobile: "9876543210" },
    card: "mobile",
    answers: [A("હા", "Yes", "next", "हाँ"), A("ના", "No", "none", "नहीं")],
  },
  {
    user: { gu: "હા", en: "Yes", hi: "हाँ" },
    agent: { gu: "બધા ખાના ભરાઈ ગયા. વાંચી સંભળાવું. બધું સાચું હોય તો કહો: \"હા, ફોર્મ બનાવો\".", en: "All boxes are filled. Here it is, read back. If everything is correct, say: \"Yes, make the form\".", hi: "सभी खाने भर गए। पढ़कर सुनाता हूँ। सब सही हो तो कहिए: \"हाँ, फ़ॉर्म बनाओ\"।" },
    state: "FINAL_CONFIRM",
    current: null,
    card: "summary",
    answers: [A("હા, ફોર્મ બનાવો", "Yes, make the form", "next", "हाँ, फ़ॉर्म बनाओ"), A("કંઈક બદલવું છે", "Change something", "none", "कुछ बदलना है")],
  },
  {
    user: { gu: "હા, ફોર્મ બનાવો", en: "Yes, make the form", hi: "हाँ, फ़ॉर्म बनाओ" },
    agent: { gu: "ફોર્મ તૈયાર છે. મદદગાર પ્રિન્ટ આપશે. સહી તમે બેંકમાં જાતે કરો.", en: "Your form is ready. Your helper will print it. You sign it yourself at the bank.", hi: "फ़ॉर्म तैयार है। सहायक प्रिंट देगा। हस्ताक्षर आप बैंक में ख़ुद करें।" },
    state: "DELIVER",
    card: "done",
    answers: [],
  },
];

export const SIDE: Record<SideKey, { user: LocalizedText; agent?: LocalizedText; card?: CardKind }> = {
  sbi: {
    user: { gu: "SBI નું ખાતું ખોલવાનું ફોર્મ", en: "SBI account opening form", hi: "SBI का खाता खोलने का फ़ॉर्म" },
    agent: { gu: "SBI નું ફોર્મ હજી તૈયાર થાય છે: તેના ખાના નકશામાં લેવાય છે. અત્યારે ડેમો બેંકનું ફોર્મ ભરી શકીએ.", en: "The SBI form is not ready yet: its boxes are still being mapped. Right now we can fill the Demo Bank form.", hi: "SBI का फ़ॉर्म अभी तैयार नहीं है: उसके खाने मैप किए जा रहे हैं। अभी डेमो बैंक का फ़ॉर्म भर सकते हैं।" },
  },
  da1: {
    user: { gu: "નોમિનેશન ફોર્મ", en: "Nomination form", hi: "नामांकन फ़ॉर्म" },
    agent: { gu: "નોમિનેશન ફોર્મ DA-1 યોજનામાં છે. અત્યારે ડેમો બેંકનું બચત ખાતાનું ફોર્મ ભરી શકીએ.", en: "Nomination form DA-1 is planned. Right now we can fill the Demo Bank savings form.", hi: "नामांकन फ़ॉर्म DA-1 योजना में है। अभी डेमो बैंक का बचत फ़ॉर्म भर सकते हैं।" },
  },
  compare: {
    user: { gu: "કયું સારું?", en: "Which is better?", hi: "कौन-सा अच्छा है?" },
    agent: { gu: "કયું સારું એ હું ન કહી શકું. બંનેની માહિતી બાજુ બાજુમાં આપું છું:", en: "I can't say which is better. Here are both, side by side:", hi: "कौन-सा अच्छा है, यह मैं नहीं कह सकता। दोनों की जानकारी साथ-साथ:" },
    card: "compare",
  },
  explain: { user: { gu: "આનો અર્થ શું?", en: "What does this mean?", hi: "इसका मतलब क्या है?" } },
};

/** What each box is, why the bank asks, and how it prints (the Guide panel and "What does this mean?"). */
export const FIELD_INFO: Record<string, { what: LocalizedText; why: LocalizedText; print: LocalizedText; example?: string; tip?: LocalizedText }> = {
  full_name: {
    what: { gu: "તમારું પૂરું નામ, જેમ આધાર કાર્ડ પર લખેલું છે.", en: "Your full name, exactly as on your Aadhaar card.", hi: "आपका पूरा नाम, जैसा आधार कार्ड पर लिखा है।" },
    why: { gu: "બેંક ખાતું આ નામે ખોલશે. પાસબુક અને ચેકબુક પર આ જ નામ આવશે.", en: "The bank opens the account in this name. It appears on the passbook and cheque book.", hi: "बैंक इसी नाम से खाता खोलेगा। पासबुक और चेकबुक पर यही नाम आएगा।" },
    print: { gu: "મોટા અંગ્રેજી અક્ષર, એક ખાનામાં એક અક્ષર, વધુમાં વધુ ૨૪.", en: "English block capitals, one letter per box, up to 24.", hi: "बड़े अंग्रेज़ी अक्षर, एक खाने में एक अक्षर, अधिकतम 24।" },
    example: "RAMESHBHAI PATEL",
    tip: { gu: "નામ ૨૪ અક્ષરથી લાંબું હોય તો ટૂંકું રૂપ પૂછાશે.", en: "If the name is longer than 24 letters, you will be asked for a short form.", hi: "नाम 24 अक्षरों से लंबा हो तो छोटा रूप पूछा जाएगा।" },
  },
  dob: {
    what: { gu: "તમારી જન્મ તારીખ.", en: "Your date of birth.", hi: "आपकी जन्म तिथि।" },
    why: { gu: "ઉંમર ૧૮ થી ઓછી હોય તો ખાતું વાલી સાથે ખૂલે છે, અને વાલીનું ખાનું પણ ભરાય છે.", en: "If you are under 18, the account opens with a guardian and the guardian box is filled too.", hi: "उम्र 18 से कम हो तो खाता अभिभावक के साथ खुलता है, और अभिभावक का खाना भी भरता है।" },
    print: { gu: "દિવસ, મહિનો, વર્ષ: DD MM YYYY, ૮ ખાનામાં.", en: "Day, month, year as DD MM YYYY in 8 boxes.", hi: "दिन, महीना, साल: DD MM YYYY, 8 खानों में।" },
    example: "17041991",
    tip: { gu: "સામાન્ય રીતે બોલો, જેમ \"સત્તર એપ્રિલ ઓગણીસો એકાણું\".", en: "Say it naturally, like \"seventeen April nineteen ninety-one\".", hi: "सामान्य रूप से बोलिए, जैसे \"सत्रह अप्रैल उन्नीस सौ इक्यानवे\"।" },
  },
  gender: {
    what: { gu: "પુરુષ, સ્ત્રી કે તૃતીય લિંગ.", en: "Male, female or third gender.", hi: "पुरुष, महिला या तृतीय लिंग।" },
    why: { gu: "બેંકના KYC રેકોર્ડ માટે.", en: "For the bank's KYC record.", hi: "बैंक के KYC रिकॉर्ड के लिए।" },
    print: { gu: "સાચા ખાનામાં X નું નિશાન. ફક્ત એક જ ખાનું.", en: "An X in the matching box. Only one box.", hi: "सही खाने में X का निशान। सिर्फ़ एक खाना।" },
  },
  mobile: {
    what: { gu: "તમારો પોતાનો ચાલુ મોબાઇલ નંબર.", en: "Your own working mobile number.", hi: "आपका अपना चालू मोबाइल नंबर।" },
    why: { gu: "બેંક ખાતાના SMS આ નંબર પર મોકલે છે.", en: "The bank sends account SMS alerts to this number.", hi: "बैंक खाते के SMS इसी नंबर पर भेजता है।" },
    print: { gu: "૧૦ આંકડા, દરેક ખાનામાં એક.", en: "10 digits, one per box.", hi: "10 अंक, हर खाने में एक।" },
    example: "9876543210",
    tip: { gu: "દરેક આંકડો વાંચી સંભળાવાશે. બોલો સેવા OTP ક્યારેય નહીં માંગે.", en: "Each digit is read back to you. Bolo Seva never asks for an OTP.", hi: "हर अंक पढ़कर सुनाया जाएगा। बोलो सेवा कभी OTP नहीं माँगेगा।" },
  },
  pan: {
    what: { gu: "આવકવેરાનો PAN નંબર.", en: "Your income tax PAN.", hi: "आयकर का PAN नंबर।" },
    why: { gu: "આ ડેમો સેવા માટે જરૂર નથી, એટલે ખાનું ખાલી રહે છે.", en: "This demo service does not need it, so the box stays empty.", hi: "इस डेमो सेवा के लिए ज़रूरत नहीं, इसलिए खाना खाली रहता है।" },
    print: { gu: "ખાલી.", en: "Left empty.", hi: "खाली।" },
  },
  amount: {
    what: { gu: "ખાતું ખોલતી વખતે જમા કરવાની રકમ.", en: "The amount deposited when opening the account.", hi: "खाता खोलते समय जमा की जाने वाली राशि।" },
    why: { gu: "આ સેવા માટે જરૂર નથી.", en: "Not needed for this service.", hi: "इस सेवा के लिए ज़रूरत नहीं।" },
    print: { gu: "ખાલી.", en: "Left empty.", hi: "खाली।" },
  },
  guardian_name: {
    what: { gu: "વાલીનું નામ: માતા, પિતા કે કાનૂની વાલી.", en: "The guardian's name: mother, father or legal guardian.", hi: "अभिभावक का नाम: माता, पिता या कानूनी अभिभावक।" },
    why: { gu: "ફક્ત ૧૮ થી નાના અરજદાર માટે. જન્મ તારીખ પરથી આપમેળે નક્કી થાય છે.", en: "Only for applicants under 18. Decided automatically from the date of birth.", hi: "सिर्फ़ 18 से कम उम्र के आवेदक के लिए। जन्म तिथि से अपने-आप तय होता है।" },
    print: { gu: "જરૂર પડે તો મોટા અંગ્રેજી અક્ષરમાં.", en: "Block capitals, when needed.", hi: "ज़रूरत हो तो बड़े अंग्रेज़ी अक्षरों में।" },
  },
  applicant_signature: {
    what: { gu: "અરજદારની સહી કે અંગૂઠાનું નિશાન.", en: "The applicant's signature or thumb impression.", hi: "आवेदक के हस्ताक्षर या अंगूठे का निशान।" },
    why: { gu: "બેંકમાં જાતે સહી કરવાની હોય છે. બોલો સેવા અહીં ક્યારેય કંઈ નથી લખતું.", en: "It must be signed in person at the bank. Bolo Seva never writes here.", hi: "बैंक में ख़ुद हस्ताक्षर करना होता है। बोलो सेवा यहाँ कभी कुछ नहीं लिखता।" },
    print: { gu: "ખાલી, તમે જાતે સહી કરો.", en: "Left empty for you to sign.", hi: "खाली, आप ख़ुद हस्ताक्षर करें।" },
  },
};
