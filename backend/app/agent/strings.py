"""Everything the agent says, in Gujarati, Hindi and English.

This is the seed of task B6.3. Rules from the plan:

* Short turns: about two sentences.
* The form is filled in English capitals; the talk is in the session language.
* A number in a reply uses the digits of the session language.
* Never mix two languages in one reply (B6.3 done test). A value such as a
  Latin name or a PAN is data, not language, and is allowed.

The Gujarati and Hindi text is a first draft. A native speaker should review it.
"""

from __future__ import annotations

from app.forms.models import Language, LocalizedText
from app.language.digits import localize_digits

S: dict[str, dict[str, str]] = {
    # --- start, consent ----------------------------------------------------
    "greeting": {
        "gu": "નમસ્તે, હું બોલો સેવા. હું બેંકનું ફોર્મ ભરવામાં તમારી મદદ કરીશ.",
        "hi": "नमस्ते, मैं बोलो सेवा हूँ। मैं बैंक का फ़ॉर्म भरने में आपकी मदद करूँगी।",
        "en": "Hello, I am Bolo Seva. I will help you fill a bank form.",
    },
    "consent_ask": {
        "gu": "તમારી વાત ફક્ત ફોર્મ ભરવા માટે વપરાશે, બેંકમાં કંઈ મોકલાશે નહીં. આગળ વધીએ? 'હા' કહો.",
        "hi": "आपकी बात सिर्फ़ फ़ॉर्म भरने के लिए इस्तेमाल होगी, बैंक को कुछ नहीं भेजा जाएगा। आगे बढ़ें? 'हाँ' कहिए।",
        "en": "What you say is used only to fill the form. Nothing is sent to the bank. Shall we start? Say 'yes'.",
    },
    "consent_declined": {
        "gu": "બરાબર. તમારી હા વગર હું આગળ નહીં વધું. જ્યારે તૈયાર હો ત્યારે 'હા' કહેજો.",
        "hi": "ठीक है। आपकी हाँ के बिना मैं आगे नहीं बढ़ूँगी। जब तैयार हों तब 'हाँ' कहिए।",
        "en": "All right. I will not continue without your yes. Say 'yes' when you are ready.",
    },
    "no_forms": {
        "gu": "માફ કરજો, અત્યારે કોઈ ફોર્મ ઉપલબ્ધ નથી.",
        "hi": "माफ़ कीजिए, अभी कोई फ़ॉर्म उपलब्ध नहीं है।",
        "en": "Sorry, no form is available right now.",
    },
    # --- choosing the form and the service --------------------------------
    "bank_pick_ask": {
        "gu": "કઈ બેંકનું ફોર્મ ભરવું છે? {options}",
        "hi": "किस बैंक का फ़ॉर्म भरना है? {options}",
        "en": "Which bank's form do you want to fill? {options}",
    },
    "service_pick_ask": {
        "gu": "કયું કામ કરવું છે? {options}",
        "hi": "कौन-सा काम करना है? {options}",
        "en": "What do you want to do? {options}",
    },
    "form_ready": {
        "gu": "ફોર્મ તૈયાર છે: {title}.",
        "hi": "फ़ॉर्म तैयार है: {title}।",
        "en": "The form is ready: {title}.",
    },
    "requirements_no_skip": {
        "gu": "આ કામ માટે {required} ખાના ભરવાના છે.",
        "hi": "इस काम के लिए {required} खाने भरने हैं।",
        "en": "For this, {required} boxes need filling.",
    },
    "requirements": {
        "gu": "આ કામ માટે {required} ખાના ભરવાના છે. બીજા {skipped} ખાના તમારા માટે લાગુ પડતા નથી.",
        "hi": "इस काम के लिए {required} खाने भरने हैं। बाकी {skipped} खाने आप पर लागू नहीं होते।",
        "en": "For this, {required} boxes need filling. The other {skipped} do not apply to you.",
    },
    # --- filling ------------------------------------------------------------
    "ask_field": {
        "gu": "{label} કહો.",
        "hi": "{label} बताइए।",
        "en": "Please tell me the {label}.",
    },
    "confirm_value": {
        "gu": "{value}. બરાબર?",
        "hi": "{value}। सही है?",
        "en": "{value}. Is that right?",
    },
    "confirm_digits": {
        "gu": "એક એક અંક: {digits}. બરાબર?",
        "hi": "एक-एक अंक: {digits}। सही है?",
        "en": "Digit by digit: {digits}. Is that right?",
    },
    "confirm_name": {
        "gu": "ફોર્મમાં આમ લખાશે: {value}. બરાબર?",
        "hi": "फ़ॉर्म में ऐसे लिखा जाएगा: {value}। सही है?",
        "en": "The form will say: {value}. Is that right?",
    },
    "value_rejected": {
        "gu": "બરાબર, ફરીથી કહો.",
        "hi": "ठीक है, फिर से बताइए।",
        "en": "All right, please say it again.",
    },
    "yes_no_unclear": {
        "gu": "કૃપા કરીને 'હા' કે 'ના' કહો.",
        "hi": "कृपया 'हाँ' या 'नहीं' कहिए।",
        "en": "Please say 'yes' or 'no'.",
    },
    "offer_typing": {
        "gu": "તમે નીચેના ખાનામાં લખી પણ શકો છો.",
        "hi": "आप नीचे के खाने में लिख भी सकते हैं।",
        "en": "You can also type it in the box below.",
    },
    "not_understood": {
        "gu": "માફ કરજો, મને સમજાયું નહીં.",
        "hi": "माफ़ कीजिए, मुझे समझ नहीं आया।",
        "en": "Sorry, I did not understand.",
    },
    # --- validation hints (one per error code) -----------------------------
    "err_name_invalid": {
        "gu": "નામમાં ફક્ત અક્ષર હોવા જોઈએ.",
        "hi": "नाम में सिर्फ़ अक्षर होने चाहिए।",
        "en": "A name can have letters only.",
    },
    "err_name_too_long": {
        "gu": "આ નામ ફોર્મના ખાનામાં નહીં સમાય, વધુમાં વધુ {max} અક્ષર. ટૂંકું નામ કહો.",
        "hi": "यह नाम फ़ॉर्म के खाने में नहीं आएगा, ज़्यादा से ज़्यादा {max} अक्षर। छोटा नाम बताइए।",
        "en": "This name does not fit the box on the form, {max} letters at most. Please give a shorter form.",
    },
    "err_too_long_box": {
        "gu": "આ જવાબ ફોર્મના ખાનામાં નહીં સમાય, વધુમાં વધુ {max} અક્ષર. ટૂંકું કહો.",
        "hi": "यह जवाब फ़ॉर्म के खाने में नहीं आएगा, ज़्यादा से ज़्यादा {max} अक्षर। छोटा बताइए।",
        "en": "This answer does not fit the box on the form, {max} letters at most. Please give a shorter form.",
    },
    "err_date_format": {
        "gu": "તારીખ આ રીતે કહો: દિવસ, મહિનો, વર્ષ. જેમ કે ૧૭ એપ્રિલ ૧૯૯૧.",
        "hi": "तारीख ऐसे बताइए: दिन, महीना, साल। जैसे १७ अप्रैल १९९१।",
        "en": "Please say the date as day, month, year. For example 17 April 1991.",
    },
    "err_date_invalid": {
        "gu": "આ તારીખ કેલેન્ડરમાં નથી. ફરી તપાસો.",
        "hi": "यह तारीख कैलेंडर में नहीं है। फिर से देखिए।",
        "en": "That date does not exist. Please check it.",
    },
    "err_date_future": {
        "gu": "આ તારીખ ભવિષ્યની છે. ફરી તપાસો.",
        "hi": "यह तारीख भविष्य की है। फिर से देखिए।",
        "en": "That date is in the future. Please check it.",
    },
    "err_date_too_old": {
        "gu": "આ તારીખ બહુ જૂની લાગે છે. ફરી તપાસો.",
        "hi": "यह तारीख बहुत पुरानी लगती है। फिर से देखिए।",
        "en": "That date looks too old. Please check it.",
    },
    "err_mobile_length": {
        "gu": "મોબાઇલ નંબરમાં ૧૦ અંક હોય છે.",
        "hi": "मोबाइल नंबर में १० अंक होते हैं।",
        "en": "A mobile number has 10 digits.",
    },
    "err_mobile_format": {
        "gu": "મોબાઇલ નંબર ૬, ૭, ૮ કે ૯ થી શરૂ થાય છે.",
        "hi": "मोबाइल नंबर ६, ७, ८ या ९ से शुरू होता है।",
        "en": "A mobile number starts with 6, 7, 8 or 9.",
    },
    "err_pan_format": {
        "gu": "PAN માં ૧૦ અક્ષર હોય: પહેલા ૫ અક્ષર, પછી ૪ અંક, છેલ્લે ૧ અક્ષર.",
        "hi": "PAN में १० अक्षर होते हैं: पहले ५ अक्षर, फिर ४ अंक, आख़िर में १ अक्षर।",
        "en": "A PAN has 10 characters: 5 letters, then 4 digits, then 1 letter.",
    },
    "err_pan_holder_type": {
        "gu": "આ PAN નો ચોથો અક્ષર ખોટો લાગે છે. PAN કાર્ડ જોઈને ફરી કહો.",
        "hi": "इस PAN का चौथा अक्षर गलत लगता है। PAN कार्ड देखकर फिर से बताइए।",
        "en": "The fourth letter of this PAN looks wrong. Please check the PAN card.",
    },
    "warn_pan_surname_mismatch": {
        "gu": "ધ્યાન આપો: PAN નો પાંચમો અક્ષર અટકના પહેલા અક્ષર સાથે મળતો નથી.",
        "hi": "ध्यान दें: PAN का पाँचवाँ अक्षर उपनाम के पहले अक्षर से मेल नहीं खाता।",
        "en": "Note: the fifth letter of the PAN does not match the first letter of the surname.",
    },
    "err_aadhaar_length": {
        "gu": "આધાર નંબરમાં ૧૨ અંક હોય છે.",
        "hi": "आधार नंबर में १२ अंक होते हैं।",
        "en": "An Aadhaar number has 12 digits.",
    },
    "err_aadhaar_format": {
        "gu": "આધાર નંબર ૦ કે ૧ થી શરૂ થતો નથી.",
        "hi": "आधार नंबर ० या १ से शुरू नहीं होता।",
        "en": "An Aadhaar number does not start with 0 or 1.",
    },
    "err_aadhaar_checksum": {
        "gu": "આ આધાર નંબર સાચો લાગતો નથી. કાર્ડ જોઈને ફરી કહો.",
        "hi": "यह आधार नंबर सही नहीं लगता। कार्ड देखकर फिर से बताइए।",
        "en": "This Aadhaar number does not look valid. Please check the card.",
    },
    "err_ifsc_length": {
        "gu": "IFSC કોડમાં ૧૧ અક્ષર હોય છે.",
        "hi": "IFSC कोड में ११ अक्षर होते हैं।",
        "en": "An IFSC code has 11 characters.",
    },
    "err_ifsc_format": {
        "gu": "IFSC કોડ: ૪ અક્ષર, પછી ૦, પછી ૬ અક્ષર કે અંક.",
        "hi": "IFSC कोड: ४ अक्षर, फिर ०, फिर ६ अक्षर या अंक।",
        "en": "An IFSC code is 4 letters, then 0, then 6 letters or digits.",
    },
    "err_pincode_length": {
        "gu": "પિન કોડમાં ૬ અંક હોય છે.",
        "hi": "पिन कोड में ६ अंक होते हैं।",
        "en": "A PIN code has 6 digits.",
    },
    "ask_same_as": {
        "gu": "{label} કહો. હાલના સરનામા જેવું જ હોય તો 'એ જ' કહો.",
        "hi": "{label} बताइए। अभी वाले पते जैसा ही हो तो 'वही' कहें।",
        "en": "Please tell me the {label}. If it is the same as the current address, say 'same'.",
    },
    "confirm_same": {
        "gu": "ફોર્મમાં {label} તરીકે હાલનું સરનામું જ લખાશે: {value}. બરાબર?",
        "hi": "फ़ॉर्म में {label} के रूप में अभी वाला पता ही लिखा जाएगा: {value}। सही है?",
        "en": "The {label} will be the same as the current address: {value}. Is that right?",
    },
    "product_area_ask": {
        "gu": "ફોર્મ પહેલાં ખાતાની માહિતી. તમારી બેંક શાખા ક્યાં છે: મોટું શહેર, નાનું શહેર કે ગામ?",
        "hi": "फ़ॉर्म से पहले खाते की जानकारी। आपकी बैंक शाखा कहाँ है: बड़ा शहर, छोटा शहर या गाँव?",
        "en": "Before the form, about the account. Where is your branch: a city, a small town or a village?",
    },
    "product_area_balance": {
        "gu": "તમારી શાખા માટે સરેરાશ બેલેન્સ ₹{amount} રાખવાનું.",
        "hi": "आपकी शाखा के लिए औसत बैलेंस ₹{amount} रखना है।",
        "en": "For your branch the average balance to keep is ₹{amount}.",
    },
    "product_decide_ask": {
        "gu": "આ ખાતું ખોલવું છે? 'હા' કહો, અથવા બીજું ખાતું જોવા 'ના' કહો.",
        "hi": "यह खाता खोलना है? 'हाँ' कहें, या दूसरा खाता देखने के लिए 'ना' कहें।",
        "en": "Do you want to open this account? Say 'yes', or 'no' to see another.",
    },
    "product_go": {
        "gu": "સરસ. હવે ફોર્મ ભરીએ.",
        "hi": "बढ़िया। अब फ़ॉर्म भरते हैं।",
        "en": "Good. Now let us fill the form.",
    },
    "product_other": {
        "gu": "બરાબર. બીજું કયું કામ છે?",
        "hi": "ठीक है। दूसरा कौन सा काम है?",
        "en": "All right. Which other service do you need?",
    },
    "optional_ask": {
        "gu": "ફોર્મમાં બીજાં ખાના પણ ભરી શકાય, જેમ કે {options}. ભરવું હોય તો ખાનાનું નામ બોલો, નહીં તો 'ના' કહો.",
        "hi": "फ़ॉर्म में और खाने भी भर सकते हैं, जैसे {options}। भरना हो तो खाने का नाम बोलें, नहीं तो 'ना' कहें।",
        "en": "You can also fill other boxes, like {options}. Say the box's name to fill it, or 'no'.",
    },
    "optional_more": {
        "gu": "બીજું કંઈ ભરવું છે? જેમ કે {options}. નહીં તો 'ના' કહો.",
        "hi": "और कुछ भरना है? जैसे {options}। नहीं तो 'ना' कहें।",
        "en": "Anything else to fill? Like {options}. Or say 'no'.",
    },
    "optional_added": {
        "gu": "બરાબર, {label} પણ ભરીએ.",
        "hi": "ठीक है, {label} भी भरते हैं।",
        "en": "All right, let us fill the {label} too.",
    },
    "optional_which": {
        "gu": "કયું ખાનું? જેમ કે {options}.",
        "hi": "कौन सा खाना? जैसे {options}।",
        "en": "Which box? For example {options}.",
    },
    "err_email": {
        "gu": "ઈમેલ સમજાયો નહીં. જેમ કે 'ramesh at gmail dot com' બોલો, અથવા લખો.",
        "hi": "ईमेल समझ नहीं आया। जैसे 'ramesh at gmail dot com' बोलें, या लिखें।",
        "en": "I did not get the email. Say it like 'ramesh at gmail dot com', or type it.",
    },
    "err_landline": {
        "gu": "STD કોડ સાથે ફોન નંબર બોલો, જેમ કે ૦૭૯ ૨૩૪૫ ૬૭૮૯.",
        "hi": "STD कोड के साथ फ़ोन नंबर बोलें, जैसे ०७९ २३४५ ६७८९।",
        "en": "Say the number with its STD code, like 079 2345 6789.",
    },
    "err_passport": {
        "gu": "પાસપોર્ટ નંબરમાં એક અક્ષર અને ૭ અંક હોય છે, જેમ કે K1234567.",
        "hi": "पासपोर्ट नंबर में एक अक्षर और ७ अंक होते हैं, जैसे K1234567।",
        "en": "A passport number is one letter and 7 digits, like K1234567.",
    },
    "spell_ask": {
        "gu": "માફ કરશો. આધાર કાર્ડમાં જેમ લખ્યું છે તેમ નામ એક એક અક્ષર બોલો, જેમ કે 'ઝેડ એ વી ઈ આર'. અથવા નીચે લખી દો.",
        "hi": "माफ़ कीजिए। आधार कार्ड में जैसा लिखा है, नाम एक एक अक्षर बोलें, जैसे 'ज़ेड ए वी ई आर'। या नीचे लिख दें।",
        "en": "Sorry. Spell the name as it is on the Aadhaar card, one letter at a time, like 'Z A V E R'. Or type it below.",
    },
    "spell_again": {
        "gu": "અક્ષર સમજાયા નહીં. એક એક અક્ષર બોલો, જેમ કે 'આર એ એમ' અથવા 'R A M'.",
        "hi": "अक्षर समझ नहीं आए। एक एक अक्षर बोलें, जैसे 'आर ए एम' या 'R A M'।",
        "en": "I did not get the letters. Say one letter at a time, like 'R A M'.",
    },
    "confirm_spelled": {
        "gu": "ફોર્મમાં આમ લખાશે: {letters}. બરાબર?",
        "hi": "फ़ॉर्म में ऐसे लिखा जाएगा: {letters}। सही है?",
        "en": "The form will say: {letters}. Is that right?",
    },
    "form_restarted": {
        "gu": "બરાબર, ફરીથી બેંક અને ફોર્મ પસંદ કરીએ.",
        "hi": "ठीक है, फिर से बैंक और फ़ॉर्म चुनते हैं।",
        "en": "All right, let us choose the bank and the form again.",
    },
    "err_account_no": {
        "gu": "ખાતા નંબરમાં ૯ થી ૧૮ અંક હોય છે. એક એક અંક બોલો.",
        "hi": "खाता नंबर में ९ से १८ अंक होते हैं। एक एक अंक बोलें।",
        "en": "An account number has 9 to 18 digits. Say them one by one.",
    },
    "err_pincode_format": {
        "gu": "પિન કોડ ૦ થી શરૂ થતો નથી.",
        "hi": "पिन कोड ० से शुरू नहीं होता।",
        "en": "A PIN code does not start with 0.",
    },
    "err_amount": {
        "gu": "રકમ સમજાઈ નહીં. જેમ કે 'દોઢ લાખ' કે '૧૫૦૦૦૦' કહો.",
        "hi": "रकम समझ नहीं आई। जैसे 'डेढ़ लाख' या '१५००००' कहिए।",
        "en": "I did not get the amount. Say for example 'one lakh fifty thousand' or '150000'.",
    },
    "err_enum_no_match": {
        "gu": "આમાંથી એક કહો: {options}.",
        "hi": "इनमें से एक बताइए: {options}।",
        "en": "Please say one of these: {options}.",
    },
    "err_empty": {
        "gu": "મને કંઈ સંભળાયું નહીં.",
        "hi": "मुझे कुछ सुनाई नहीं दिया।",
        "en": "I did not hear anything.",
    },
    # --- rules ("say:" keys in rules.json) ---------------------------------
    "minor_account_explain": {
        "gu": "અરજદારની ઉંમર ૧૮ વર્ષથી ઓછી છે, એટલે વાલીનું નામ પણ જોઈશે.",
        "hi": "आवेदक की उम्र १८ साल से कम है, इसलिए अभिभावक का नाम भी चाहिए।",
        "en": "The applicant is under 18, so a guardian's name is also needed.",
    },
    # --- global intents ------------------------------------------------------
    "language_changed": {
        "gu": "હવે આપણે ગુજરાતીમાં વાત કરીશું.",
        "hi": "अब हम हिंदी में बात करेंगे।",
        "en": "We will now talk in English.",
    },
    "stopped": {
        "gu": "બરાબર, અહીં અટકીએ. ફરી શરૂ કરવા કંઈ પણ બોલો.",
        "hi": "ठीक है, यहीं रुकते हैं। फिर से शुरू करने के लिए कुछ भी बोलिए।",
        "en": "All right, we will stop here. Say anything to continue.",
    },
    "resumed": {
        "gu": "ફરી શરૂ કરીએ.",
        "hi": "फिर से शुरू करते हैं।",
        "en": "Let us continue.",
    },
    "correction_go": {
        "gu": "બરાબર, {label} ફરીથી લઈએ.",
        "hi": "ठीक है, {label} फिर से लेते हैं।",
        "en": "All right, let us take the {label} again.",
    },
    "correction_which": {
        "gu": "કયું ખાનું બદલવું છે? ખાનાનું નામ કહો.",
        "hi": "कौन-सा खाना बदलना है? खाने का नाम बताइए।",
        "en": "Which box do you want to change? Say the name of the box.",
    },
    "help_field": {
        "gu": "હું અત્યારે {label} પૂછું છું. {hint}",
        "hi": "मैं अभी {label} पूछ रही हूँ। {hint}",
        "en": "I am asking for the {label}. {hint}",
    },
    "help_general": {
        "gu": "હું એક પછી એક સવાલ પૂછીશ. જવાબ બોલો કે લખો. 'ફરી બોલો', 'ભાષા બદલો' કે 'બંધ કરો' પણ કહી શકો.",
        "hi": "मैं एक-एक करके सवाल पूछूँगी। जवाब बोलिए या लिखिए। 'फिर से', 'भाषा बदलो' या 'रुको' भी कह सकते हैं।",
        "en": "I ask one question at a time. Speak or type the answer. You can also say 'repeat', 'change language' or 'stop'.",
    },
    # --- help hints per field type -----------------------------------------
    "hint_name": {
        "gu": "નામ જેમ બોલો તેમ, હું અંગ્રેજી મોટા અક્ષરમાં લખીશ.",
        "hi": "नाम जैसे बोलें, मैं अंग्रेज़ी बड़े अक्षरों में लिखूँगी।",
        "en": "Say the name; I will write it in English capitals.",
    },
    "hint_date": {
        "gu": "જેમ કે ૧૭ એપ્રિલ ૧૯૯૧, કે ૧૭/૦૪/૧૯૯૧.",
        "hi": "जैसे १७ अप्रैल १९९१, या १७/०४/१९९१।",
        "en": "For example 17 April 1991, or 17/04/1991.",
    },
    "hint_mobile_in": {
        "gu": "૧૦ અંકનો મોબાઇલ નંબર.",
        "hi": "१० अंकों का मोबाइल नंबर।",
        "en": "A 10-digit mobile number.",
    },
    "hint_pan": {
        "gu": "PAN કાર્ડ પરનો ૧૦ અક્ષરનો નંબર.",
        "hi": "PAN कार्ड पर लिखा १० अक्षरों का नंबर।",
        "en": "The 10-character number on the PAN card.",
    },
    "hint_aadhaar": {
        "gu": "આધાર કાર્ડ પરના ૧૨ અંક.",
        "hi": "आधार कार्ड पर लिखे १२ अंक।",
        "en": "The 12 digits on the Aadhaar card.",
    },
    "hint_inr_amount": {
        "gu": "રકમ રૂપિયામાં, જેમ કે 'દોઢ લાખ'.",
        "hi": "रकम रुपयों में, जैसे 'डेढ़ लाख'।",
        "en": "The amount in rupees, for example 'one lakh fifty thousand'.",
    },
    "hint_enum": {
        "gu": "આમાંથી એક: {options}.",
        "hi": "इनमें से एक: {options}।",
        "en": "One of: {options}.",
    },
    "hint_other": {
        "gu": "જવાબ બોલો કે લખો.",
        "hi": "जवाब बोलिए या लिखिए।",
        "en": "Speak or type the answer.",
    },
    # --- read-back and confirmation ----------------------------------------
    "read_back": {
        "gu": "ફોર્મમાં આ લખ્યું છે: {items}. બધું બરાબર છે?",
        "hi": "फ़ॉर्म में यह लिखा है: {items}। सब सही है?",
        "en": "The form says: {items}. Is everything correct?",
    },
    "final_confirm": {
        "gu": "હવે ફોર્મ બનાવું? 'હા, ફોર્મ બનાવો' કહો.",
        "hi": "अब फ़ॉर्म बनाऊँ? 'हाँ, फ़ॉर्म बनाओ' कहिए।",
        "en": "Shall I make the form now? Say 'yes, make the form'.",
    },
    "confirmed": {
        "gu": "આભાર. ફોર્મ તૈયાર થાય છે. પ્રિન્ટ કાઢી, સહી કરી, બેંકમાં આપજો. સહીની જગ્યા ખાલી રાખી છે.",
        "hi": "धन्यवाद। फ़ॉर्म तैयार हो रहा है। प्रिंट निकालकर, हस्ताक्षर करके, बैंक में दीजिए। हस्ताक्षर की जगह खाली छोड़ी है।",
        "en": "Thank you. The form is being made. Print it, sign it and hand it in at the bank. The signature box is left empty.",
    },
    "yes": {"gu": "હા", "hi": "हाँ", "en": "yes"},
    "no": {"gu": "ના", "hi": "नहीं", "en": "no"},
}


def lang_key(lang: Language | str) -> str:
    return str(lang)[:2]


def t(key: str, lang: Language | str, **kwargs: object) -> str:
    """The text of ``key`` in ``lang``. Integer arguments use the language's digits."""
    entry = S[key]
    template = entry.get(lang_key(lang)) or entry["en"]
    args = {k: localize_digits(str(v), str(lang)) if isinstance(v, int) else v for k, v in kwargs.items()}
    return template.format(**args)


def loc(text: LocalizedText | None, lang: Language | str) -> str:
    """A ``LocalizedText`` in ``lang``, with English as the fallback."""
    if text is None:
        return ""
    return getattr(text, lang_key(lang), None) or text.en


def has(key: str) -> bool:
    return key in S
