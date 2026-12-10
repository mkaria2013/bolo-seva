"""Everything the agent says, in Gujarati, Hindi, Marathi and English.

This is the seed of task B6.3. Rules from the plan:

* Short turns: about two sentences.
* The form is filled in English capitals; the talk is in the session language.
* A number in a reply uses the digits of the session language.
* Never mix two languages in one reply (B6.3 done test). A value such as a
  Latin name or a PAN is data, not language, and is allowed.

The Gujarati and Hindi text is a first draft. A native speaker should review it.

The Marathi text ("mr") is a first draft too, written without a native
reviewer. It aims at the plain Marathi a bank clerk speaks: "रकाना" for a box
on the form, "सही" for a signature, "नंबर" and "फॉर्म" as everybody says them.
tests/test_marathi.py checks that every entry has it, with the same slots.
"""

from __future__ import annotations

from app.forms.models import Language, LocalizedText
from app.language.digits import localize_digits

S: dict[str, dict[str, str]] = {
    # --- start, consent ----------------------------------------------------
    "greeting": {
        "gu": "નમસ્તે, હું બોલો સેવા. હું બેંકનું ફોર્મ ભરવામાં તમારી મદદ કરીશ.",
        "hi": "नमस्ते, मैं बोलो सेवा हूँ। मैं बैंक का फ़ॉर्म भरने में आपकी मदद करूँगी।",
        "mr": "नमस्कार, मी बोलो सेवा. बँकेचा फॉर्म भरायला मी तुम्हाला मदत करेन.",
        "en": "Hello, I am Bolo Seva. I will help you fill a bank form.",
    },
    "consent_ask": {
        "gu": "તમારી વાત ફક્ત ફોર્મ ભરવા માટે વપરાશે, બેંકમાં કંઈ મોકલાશે નહીં. આગળ વધીએ? 'હા' કહો.",
        "hi": "आपकी बात सिर्फ़ फ़ॉर्म भरने के लिए इस्तेमाल होगी, बैंक को कुछ नहीं भेजा जाएगा। आगे बढ़ें? 'हाँ' कहिए।",
        "mr": "तुम्ही जे सांगाल ते फक्त फॉर्म भरण्यासाठी वापरले जाईल. बँकेला काहीही पाठवले जाणार नाही. सुरू करूया का? 'हो' म्हणा.",
        "en": "What you say is used only to fill the form. Nothing is sent to the bank. Shall we start? Say 'yes'.",
    },
    # Added to the consent question when the voice goes to our hosted speech server.
    "hosted_speech_note": {
        "gu": "તમારો અવાજ લખાણમાં ફેરવવા બોલો સેવાના સ્પીચ સર્વર પર જાય છે. ત્યાં કંઈ સાચવાતું નથી.",
        "hi": "आपकी आवाज़ को लिखने के लिए बोलो सेवा के स्पीच सर्वर पर भेजा जाता है। वहाँ कुछ नहीं रखा जाता।",
        "mr": "तुमचा आवाज लिहून घेण्यासाठी बोलो सेवाच्या स्पीच सर्व्हरवर जातो. तिथे काहीही साठवले जात नाही.",
        "en": "Your voice goes to the Bolo Seva speech server to be written down. Nothing is kept there.",
    },
    "consent_declined": {
        "gu": "બરાબર. તમારી હા વગર હું આગળ નહીં વધું. જ્યારે તૈયાર હો ત્યારે 'હા' કહેજો.",
        "hi": "ठीक है। आपकी हाँ के बिना मैं आगे नहीं बढ़ूँगी। जब तैयार हों तब 'हाँ' कहिए।",
        "mr": "ठीक आहे. तुम्ही 'हो' म्हटल्याशिवाय मी पुढे जाणार नाही. तयार झालात की 'हो' म्हणा.",
        "en": "All right. I will not continue without your yes. Say 'yes' when you are ready.",
    },
    "no_forms": {
        "gu": "માફ કરજો, અત્યારે કોઈ ફોર્મ ઉપલબ્ધ નથી.",
        "hi": "माफ़ कीजिए, अभी कोई फ़ॉर्म उपलब्ध नहीं है।",
        "mr": "माफ करा, आत्ता कोणताही फॉर्म उपलब्ध नाही.",
        "en": "Sorry, no form is available right now.",
    },
    # --- choosing the form and the service --------------------------------
    "bank_pick_ask": {
        "gu": "કઈ બેંકનું ફોર્મ ભરવું છે? {options}",
        "hi": "किस बैंक का फ़ॉर्म भरना है? {options}",
        "mr": "कोणत्या बँकेचा फॉर्म भरायचा आहे? {options}",
        "en": "Which bank's form do you want to fill? {options}",
    },
    "service_pick_ask": {
        "gu": "કયું કામ કરવું છે? {options}",
        "hi": "कौन-सा काम करना है? {options}",
        "mr": "कोणते काम करायचे आहे? {options}",
        "en": "What do you want to do? {options}",
    },
    "form_ready": {
        "gu": "ફોર્મ તૈયાર છે: {title}.",
        "hi": "फ़ॉर्म तैयार है: {title}।",
        "mr": "फॉर्म तयार आहे: {title}.",
        "en": "The form is ready: {title}.",
    },
    "requirements_no_skip": {
        "gu": "આ કામ માટે {required} ખાના ભરવાના છે.",
        "hi": "इस काम के लिए {required} खाने भरने हैं।",
        "mr": "या कामासाठी {required} रकाने भरायचे आहेत.",
        "en": "For this, {required} boxes need filling.",
    },
    "requirements": {
        "gu": "આ કામ માટે {required} ખાના ભરવાના છે. બીજા {skipped} ખાના તમારા માટે લાગુ પડતા નથી.",
        "hi": "इस काम के लिए {required} खाने भरने हैं। बाकी {skipped} खाने आप पर लागू नहीं होते।",
        "mr": "या कामासाठी {required} रकाने भरायचे आहेत. बाकीचे {skipped} रकाने तुम्हाला लागू नाहीत.",
        "en": "For this, {required} boxes need filling. The other {skipped} do not apply to you.",
    },
    # --- filling ------------------------------------------------------------
    "ask_field": {
        "gu": "{label} કહો.",
        "hi": "{label} बताइए।",
        "mr": "{label} सांगा.",
        "en": "Please tell me the {label}.",
    },
    # A box with a few fixed choices: say them with the question, not only after a wrong answer.
    "ask_choice": {
        "gu": "{label} કહો: {options}.",
        "hi": "{label} बताइए: {options}।",
        "mr": "{label} सांगा: {options}.",
        "en": "Please tell me the {label}: {options}.",
    },
    "confirm_value": {
        "gu": "{value}. બરાબર?",
        "hi": "{value}। सही है?",
        "mr": "{value}. बरोबर आहे का?",
        "en": "{value}. Is that right?",
    },
    "confirm_digits": {
        "gu": "એક એક અંક: {digits}. બરાબર?",
        "hi": "एक-एक अंक: {digits}। सही है?",
        "mr": "एक-एक अंक: {digits}. बरोबर आहे का?",
        "en": "Digit by digit: {digits}. Is that right?",
    },
    # Aadhaar is never said in full: these words reach a speech provider and a loudspeaker.
    "confirm_aadhaar_last4": {
        "gu": "આધાર નંબર મળ્યો, બાર અંક સાચા છે. છેલ્લા ચાર અંક: {digits}. બરાબર?",
        "hi": "आधार नंबर मिल गया, बारह अंक सही हैं। आख़िरी चार अंक: {digits}। सही है?",
        "mr": "आधार नंबर मिळाला, बारा अंक बरोबर आहेत. शेवटचे चार अंक: {digits}. बरोबर आहे का?",
        "en": "I have the Aadhaar number; all twelve digits check out. The last four are: {digits}. Is that right?",
    },
    # Said whenever the customer mentions an OTP, a PIN or a scam call. 1930 is the national cyber-crime helpline.
    "scam_guard": {
        "gu": "ધ્યાન રાખો: બોલો સેવા ક્યારેય OTP, PIN, પાસવર્ડ કે પૈસા માગતું નથી. કોઈ માગે તો આપશો નહીં. છેતરપિંડી થઈ હોય તો 1930 પર ફોન કરો.",
        "hi": "ध्यान रखें: बोलो सेवा कभी OTP, PIN, पासवर्ड या पैसे नहीं माँगती। कोई माँगे तो न दें। ठगी हुई हो तो 1930 पर फ़ोन करें।",
        "mr": "काळजी घ्या: बोलो सेवा कधीही OTP, PIN, पासवर्ड किंवा पैसे मागत नाही. कोणी मागितले तर देऊ नका. फसवणूक झाली असेल तर 1930 वर फोन करा.",
        "en": "Please be careful: Bolo Seva never asks for an OTP, a PIN, a password or money. If anyone asks, do not give it. If you were cheated, call 1930.",
    },
    # A phone call: the name as the caller said it, then how it will be printed, letter by letter.
    "confirm_name_spelled": {
        "gu": "{name}. સ્પેલિંગ: {letters}. બરાબર?",
        "hi": "{name}। स्पेलिंग: {letters}। सही है?",
        "mr": "{name}. स्पेलिंग: {letters}. बरोबर आहे का?",
        "en": "{name}. Spelled: {letters}. Is that right?",
    },
    "confirm_email_spoken": {
        "gu": "ઈમેલ: {address}. બરાબર?",
        "hi": "ईमेल: {address}। सही है?",
        "mr": "ईमेल: {address}. बरोबर आहे का?",
        "en": "Email: {address}. Is that right?",
    },
    "confirm_name": {
        "gu": "ફોર્મમાં આમ લખાશે: {value}. બરાબર?",
        "hi": "फ़ॉर्म में ऐसे लिखा जाएगा: {value}। सही है?",
        "mr": "फॉर्ममध्ये असे लिहिले जाईल: {value}. बरोबर आहे का?",
        "en": "The form will say: {value}. Is that right?",
    },
    "value_rejected": {
        "gu": "બરાબર, ફરીથી કહો.",
        "hi": "ठीक है, फिर से बताइए।",
        "mr": "ठीक आहे, पुन्हा सांगा.",
        "en": "All right, please say it again.",
    },
    "yes_no_unclear": {
        "gu": "કૃપા કરીને 'હા' કે 'ના' કહો.",
        "hi": "कृपया 'हाँ' या 'नहीं' कहिए।",
        "mr": "कृपया 'हो' किंवा 'नाही' म्हणा.",
        "en": "Please say 'yes' or 'no'.",
    },
    "offer_typing": {
        "gu": "તમે નીચેના ખાનામાં લખી પણ શકો છો.",
        "hi": "आप नीचे के खाने में लिख भी सकते हैं।",
        "mr": "तुम्ही खालच्या रकान्यात लिहू पण शकता.",
        "en": "You can also type it in the box below.",
    },
    "not_understood": {
        "gu": "માફ કરજો, મને સમજાયું નહીં.",
        "hi": "माफ़ कीजिए, मुझे समझ नहीं आया।",
        "mr": "माफ करा, मला समजले नाही.",
        "en": "Sorry, I did not understand.",
    },
    # --- validation hints (one per error code) -----------------------------
    "err_name_invalid": {
        "gu": "નામમાં ફક્ત અક્ષર હોવા જોઈએ.",
        "hi": "नाम में सिर्फ़ अक्षर होने चाहिए।",
        "mr": "नावात फक्त अक्षरे असावीत.",
        "en": "A name can have letters only.",
    },
    "err_name_too_long": {
        "gu": "આ નામ ફોર્મના ખાનામાં નહીં સમાય, વધુમાં વધુ {max} અક્ષર. ટૂંકું નામ કહો.",
        "hi": "यह नाम फ़ॉर्म के खाने में नहीं आएगा, ज़्यादा से ज़्यादा {max} अक्षर। छोटा नाम बताइए।",
        "mr": "हे नाव फॉर्मच्या रकान्यात बसणार नाही, जास्तीत जास्त {max} अक्षरे. छोटे नाव सांगा.",
        "en": "This name does not fit the box on the form, {max} letters at most. Please give a shorter form.",
    },
    "err_too_long_box": {
        "gu": "આ જવાબ ફોર્મના ખાનામાં નહીં સમાય, વધુમાં વધુ {max} અક્ષર. ટૂંકું કહો.",
        "hi": "यह जवाब फ़ॉर्म के खाने में नहीं आएगा, ज़्यादा से ज़्यादा {max} अक्षर। छोटा बताइए।",
        "mr": "हे उत्तर फॉर्मच्या रकान्यात बसणार नाही, जास्तीत जास्त {max} अक्षरे. थोडक्यात सांगा.",
        "en": "This answer does not fit the box on the form, {max} letters at most. Please give a shorter form.",
    },
    "err_too_long_address": {
        "gu": "આખું સરનામું ફોર્મના ખાનામાં નહીં સમાય, વધુમાં વધુ {max} અક્ષર. ફક્ત ઘર નંબર, સોસાયટી કે શેરી, અને વિસ્તાર કહો. શહેર અને રાજ્ય પિન કોડથી લખાશે.",
        "hi": "पूरा पता फ़ॉर्म के खाने में नहीं आएगा, ज़्यादा से ज़्यादा {max} अक्षर। सिर्फ़ मकान नंबर, सोसाइटी या गली, और इलाका बताइए। शहर और राज्य पिन कोड से लिखे जाएँगे।",
        "mr": "पूर्ण पत्ता फॉर्मच्या रकान्यात बसणार नाही, जास्तीत जास्त {max} अक्षरे. फक्त घर क्रमांक, सोसायटी किंवा गल्ली, आणि भाग सांगा. शहर आणि राज्य पिन कोडवरून लिहिले जाईल.",
        "en": "The whole address does not fit the box on the form, {max} letters at most. Say only the house number, the society or street, and the area. The city and state come from the PIN code.",
    },
    "err_date_format": {
        "gu": "તારીખ આ રીતે કહો: દિવસ, મહિનો, વર્ષ. જેમ કે ૧૭ એપ્રિલ ૧૯૯૧.",
        "hi": "तारीख ऐसे बताइए: दिन, महीना, साल। जैसे १७ अप्रैल १९९१।",
        "mr": "तारीख अशी सांगा: दिवस, महिना, वर्ष. जसे १७ एप्रिल १९९१.",
        "en": "Please say the date as day, month, year. For example 17 April 1991.",
    },
    "err_date_invalid": {
        "gu": "આ તારીખ કેલેન્ડરમાં નથી. ફરી તપાસો.",
        "hi": "यह तारीख कैलेंडर में नहीं है। फिर से देखिए।",
        "mr": "ही तारीख कॅलेंडरमध्ये नाही. पुन्हा तपासा.",
        "en": "That date does not exist. Please check it.",
    },
    "err_date_future": {
        "gu": "આ તારીખ ભવિષ્યની છે. ફરી તપાસો.",
        "hi": "यह तारीख भविष्य की है। फिर से देखिए।",
        "mr": "ही तारीख अजून आलेली नाही. पुन्हा तपासा.",
        "en": "That date is in the future. Please check it.",
    },
    "err_date_too_old": {
        "gu": "આ તારીખ બહુ જૂની લાગે છે. ફરી તપાસો.",
        "hi": "यह तारीख बहुत पुरानी लगती है। फिर से देखिए।",
        "mr": "ही तारीख खूप जुनी वाटते. पुन्हा तपासा.",
        "en": "That date looks too old. Please check it.",
    },
    "err_mobile_length": {
        "gu": "મોબાઇલ નંબરમાં ૧૦ અંક હોય છે.",
        "hi": "मोबाइल नंबर में १० अंक होते हैं।",
        "mr": "मोबाईल नंबरमध्ये १० अंक असतात.",
        "en": "A mobile number has 10 digits.",
    },
    "err_mobile_format": {
        "gu": "મોબાઇલ નંબર ૬, ૭, ૮ કે ૯ થી શરૂ થાય છે.",
        "hi": "मोबाइल नंबर ६, ७, ८ या ९ से शुरू होता है।",
        "mr": "मोबाईल नंबर ६, ७, ८ किंवा ९ ने सुरू होतो.",
        "en": "A mobile number starts with 6, 7, 8 or 9.",
    },
    "err_pan_format": {
        "gu": "PAN માં ૧૦ અક્ષર હોય: પહેલા ૫ અક્ષર, પછી ૪ અંક, છેલ્લે ૧ અક્ષર.",
        "hi": "PAN में १० अक्षर होते हैं: पहले ५ अक्षर, फिर ४ अंक, आख़िर में १ अक्षर।",
        "mr": "PAN मध्ये १० अक्षरे असतात: आधी ५ अक्षरे, मग ४ अंक, शेवटी १ अक्षर.",
        "en": "A PAN has 10 characters: 5 letters, then 4 digits, then 1 letter.",
    },
    "err_pan_holder_type": {
        "gu": "આ PAN નો ચોથો અક્ષર ખોટો લાગે છે. PAN કાર્ડ જોઈને ફરી કહો.",
        "hi": "इस PAN का चौथा अक्षर गलत लगता है। PAN कार्ड देखकर फिर से बताइए।",
        "mr": "या PAN चे चौथे अक्षर चुकीचे वाटते. PAN कार्ड बघून पुन्हा सांगा.",
        "en": "The fourth letter of this PAN looks wrong. Please check the PAN card.",
    },
    "warn_pan_surname_mismatch": {
        "gu": "ધ્યાન આપો: PAN નો પાંચમો અક્ષર અટકના પહેલા અક્ષર સાથે મળતો નથી.",
        "hi": "ध्यान दें: PAN का पाँचवाँ अक्षर उपनाम के पहले अक्षर से मेल नहीं खाता।",
        "mr": "लक्ष द्या: PAN चे पाचवे अक्षर आडनावाच्या पहिल्या अक्षराशी जुळत नाही.",
        "en": "Note: the fifth letter of the PAN does not match the first letter of the surname.",
    },
    "err_aadhaar_length": {
        "gu": "આધાર નંબરમાં ૧૨ અંક હોય છે.",
        "hi": "आधार नंबर में १२ अंक होते हैं।",
        "mr": "आधार नंबरमध्ये १२ अंक असतात.",
        "en": "An Aadhaar number has 12 digits.",
    },
    "err_aadhaar_format": {
        "gu": "આધાર નંબર ૦ કે ૧ થી શરૂ થતો નથી.",
        "hi": "आधार नंबर ० या १ से शुरू नहीं होता।",
        "mr": "आधार नंबर ० किंवा १ ने सुरू होत नाही.",
        "en": "An Aadhaar number does not start with 0 or 1.",
    },
    "err_aadhaar_checksum": {
        "gu": "આ આધાર નંબર સાચો લાગતો નથી. કાર્ડ જોઈને ફરી કહો.",
        "hi": "यह आधार नंबर सही नहीं लगता। कार्ड देखकर फिर से बताइए।",
        "mr": "हा आधार नंबर बरोबर वाटत नाही. कार्ड बघून पुन्हा सांगा.",
        "en": "This Aadhaar number does not look valid. Please check the card.",
    },
    "err_ifsc_length": {
        "gu": "IFSC કોડમાં ૧૧ અક્ષર હોય છે.",
        "hi": "IFSC कोड में ११ अक्षर होते हैं।",
        "mr": "IFSC कोडमध्ये ११ अक्षरे असतात.",
        "en": "An IFSC code has 11 characters.",
    },
    "err_ifsc_format": {
        "gu": "IFSC કોડ: ૪ અક્ષર, પછી ૦, પછી ૬ અક્ષર કે અંક.",
        "hi": "IFSC कोड: ४ अक्षर, फिर ०, फिर ६ अक्षर या अंक।",
        "mr": "IFSC कोड: ४ अक्षरे, मग ०, मग ६ अक्षरे किंवा अंक.",
        "en": "An IFSC code is 4 letters, then 0, then 6 letters or digits.",
    },
    "err_pincode_length": {
        "gu": "પિન કોડમાં ૬ અંક હોય છે.",
        "hi": "पिन कोड में ६ अंक होते हैं।",
        "mr": "पिन कोडमध्ये ६ अंक असतात.",
        "en": "A PIN code has 6 digits.",
    },
    "ask_same_as": {
        "gu": "{label} કહો. હાલના સરનામા જેવું જ હોય તો 'એ જ' કહો.",
        "hi": "{label} बताइए। अभी वाले पते जैसा ही हो तो 'वही' कहें।",
        "mr": "{label} सांगा. आत्ताच्या पत्त्यासारखाच असेल तर 'तोच' म्हणा.",
        "en": "Please tell me the {label}. If it is the same as the current address, say 'same'.",
    },
    "confirm_same": {
        "gu": "ફોર્મમાં {label} તરીકે હાલનું સરનામું જ લખાશે: {value}. બરાબર?",
        "hi": "फ़ॉर्म में {label} के रूप में अभी वाला पता ही लिखा जाएगा: {value}। सही है?",
        "mr": "फॉर्ममध्ये {label} म्हणून आत्ताचाच पत्ता लिहिला जाईल: {value}. बरोबर आहे का?",
        "en": "The {label} will be the same as the current address: {value}. Is that right?",
    },
    "product_area_ask": {
        "gu": "ફોર્મ પહેલાં ખાતાની માહિતી. તમારી બેંક શાખા ક્યાં છે: મોટું શહેર, નાનું શહેર કે ગામ?",
        "hi": "फ़ॉर्म से पहले खाते की जानकारी। आपकी बैंक शाखा कहाँ है: बड़ा शहर, छोटा शहर या गाँव?",
        "mr": "फॉर्मच्या आधी खात्याची माहिती. तुमची बँक शाखा कुठे आहे: मोठे शहर, छोटे शहर की गाव?",
        "en": "Before the form, about the account. Where is your branch: a city, a small town or a village?",
    },
    "product_area_balance": {
        "gu": "તમારી શાખા માટે સરેરાશ બેલેન્સ ₹{amount} રાખવાનું.",
        "hi": "आपकी शाखा के लिए औसत बैलेंस ₹{amount} रखना है।",
        "mr": "तुमच्या शाखेत खात्यात सरासरी ₹{amount} बॅलन्स ठेवावा लागतो.",
        "en": "For your branch the average balance to keep is ₹{amount}.",
    },
    "product_decide_ask": {
        "gu": "આ ખાતું ખોલવું છે? 'હા' કહો, અથવા બીજું ખાતું જોવા 'ના' કહો.",
        "hi": "यह खाता खोलना है? 'हाँ' कहें, या दूसरा खाता देखने के लिए 'ना' कहें।",
        "mr": "हे खाते उघडायचे आहे का? 'हो' म्हणा, किंवा दुसरे खाते बघायला 'नाही' म्हणा.",
        "en": "Do you want to open this account? Say 'yes', or 'no' to see another.",
    },
    "scheme_decide_ask": {
        "gu": "આ યોજનાનું ફોર્મ ભરવું છે? 'હા' કહો, અથવા બીજું ફોર્મ જોવા 'ના' કહો.",
        "hi": "इस योजना का फ़ॉर्म भरना है? 'हाँ' कहें, या दूसरा फ़ॉर्म देखने के लिए 'ना' कहें।",
        "mr": "या योजनेचा फॉर्म भरायचा आहे का? 'हो' म्हणा, किंवा दुसरा फॉर्म बघायला 'नाही' म्हणा.",
        "en": "Do you want to fill the form for this scheme? Say 'yes', or 'no' to see another form.",
    },
    "product_go": {
        "gu": "સરસ. હવે ફોર્મ ભરીએ.",
        "hi": "बढ़िया। अब फ़ॉर्म भरते हैं।",
        "mr": "छान. आता फॉर्म भरूया.",
        "en": "Good. Now let us fill the form.",
    },
    "product_other": {
        "gu": "બરાબર. બીજું કયું કામ છે?",
        "hi": "ठीक है। दूसरा कौन सा काम है?",
        "mr": "ठीक आहे. दुसरे कोणते काम आहे?",
        "en": "All right. Which other service do you need?",
    },
    "optional_ask": {
        "gu": "ફોર્મમાં બીજાં ખાના પણ ભરી શકાય, જેમ કે {options}. ભરવું હોય તો ખાનાનું નામ બોલો, નહીં તો 'ના' કહો.",
        "hi": "फ़ॉर्म में और खाने भी भर सकते हैं, जैसे {options}। भरना हो तो खाने का नाम बोलें, नहीं तो 'ना' कहें।",
        "mr": "फॉर्ममध्ये आणखी रकाने भरता येतात, जसे {options}. भरायचा असेल तर रकान्याचे नाव सांगा, नाहीतर 'नाही' म्हणा.",
        "en": "You can also fill other boxes, like {options}. Say the box's name to fill it, or 'no'.",
    },
    "optional_more": {
        "gu": "બીજું કંઈ ભરવું છે? જેમ કે {options}. નહીં તો 'ના' કહો.",
        "hi": "और कुछ भरना है? जैसे {options}। नहीं तो 'ना' कहें।",
        "mr": "आणखी काही भरायचे आहे का? जसे {options}. नाहीतर 'नाही' म्हणा.",
        "en": "Anything else to fill? Like {options}. Or say 'no'.",
    },
    "optional_added": {
        "gu": "બરાબર, {label} પણ ભરીએ.",
        "hi": "ठीक है, {label} भी भरते हैं।",
        "mr": "ठीक आहे, {label} पण भरूया.",
        "en": "All right, let us fill the {label} too.",
    },
    "optional_which": {
        "gu": "કયું ખાનું? જેમ કે {options}.",
        "hi": "कौन सा खाना? जैसे {options}।",
        "mr": "कोणता रकाना? जसे {options}.",
        "en": "Which box? For example {options}.",
    },
    "err_email": {
        "gu": "ઈમેલ સમજાયો નહીં. જેમ કે 'ramesh at gmail dot com' બોલો, અથવા લખો.",
        "hi": "ईमेल समझ नहीं आया। जैसे 'ramesh at gmail dot com' बोलें, या लिखें।",
        "mr": "ईमेल समजला नाही. 'ramesh at gmail dot com' असे बोला, किंवा लिहा.",
        "en": "I did not get the email. Say it like 'ramesh at gmail dot com', or type it.",
    },
    "err_landline": {
        "gu": "STD કોડ સાથે ફોન નંબર બોલો, જેમ કે ૦૭૯ ૨૩૪૫ ૬૭૮૯.",
        "hi": "STD कोड के साथ फ़ोन नंबर बोलें, जैसे ०७९ २३४५ ६७८९।",
        "mr": "STD कोडसह फोन नंबर सांगा, जसे ०२० २३४५ ६७८९.",
        "en": "Say the number with its STD code, like 079 2345 6789.",
    },
    "err_passport": {
        "gu": "પાસપોર્ટ નંબરમાં એક અક્ષર અને ૭ અંક હોય છે, જેમ કે K1234567.",
        "hi": "पासपोर्ट नंबर में एक अक्षर और ७ अंक होते हैं, जैसे K1234567।",
        "mr": "पासपोर्ट नंबरमध्ये एक अक्षर आणि ७ अंक असतात, जसे K1234567.",
        "en": "A passport number is one letter and 7 digits, like K1234567.",
    },
    "spell_ask": {
        "gu": "માફ કરશો. આધાર કાર્ડમાં જેમ લખ્યું છે તેમ નામ એક એક અક્ષર બોલો, જેમ કે 'ઝેડ એ વી ઈ આર'. અથવા નીચે લખી દો.",
        "hi": "माफ़ कीजिए। आधार कार्ड में जैसा लिखा है, नाम एक एक अक्षर बोलें, जैसे 'ज़ेड ए वी ई आर'। या नीचे लिख दें।",
        "mr": "माफ करा. आधार कार्डवर जसे लिहिले आहे तसे नाव एक-एक अक्षर सांगा, जसे 'झेड ए व्ही ई आर'. किंवा खाली लिहा.",
        "en": "Sorry. Spell the name as it is on the Aadhaar card, one letter at a time, like 'Z A V E R'. Or type it below.",
    },
    "spell_ask_phone": {
        "gu": "માફ કરશો. આધાર કાર્ડમાં જેમ લખ્યું છે તેમ નામ એક એક અક્ષર બોલો, જેમ કે 'ઝેડ એ વી ઈ આર'.",
        "hi": "माफ़ कीजिए। आधार कार्ड में जैसा लिखा है, नाम एक एक अक्षर बोलें, जैसे 'ज़ेड ए वी ई आर'।",
        "mr": "माफ करा. आधार कार्डवर जसे लिहिले आहे तसे नाव एक-एक अक्षर सांगा, जसे 'झेड ए व्ही ई आर'.",
        "en": "Sorry. Spell the name as it is on the Aadhaar card, one letter at a time, like 'Z A V E R'.",
    },
    "spell_again": {
        "gu": "અક્ષર સમજાયા નહીં. એક એક અક્ષર બોલો, જેમ કે 'આર એ એમ' અથવા 'R A M'.",
        "hi": "अक्षर समझ नहीं आए। एक एक अक्षर बोलें, जैसे 'आर ए एम' या 'R A M'।",
        "mr": "अक्षरे समजली नाहीत. एक-एक अक्षर सांगा, जसे 'आर ए एम' किंवा 'R A M'.",
        "en": "I did not get the letters. Say one letter at a time, like 'R A M'.",
    },
    "confirm_spelled": {
        "gu": "ફોર્મમાં આમ લખાશે: {letters}. બરાબર?",
        "hi": "फ़ॉर्म में ऐसे लिखा जाएगा: {letters}। सही है?",
        "mr": "फॉर्ममध्ये असे लिहिले जाईल: {letters}. बरोबर आहे का?",
        "en": "The form will say: {letters}. Is that right?",
    },
    "form_restarted": {
        "gu": "બરાબર, ફરીથી બેંક અને ફોર્મ પસંદ કરીએ.",
        "hi": "ठीक है, फिर से बैंक और फ़ॉर्म चुनते हैं।",
        "mr": "ठीक आहे, पुन्हा बँक आणि फॉर्म निवडूया.",
        "en": "All right, let us choose the bank and the form again.",
    },
    "err_account_no": {
        "gu": "ખાતા નંબરમાં ૯ થી ૧૮ અંક હોય છે. એક એક અંક બોલો.",
        "hi": "खाता नंबर में ९ से १८ अंक होते हैं। एक एक अंक बोलें।",
        "mr": "खाते नंबरमध्ये ९ ते १८ अंक असतात. एक-एक अंक सांगा.",
        "en": "An account number has 9 to 18 digits. Say them one by one.",
    },
    "err_pincode_format": {
        "gu": "પિન કોડ ૦ થી શરૂ થતો નથી.",
        "hi": "पिन कोड ० से शुरू नहीं होता।",
        "mr": "पिन कोड ० ने सुरू होत नाही.",
        "en": "A PIN code does not start with 0.",
    },
    "err_amount": {
        "gu": "રકમ સમજાઈ નહીં. જેમ કે 'દોઢ લાખ' કે '૧૫૦૦૦૦' કહો.",
        "hi": "रकम समझ नहीं आई। जैसे 'डेढ़ लाख' या '१५००००' कहिए।",
        "mr": "रक्कम समजली नाही. 'दीड लाख' किंवा '१५००००' असे सांगा.",
        "en": "I did not get the amount. Say for example 'one lakh fifty thousand' or '150000'.",
    },
    "err_enum_no_match": {
        "gu": "આમાંથી એક કહો: {options}.",
        "hi": "इनमें से एक बताइए: {options}।",
        "mr": "यापैकी एक सांगा: {options}.",
        "en": "Please say one of these: {options}.",
    },
    "err_empty": {
        "gu": "મને કંઈ સંભળાયું નહીં.",
        "hi": "मुझे कुछ सुनाई नहीं दिया।",
        "mr": "मला काही ऐकू आले नाही.",
        "en": "I did not hear anything.",
    },
    # --- rules ("say:" keys in rules.json) ---------------------------------
    "minor_account_explain": {
        "gu": "અરજદારની ઉંમર ૧૮ વર્ષથી ઓછી છે, એટલે વાલીનું નામ પણ જોઈશે.",
        "hi": "आवेदक की उम्र १८ साल से कम है, इसलिए अभिभावक का नाम भी चाहिए।",
        "mr": "अर्जदाराचे वय १८ वर्षांपेक्षा कमी आहे, म्हणून पालकाचे नावही लागेल.",
        "en": "The applicant is under 18, so a guardian's name is also needed.",
    },
    # --- global intents ------------------------------------------------------
    "language_changed": {
        "gu": "હવે આપણે ગુજરાતીમાં વાત કરીશું.",
        "hi": "अब हम हिंदी में बात करेंगे।",
        "mr": "आता आपण मराठीत बोलूया.",
        "en": "We will now talk in English.",
    },
    "stopped": {
        "gu": "બરાબર, અહીં અટકીએ. ફરી શરૂ કરવા કંઈ પણ બોલો.",
        "hi": "ठीक है, यहीं रुकते हैं। फिर से शुरू करने के लिए कुछ भी बोलिए।",
        "mr": "ठीक आहे, इथे थांबूया. पुन्हा सुरू करायला काहीही बोला.",
        "en": "All right, we will stop here. Say anything to continue.",
    },
    "resumed": {
        "gu": "ફરી શરૂ કરીએ.",
        "hi": "फिर से शुरू करते हैं।",
        "mr": "पुन्हा सुरू करूया.",
        "en": "Let us continue.",
    },
    "correction_go": {
        "gu": "બરાબર, {label} ફરીથી લઈએ.",
        "hi": "ठीक है, {label} फिर से लेते हैं।",
        "mr": "ठीक आहे, {label} पुन्हा घेऊया.",
        "en": "All right, let us take the {label} again.",
    },
    "correction_which_names": {
        "gu": "કયું બદલવું છે? તેનું નામ કહો. જેમ કે: {names}. કંઈ બદલવું ન હોય તો 'બરાબર' કહો.",
        "hi": "कौन सा बदलना है? उसका नाम बोलिए। जैसे: {names}। कुछ नहीं बदलना हो तो 'सही है' कहिए।",
        "mr": "कोणते बदलायचे आहे? त्याचे नाव सांगा. जसे: {names}.",
        "en": "Which one shall I change? Say its name. For example: {names}. If nothing needs changing, say 'correct'.",
    },
    "box_guess": {
        "gu": "શું તમે '{name}' બદલવા માંગો છો? હા કે ના કહો.",
        "hi": "क्या आप '{name}' बदलना चाहते हैं? हाँ या ना कहिए।",
        "mr": "तुम्हाला '{name}' बदलायचे आहे का? हो किंवा नाही सांगा.",
        "en": "Do you want to change '{name}'? Say yes or no.",
    },
    "correction_which": {
        "gu": "કયું ખાનું બદલવું છે? ખાનાનું નામ કહો.",
        "hi": "कौन-सा खाना बदलना है? खाने का नाम बताइए।",
        "mr": "कोणता रकाना बदलायचा आहे? रकान्याचे नाव सांगा.",
        "en": "Which box do you want to change? Say the name of the box.",
    },
    "help_field": {
        "gu": "હું અત્યારે {label} પૂછું છું. {hint}",
        "hi": "मैं अभी {label} पूछ रही हूँ। {hint}",
        "mr": "मी आत्ता {label} विचारत आहे. {hint}",
        "en": "I am asking for the {label}. {hint}",
    },
    "help_general": {
        "gu": "હું એક પછી એક સવાલ પૂછીશ. જવાબ બોલો કે લખો. 'ફરી બોલો', 'ભાષા બદલો' કે 'બંધ કરો' પણ કહી શકો.",
        "hi": "मैं एक-एक करके सवाल पूछूँगी। जवाब बोलिए या लिखिए। 'फिर से', 'भाषा बदलो' या 'रुको' भी कह सकते हैं।",
        "mr": "मी एक-एक प्रश्न विचारेन. उत्तर बोला किंवा लिहा. 'पुन्हा सांगा', 'भाषा बदला' किंवा 'थांबा' असेही म्हणू शकता.",
        "en": "I ask one question at a time. Speak or type the answer. You can also say 'repeat', 'change language' or 'stop'.",
    },
    # --- help hints per field type -----------------------------------------
    "hint_name": {
        "gu": "નામ જેમ બોલો તેમ, હું અંગ્રેજી મોટા અક્ષરમાં લખીશ.",
        "hi": "नाम जैसे बोलें, मैं अंग्रेज़ी बड़े अक्षरों में लिखूँगी।",
        "mr": "नाव जसे म्हणता तसे सांगा, मी ते इंग्रजी मोठ्या अक्षरांत लिहीन.",
        "en": "Say the name; I will write it in English capitals.",
    },
    "hint_date": {
        "gu": "જેમ કે ૧૭ એપ્રિલ ૧૯૯૧, કે ૧૭/૦૪/૧૯૯૧.",
        "hi": "जैसे १७ अप्रैल १९९१, या १७/०४/१९९१।",
        "mr": "जसे १७ एप्रिल १९९१, किंवा १७/०४/१९९१.",
        "en": "For example 17 April 1991, or 17/04/1991.",
    },
    "hint_mobile_in": {
        "gu": "૧૦ અંકનો મોબાઇલ નંબર.",
        "hi": "१० अंकों का मोबाइल नंबर।",
        "mr": "१० अंकांचा मोबाईल नंबर.",
        "en": "A 10-digit mobile number.",
    },
    "hint_pan": {
        "gu": "PAN કાર્ડ પરનો ૧૦ અક્ષરનો નંબર.",
        "hi": "PAN कार्ड पर लिखा १० अक्षरों का नंबर।",
        "mr": "PAN कार्डवरचा १० अक्षरांचा नंबर.",
        "en": "The 10-character number on the PAN card.",
    },
    "hint_aadhaar": {
        "gu": "આધાર કાર્ડ પરના ૧૨ અંક.",
        "hi": "आधार कार्ड पर लिखे १२ अंक।",
        "mr": "आधार कार्डवरचे १२ अंक.",
        "en": "The 12 digits on the Aadhaar card.",
    },
    "hint_inr_amount": {
        "gu": "રકમ રૂપિયામાં, જેમ કે 'દોઢ લાખ'.",
        "hi": "रकम रुपयों में, जैसे 'डेढ़ लाख'।",
        "mr": "रक्कम रुपयांत, जसे 'दीड लाख'.",
        "en": "The amount in rupees, for example 'one lakh fifty thousand'.",
    },
    "hint_enum": {
        "gu": "આમાંથી એક: {options}.",
        "hi": "इनमें से एक: {options}।",
        "mr": "यापैकी एक: {options}.",
        "en": "One of: {options}.",
    },
    "hint_other": {
        "gu": "જવાબ બોલો કે લખો.",
        "hi": "जवाब बोलिए या लिखिए।",
        "mr": "उत्तर बोला किंवा लिहा.",
        "en": "Speak or type the answer.",
    },
    # --- read-back and confirmation ----------------------------------------
    "read_back": {
        "gu": "ફોર્મમાં આ લખ્યું છે: {items}. બધું બરાબર છે?",
        "hi": "फ़ॉर्म में यह लिखा है: {items}। सब सही है?",
        "mr": "फॉर्ममध्ये हे लिहिले आहे: {items}. सगळे बरोबर आहे का?",
        "en": "The form says: {items}. Is everything correct?",
    },
    # A value offered from the postal directory for the PIN code just given.
    "confirm_derived": {
        "gu": "પિન કોડ પ્રમાણે {label}: {value}. બરાબર?",
        "hi": "पिन कोड के अनुसार {label}: {value}। सही है?",
        "mr": "पिन कोडप्रमाणे {label}: {value}. बरोबर आहे का?",
        "en": "From the PIN code, the {label} is: {value}. Is that right?",
    },
    # The form cannot be made for this person (a rule refused it). Where the conversation rests.
    "not_eligible_stop": {
        "gu": "તેથી આ ફોર્મ બનાવી શકાશે નહીં. જવાબ ખોટો હોય તો તે બદલવા કહો, અથવા બીજું ફોર્મ ભરવા 'ફોર્મ બદલો' કહો.",
        "hi": "इसलिए यह फ़ॉर्म नहीं बनाया जा सकता। जवाब ग़लत हो तो उसे बदलने को कहिए, या दूसरा फ़ॉर्म भरने के लिए 'फ़ॉर्म बदलो' कहिए।",
        "mr": "म्हणून हा फॉर्म बनवता येणार नाही. उत्तर चुकले असेल तर ते बदलायला सांगा, किंवा दुसरा फॉर्म भरायला 'फॉर्म बदला' म्हणा.",
        "en": "So this form cannot be made. If an answer was wrong, ask to change it, or say 'change form' to fill another one.",
    },
    # A name printed in three sections: the real limit of each part.
    "err_too_long_parts": {
        "gu": "આ નામ ફોર્મનાં ખાનાંમાં નહીં સમાય: પહેલું નામ {first} અક્ષર, વચ્ચેનું {middle}, અટક {last} અક્ષર સુધી. ટૂંકું કહો.",
        "hi": "यह नाम फ़ॉर्म के खानों में नहीं आएगा: पहला नाम {first} अक्षर, बीच का {middle}, उपनाम {last} अक्षर तक। छोटा बताइए।",
        "mr": "हे नाव फॉर्मच्या रकान्यांत बसणार नाही: पहिले नाव {first} अक्षरांपर्यंत, मधले {middle}, आडनाव {last} अक्षरांपर्यंत. थोडक्यात सांगा.",
        "en": "This name does not fit the boxes on the form: first name up to {first} letters, middle {middle}, surname {last}. Please give a shorter form.",
    },
    # After three failed tries: how to leave the box.
    "skip_hint": {
        "gu": "ન ફાવે તો 'નથી' કહો. એ ખાનું ખાલી રહેશે અને બેંકમાં હાથથી લખી શકાશે.",
        "hi": "न हो पाए तो 'नहीं है' कहिए। वह खाना ख़ाली रहेगा और बैंक में हाथ से लिखा जा सकेगा।",
        "mr": "जमत नसेल तर 'नाही आहे' म्हणा. तो रकाना रिकामा राहील आणि बँकेत हाताने लिहिता येईल.",
        "en": "If it does not work, say 'I don't have it'. The box will stay empty and can be written by hand at the bank.",
    },
    "warn_two_digit_year": {
        "gu": "વર્ષ બે આંકડામાં કહ્યું હતું, પૂરું વર્ષ તપાસી લો.",
        "hi": "साल दो अंकों में बताया गया था, पूरा साल जाँच लें।",
        "mr": "वर्ष दोन अंकांत सांगितले होते, पूर्ण वर्ष तपासून घ्या.",
        "en": "The year was given as two digits. Please check the full year.",
    },
    # An amount for a month, said where the form asks for a year: twelve times it is held.
    "warn_monthly_amount": {
        "gu": "તમે મહિનાની રકમ કહી. ફોર્મમાં વર્ષની રકમ લખાય છે, એટલે મેં તેને બાર વડે ગુણી છે.",
        "hi": "आपने महीने की रकम बताई। फ़ॉर्म में साल की रकम लिखी जाती है, इसलिए मैंने उसे बारह से गुणा किया है।",
        "mr": "तुम्ही महिन्याची रक्कम सांगितली. फॉर्ममध्ये वर्षाची रक्कम लिहितात, म्हणून मी ती बाराने गुणली आहे.",
        "en": "You gave the amount for a month. The form asks for a year, so I multiplied it by twelve.",
    },
    # The customer has no answer for a box now ("I don't have it", "later").
    "skip_later": {
        "gu": "ભલે, {label} પછી પૂછીશ.",
        "hi": "ठीक है, {label} बाद में पूछूँगा।",
        "mr": "ठीक आहे, {label} नंतर विचारेन.",
        "en": "All right, I will ask for the {label} later.",
    },
    "skip_left_blank": {
        "gu": "ભલે, {label} ખાલી રાખું છું. બેંકમાં જાતે હાથથી લખજો.",
        "hi": "ठीक है, {label} ख़ाली छोड़ रहा हूँ। बैंक में ख़ुद हाथ से लिख दीजिए।",
        "mr": "ठीक आहे, {label} रिकामे ठेवत आहे. बँकेत स्वतः हाताने लिहा.",
        "en": "All right, I am leaving the {label} empty. Write it by hand at the bank.",
    },
    "skip_optional": {
        "gu": "ભલે, {label} નથી ભરતા.",
        "hi": "ठीक है, {label} नहीं भरते।",
        "mr": "ठीक आहे, {label} भरत नाही.",
        "en": "All right, we will not fill the {label}.",
    },
    "read_back_phone": {
        "gu": "એક વાર સાંભળી લો. {items}. આ બરાબર છે?",
        "hi": "एक बार सुन लीजिए। {items}। यह सही है?",
        "mr": "एकदा ऐकून घ्या. {items}. हे बरोबर आहे का?",
        "en": "Please listen once. {items}. Is this correct?",
    },
    "phone_making": {
        "gu": "એક ક્ષણ, ફોર્મ બનાવું છું.",
        "hi": "एक क्षण, फ़ॉर्म बना रही हूँ।",
        "mr": "एक क्षण, फॉर्म बनवत आहे.",
        "en": "One moment, I am making the form.",
    },
    "phone_sending": {
        "gu": "એક ક્ષણ, મોકલું છું.",
        "hi": "एक क्षण, भेज रही हूँ।",
        "mr": "एक क्षण, पाठवत आहे.",
        "en": "One moment, I am sending it.",
    },
    # A long form is read back part by part: nobody can check twenty values in one sentence.
    "read_back_part": {
        "gu": "ભાગ {n} / {total}: {items}. આ ભાગ બરાબર છે?",
        "hi": "भाग {n} / {total}: {items}। यह भाग सही है?",
        "mr": "भाग {n} / {total}: {items}. हा भाग बरोबर आहे का?",
        "en": "Part {n} of {total}: {items}. Is this part correct?",
    },
    # A low-risk box is written at once and echoed; the next question follows.
    # On a call the acknowledgement takes turns between these three (see _accept).
    "implicit_ack_ok": {
        "gu": "ભલે. {label}: {value}.",
        "hi": "ठीक है। {label}: {value}।",
        "mr": "ठीक आहे. {label}: {value}.",
        "en": "All right. {label}: {value}.",
    },
    "implicit_ack_good": {
        "gu": "સરસ. {label}: {value}.",
        "hi": "अच्छा। {label}: {value}।",
        "mr": "छान. {label}: {value}.",
        "en": "Good. {label}: {value}.",
    },
    "implicit_ack": {
        "gu": "{label}: {value} — લખી લીધું.",
        "hi": "{label}: {value} — लिख लिया।",
        "mr": "{label}: {value} — लिहून घेतले.",
        "en": "{label}: {value} — noted.",
    },
    "implicit_hint": {
        "gu": "ખોટું હોય તો 'ના' કહો.",
        "hi": "ग़लत हो तो 'नहीं' कहें।",
        "mr": "चुकले असेल तर 'नाही' म्हणा.",
        "en": "Say 'no' if that is wrong.",
    },
    # Two answers that do not agree (app.forms.crosscheck). Short, and never a technical word.
    "cross_pin_state_mismatch": {
        "gu": "ધ્યાન આપો: આ પિન કોડ તમે કહેલા રાજ્યનો લાગતો નથી. ખોટો હોય તો 'પિન કોડ બદલો' કહો.",
        "hi": "ध्यान दें: यह पिन कोड आपके बताए राज्य का नहीं लगता। ग़लत हो तो 'पिन कोड बदलो' कहें।",
        "mr": "लक्ष द्या: हा पिन कोड तुम्ही सांगितलेल्या राज्याचा वाटत नाही. चुकला असेल तर 'पिन कोड बदला' म्हणा.",
        "en": "Please note: this PIN code does not look like one of the state you gave. If it is wrong, say 'change the PIN code'.",
    },
    "cross_ifsc_bank_mismatch": {
        "gu": "ધ્યાન આપો: આ IFSC કોડ તમે કહેલી બેંકનો નથી લાગતો. પાસબુક કે ચેકમાં જોઈ લો.",
        "hi": "ध्यान दें: यह IFSC कोड आपके बताए बैंक का नहीं लगता। पासबुक या चेक में देख लें।",
        "mr": "लक्ष द्या: हा IFSC कोड तुम्ही सांगितलेल्या बँकेचा वाटत नाही. पासबुक किंवा चेकवर बघून घ्या.",
        "en": "Please note: this IFSC code does not look like the bank you named. Check it in the passbook or on a cheque.",
    },
    "cross_same_account": {
        # A statement only: the question for the box follows by itself.
        "gu": "બંને ખાતા નંબર એક જ છે. જેને પૈસા મોકલવા છે તેનો નંબર જોઈએ.",
        "hi": "दोनों खाता नंबर एक ही हैं। जिसे पैसे भेजने हैं उसका नंबर चाहिए।",
        "mr": "दोन्ही खाते नंबर एकच आहेत. ज्याला पैसे पाठवायचे आहेत त्याचा नंबर हवा.",
        "en": "Both account numbers are the same. I need the number of the person you are paying.",
    },
    "cross_amount_words_mismatch": {
        "gu": "આંકડામાં અને શબ્દોમાં રકમ જુદી છે. ફરીથી કહો.",
        "hi": "अंकों में और शब्दों में राशि अलग है। फिर से बताइए।",
        "mr": "आकड्यांत आणि शब्दांत रक्कम वेगळी आहे. पुन्हा सांगा.",
        "en": "The amount in words is not the amount in figures. Please say it again.",
    },
    "cross_dob_impossible": {
        "gu": "આ જન્મ તારીખ સાચી ન હોઈ શકે. ફરીથી કહો.",
        "hi": "यह जन्म तिथि सही नहीं हो सकती। फिर से बताइए।",
        "mr": "ही जन्मतारीख बरोबर असू शकत नाही. पुन्हा सांगा.",
        "en": "This date of birth cannot be right. Please say it again.",
    },
    "cross_guardian_minor": {
        "gu": "વાલી ૧૮ વર્ષ કે તેથી મોટા હોવા જોઈએ. વાલીની જન્મ તારીખ ફરીથી કહો.",
        "hi": "अभिभावक 18 साल या उससे बड़े होने चाहिए। अभिभावक की जन्म तिथि फिर से बताइए।",
        "mr": "पालक १८ वर्षांचे किंवा त्याहून मोठे असावेत. पालकाची जन्मतारीख पुन्हा सांगा.",
        "en": "The guardian must be 18 or older. Please say the guardian's date of birth again.",
    },
    "cross_service_age_mismatch": {
        "gu": "આ જન્મ તારીખ આ ખાતા સાથે મેળ ખાતી નથી. જન્મ તારીખ ફરીથી કહો.",
        "hi": "यह जन्म तिथि इस खाते से मेल नहीं खाती। जन्म तिथि फिर से बताइए।",
        "mr": "ही जन्मतारीख या खात्याशी जुळत नाही. जन्मतारीख पुन्हा सांगा.",
        "en": "This date of birth does not go with this kind of account. Please say the date of birth again.",
    },
    "cross_nominee_is_applicant": {
        "gu": "ધ્યાન આપો: નોમિનીનું નામ અને ખાતાધારકનું નામ એક જ છે. નોમિની બીજી વ્યક્તિ હોવી જોઈએ.",
        "hi": "ध्यान दें: नॉमिनी का नाम और खाताधारक का नाम एक ही है। नॉमिनी कोई दूसरा व्यक्ति होना चाहिए।",
        "mr": "लक्ष द्या: नॉमिनीचे नाव आणि खातेदाराचे नाव एकच आहे. नॉमिनी दुसरी व्यक्ती असावी.",
        "en": "Please note: the nominee has the same name as the account holder. A nominee should be another person.",
    },
    # Before the final yes: how many checks the form passed (app.forms.preflight.checklist).
    "checks_passed": {
        "gu": "ફોર્મની {n} ચકાસણી પાસ થઈ.",
        "hi": "फ़ॉर्म की {n} जाँच पास हुईं।",
        "mr": "फॉर्मच्या {n} तपासण्या बरोबर निघाल्या.",
        "en": "The form passed {n} checks.",
    },
    "final_confirm": {
        "gu": "હવે ફોર્મ બનાવું? 'હા, ફોર્મ બનાવો' કહો.",
        "hi": "अब फ़ॉर्म बनाऊँ? 'हाँ, फ़ॉर्म बनाओ' कहिए।",
        "mr": "आता फॉर्म बनवू का? 'हो, फॉर्म बनवा' म्हणा.",
        "en": "Shall I make the form now? Say 'yes, make the form'.",
    },
    "confirmed": {
        "gu": "આભાર. ફોર્મ તૈયાર થાય છે. પ્રિન્ટ કાઢી, સહી કરી, બેંકમાં આપજો. સહીની જગ્યા ખાલી રાખી છે.",
        "hi": "धन्यवाद। फ़ॉर्म तैयार हो रहा है। प्रिंट निकालकर, हस्ताक्षर करके, बैंक में दीजिए। हस्ताक्षर की जगह खाली छोड़ी है।",
        "mr": "धन्यवाद. फॉर्म तयार होत आहे. प्रिंट काढा, सही करा आणि बँकेत द्या. सहीची जागा रिकामी ठेवली आहे.",
        "en": "Thank you. The form is being made. Print it, sign it and hand it in at the bank. The signature box is left empty.",
    },
    # --- sending the form (WhatsApp, email) -------------------------------------
    # The message that travels with the file. It says how the file opens; never the password.
    "send_caption": {
        "gu": "બોલો સેવા: તમારું ભરેલું ફોર્મ. {rule} પ્રિન્ટ કાઢી, સહી કરી, બેંકમાં આપજો. કોઈને OTP કે PIN આપશો નહીં.",
        "hi": "बोलो सेवा: आपका भरा हुआ फ़ॉर्म। {rule} प्रिंट निकालकर, हस्ताक्षर करके, बैंक में दीजिए। किसी को OTP या PIN न दें।",
        "mr": "बोलो सेवा: तुमचा भरलेला फॉर्म. {rule} प्रिंट काढा, सही करा आणि बँकेत द्या. कोणालाही OTP किंवा PIN देऊ नका.",
        "en": "Bolo Seva: your filled form. {rule} Print it, sign it and hand it in at the bank. Never give anyone an OTP or a PIN.",
    },
    "send_rule_dob": {
        "gu": "ફાઇલ ખોલવાનો પાસવર્ડ તમારી જન્મ તારીખ છે, આઠ આંકડામાં: દિવસ, મહિનો, વર્ષ (જેમ કે 17041991).",
        "hi": "फ़ाइल खोलने का पासवर्ड आपकी जन्म तिथि है, आठ अंकों में: दिन, महीना, साल (जैसे 17041991)।",
        "mr": "फाइल उघडण्याचा पासवर्ड म्हणजे तुमची जन्मतारीख, आठ अंकांत: दिवस, महिना, वर्ष (जसे 17041991).",
        "en": "The password to open the file is your date of birth as eight digits: day, month, year (like 17041991).",
    },
    "send_rule_mobile6": {
        "gu": "ફાઇલ ખોલવાનો પાસવર્ડ તમારા મોબાઇલ નંબરના છેલ્લા છ આંકડા છે.",
        "hi": "फ़ाइल खोलने का पासवर्ड आपके मोबाइल नंबर के आख़िरी छह अंक हैं।",
        "mr": "फाइल उघडण्याचा पासवर्ड म्हणजे तुमच्या मोबाईल नंबरचे शेवटचे सहा अंक.",
        "en": "The password to open the file is the last six digits of your mobile number.",
    },
    "send_rule_none": {"gu": "", "hi": "", "mr": "", "en": ""},
    # --- the WhatsApp chat ---------------------------------------------------------
    "wa_how_to": {
        "gu": "જવાબ લખીને કે વોઇસ નોટથી આપો. તમારી વિગતો ભૂંસવા DELETE લખો.",
        "hi": "जवाब लिखकर या वॉइस नोट से दीजिए। अपनी जानकारी मिटाने के लिए DELETE लिखिए।",
        "mr": "उत्तर लिहून किंवा व्हॉइस नोटने द्या. तुमची माहिती पुसायला DELETE लिहा.",
        "en": "Answer by typing or by a voice note. Send DELETE to erase your details.",
    },
    "wa_deleted": {
        "gu": "તમારી બધી વિગતો ભૂંસી નાખી. ફરી શરૂ કરવા 'નમસ્તે' લખો.",
        "hi": "आपकी सारी जानकारी मिटा दी गई। फिर शुरू करने के लिए 'नमस्ते' लिखिए।",
        "mr": "तुमची सगळी माहिती पुसली. पुन्हा सुरू करायला 'नमस्कार' लिहा.",
        "en": "All your details are erased. Send 'hi' to start again.",
    },
    "wa_stopped": {
        "gu": "ભલે, અહીં અટકીએ. આગળ વધવા જવાબ મોકલો. વિગતો ભૂંસવા DELETE લખો.",
        "hi": "ठीक है, यहीं रुकते हैं। आगे बढ़ने के लिए जवाब भेजिए। जानकारी मिटाने के लिए DELETE लिखिए।",
        "mr": "ठीक आहे, इथे थांबूया. पुढे जायला उत्तर पाठवा. माहिती पुसायला DELETE लिहा.",
        "en": "All right, we stop here. Send your answer to go on. Send DELETE to erase your details.",
    },
    "wa_voice_unavailable": {
        "gu": "માફ કરશો, વોઇસ નોટ સમજાઈ નહીં. કૃપા કરીને જવાબ લખીને મોકલો.",
        "hi": "माफ़ कीजिए, वॉइस नोट समझ नहीं आया। कृपया जवाब लिखकर भेजिए।",
        "mr": "माफ करा, व्हॉइस नोट समजली नाही. कृपया उत्तर लिहून पाठवा.",
        "en": "Sorry, I could not make out the voice note. Please type your answer.",
    },
    "wa_text_or_voice_only": {
        "gu": "હું ફક્ત લખાણ અને વોઇસ નોટ સમજું છું. કૃપા કરીને જવાબ લખો કે બોલો.",
        "hi": "मैं सिर्फ़ लिखा हुआ और वॉइस नोट समझता हूँ। कृपया जवाब लिखिए या बोलिए।",
        "mr": "मला फक्त लिहिलेले उत्तर आणि व्हॉइस नोट समजते. कृपया उत्तर लिहा किंवा बोला.",
        "en": "I understand only text and voice notes. Please type or speak your answer.",
    },
    "wa_one_at_a_time": {
        "gu": "એક સમયે એક જવાબ મોકલો. હું જવાબ આપું પછી આગળ લખો.",
        "hi": "एक बार में एक जवाब भेजिए। मेरे जवाब के बाद आगे लिखिए।",
        "mr": "एका वेळी एकच उत्तर पाठवा. माझे उत्तर आल्यावर पुढे लिहा.",
        "en": "Please send one answer at a time, and wait for my reply.",
    },
    # The delivery question, after the final yes. Only asked when a channel can send.
    "deliver_offer_whatsapp": {
        "gu": "ફોર્મ તૈયાર છે. તમારા WhatsApp પર મોકલું? નંબરના છેલ્લા ચાર આંકડા: {digits}. 'હા' કે 'ના' કહો.",
        "hi": "फ़ॉर्म तैयार है। आपके WhatsApp पर भेजूँ? नंबर के आख़िरी चार अंक: {digits}। 'हाँ' या 'नहीं' कहिए।",
        "mr": "फॉर्म तयार आहे. तुमच्या WhatsApp वर पाठवू का? नंबरचे शेवटचे चार अंक: {digits}. 'हो' किंवा 'नाही' म्हणा.",
        "en": "The form is ready. Shall I send it to your WhatsApp? The number ends in {digits}. Say 'yes' or 'no'.",
    },
    "deliver_ask_mobile": {
        "gu": "ફોર્મ કયા WhatsApp નંબર પર મોકલું? દસ આંકડાનો નંબર કહો. ન મોકલવું હોય તો 'ના' કહો.",
        "hi": "फ़ॉर्म किस WhatsApp नंबर पर भेजूँ? दस अंकों का नंबर बताइए। न भेजना हो तो 'नहीं' कहिए।",
        "mr": "फॉर्म कोणत्या WhatsApp नंबरवर पाठवू? दहा अंकांचा नंबर सांगा. पाठवायचा नसेल तर 'नाही' म्हणा.",
        "en": "Which WhatsApp number shall I send the form to? Say the ten digits. Say 'no' if you do not want it sent.",
    },
    "deliver_ask_email": {
        "gu": "ફોર્મ ઇમેલથી મોકલું? ઇમેલ સરનામું લખો કે બોલો. ન મોકલવું હોય તો 'ના' કહો.",
        "hi": "फ़ॉर्म ईमेल से भेजूँ? ईमेल पता लिखिए या बोलिए। न भेजना हो तो 'नहीं' कहिए।",
        "mr": "फॉर्म ईमेलने पाठवू का? ईमेल पत्ता लिहा किंवा सांगा. पाठवायचा नसेल तर 'नाही' म्हणा.",
        "en": "Shall I send the form by email? Type or say the email address. Say 'no' if you do not want it sent.",
    },
    "deliver_confirm_mobile": {
        "gu": "આ નંબર પર મોકલું? એક એક અંક: {digits}. બરાબર?",
        "hi": "इस नंबर पर भेजूँ? एक-एक अंक: {digits}। सही है?",
        "mr": "या नंबरवर पाठवू का? एक-एक अंक: {digits}. बरोबर आहे का?",
        "en": "Shall I send it to this number? Digit by digit: {digits}. Is that right?",
    },
    "deliver_confirm_email": {
        "gu": "આ સરનામે મોકલું? એક એક અક્ષર: {letters}. બરાબર?",
        "hi": "इस पते पर भेजूँ? एक-एक अक्षर: {letters}। सही है?",
        "mr": "या पत्त्यावर पाठवू का? एक-एक अक्षर: {letters}. बरोबर आहे का?",
        "en": "Shall I send it to this address? Letter by letter: {letters}. Is that right?",
    },
    "deliver_bad_mobile": {
        "gu": "આ નંબર બરાબર લાગતો નથી. દસ આંકડાનો મોબાઇલ નંબર ફરીથી કહો.",
        "hi": "यह नंबर सही नहीं लगता। दस अंकों का मोबाइल नंबर फिर से बताइए।",
        "mr": "हा नंबर बरोबर वाटत नाही. दहा अंकांचा मोबाईल नंबर पुन्हा सांगा.",
        "en": "That number does not look right. Please say the ten-digit mobile number again.",
    },
    "deliver_bad_email": {
        "gu": "આ ઇમેલ સરનામું સમજાયું નહીં. કૃપા કરીને લખી આપો.",
        "hi": "यह ईमेल पता समझ नहीं आया। कृपया लिख दीजिए।",
        "mr": "हा ईमेल पत्ता समजला नाही. कृपया लिहून द्या.",
        "en": "I could not make out that email address. Please type it.",
    },
    "deliver_sent_whatsapp": {
        "gu": "ફોર્મ WhatsApp પર મોકલી દીધું.",
        "hi": "फ़ॉर्म WhatsApp पर भेज दिया।",
        "mr": "फॉर्म WhatsApp वर पाठवला.",
        "en": "The form has been sent to WhatsApp.",
    },
    "deliver_sent_email": {
        "gu": "ફોર્મ ઇમેલથી મોકલી દીધું.",
        "hi": "फ़ॉर्म ईमेल से भेज दिया।",
        "mr": "फॉर्म ईमेलने पाठवला.",
        "en": "The form has been sent by email.",
    },
    "deliver_declined": {
        "gu": "ભલે, નથી મોકલતો. ફોર્મ અહીંથી ડાઉનલોડ કરી શકાશે.",
        "hi": "ठीक है, नहीं भेज रहा। फ़ॉर्म यहाँ से डाउनलोड किया जा सकता है।",
        "mr": "ठीक आहे, पाठवत नाही. फॉर्म इथून डाउनलोड करता येईल.",
        "en": "All right, I will not send it. The form can be downloaded here.",
    },
    "deliver_not_on_whatsapp": {
        "gu": "આ નંબર WhatsApp પર નથી. ફોર્મ અહીંથી ડાઉનલોડ કરી શકાશે.",
        "hi": "यह नंबर WhatsApp पर नहीं है। फ़ॉर्म यहाँ से डाउनलोड किया जा सकता है।",
        "mr": "हा नंबर WhatsApp वर नाही. फॉर्म इथून डाउनलोड करता येईल.",
        "en": "This number is not on WhatsApp. The form can be downloaded here.",
    },
    "deliver_failed": {
        "gu": "ફોર્મ મોકલી શકાયું નહીં. ફોર્મ અહીંથી ડાઉનલોડ કરી શકાશે.",
        "hi": "फ़ॉर्म भेजा नहीं जा सका। फ़ॉर्म यहाँ से डाउनलोड किया जा सकता है।",
        "mr": "फॉर्म पाठवता आला नाही. फॉर्म इथून डाउनलोड करता येईल.",
        "en": "The form could not be sent. It can be downloaded here.",
    },
    "email_subject": {
        "gu": "બોલો સેવા: તમારું ભરેલું ફોર્મ",
        "hi": "बोलो सेवा: आपका भरा हुआ फ़ॉर्म",
        "mr": "बोलो सेवा: तुमचा भरलेला फॉर्म",
        "en": "Bolo Seva: your filled form",
    },
    # After the final yes: what to carry to the branch (the service's "documents").
    "carry_documents": {
        "gu": "બેંકમાં સાથે લઈ જાઓ: {items}.",
        "hi": "बैंक में साथ ले जाएँ: {items}।",
        "mr": "बँकेत सोबत घेऊन जा: {items}.",
        "en": "Take these to the bank: {items}.",
    },
    # --- Government scheme packs (PMJJBY, PMSBY, APY): "say:" keys of their rules.json.
    # No age and no rupee figure is written here: the limits live in each pack's
    # rules.json, with the source and the date, because a notification changes them.
    "scheme_age_outside": {
        "gu": "તમારી જન્મ તારીખ પ્રમાણે તમારી ઉંમર આ યોજનાની વય મર્યાદાની બહાર છે, એટલે બેંક આ ફોર્મ સ્વીકારશે નહીં. મેં બાકીના પ્રશ્નો બંધ કર્યા છે. જન્મ તારીખ ખોટી હોય તો કહો 'જન્મ તારીખ બદલો'.",
        "hi": "आपकी जन्म तिथि के अनुसार आपकी उम्र इस योजना की आयु सीमा से बाहर है, इसलिए बैंक यह फ़ॉर्म स्वीकार नहीं करेगा। मैंने बाकी सवाल बंद कर दिए हैं। जन्म तिथि गलत हो तो कहें 'जन्म तिथि बदलो'।",
        "mr": "तुमच्या जन्मतारखेप्रमाणे तुमचे वय या योजनेच्या वयाच्या मर्यादेबाहेर आहे, म्हणून बँक हा फॉर्म घेणार नाही. मी बाकीचे प्रश्न थांबवले आहेत. जन्मतारीख चुकली असेल तर 'जन्मतारीख बदला' म्हणा.",
        "en": "By your date of birth, your age is outside this scheme's age limits, so the bank will not accept this form. I have stopped the remaining questions. If the date of birth is wrong, say 'change the date of birth'.",
    },
    "aof_gu_minor_not_here": {
        "gu": "૧૮ વર્ષથી નાના બાળકના ખાતા માટે વાલીની વિગતો જોઈએ, અને આ ગુજરાતી ફોર્મમાં એ ખાના હજી તૈયાર નથી. 'વ્યક્તિગત ખાતું ખોલવાનું ફોર્મ' પસંદ કરો, તેમાં બાળકનું ખાતું ભરી શકાય છે.",
        "hi": "18 साल से छोटे बच्चे के खाते के लिए अभिभावक का विवरण चाहिए, और इस गुजराती फॉर्म में वे खाने अभी तैयार नहीं हैं। 'व्यक्तिगत खाता खोलने का फॉर्म' चुनें, उसमें बच्चे का खाता भरा जा सकता है।",
        "mr": "१८ वर्षांखालील मुलाच्या खात्यासाठी पालकाची माहिती लागते, आणि या गुजराती फॉर्ममध्ये ती जागा अजून तयार नाही. 'वैयक्तिक खाते उघडण्याचा फॉर्म' निवडा, त्यात मुलाचे खाते भरता येते.",
        "en": "A child's account under 18 needs the guardian's details, and those boxes of this Gujarati form are not ready yet. Choose the 'Account Opening Form for Individuals'; it can fill a child's account.",
    },
    "rekyc_gu_minor_not_here": {
        "gu": "૧૮ વર્ષથી નાના બાળકનું રી-કેવાયસી વાલી સાથે શાખામાં થાય છે, આ ફોર્મ ફક્ત મોટા માટે ભરાય છે. બાળક અને વાલી બંનેને લઈને શાખામાં જાઓ.",
        "hi": "18 साल से छोटे बच्चे का री-केवाईसी अभिभावक के साथ शाखा में होता है, यह फॉर्म केवल बड़ों के लिए भरा जाता है। बच्चे और अभिभावक दोनों को लेकर शाखा जाएँ।",
        "mr": "१८ वर्षांखालील मुलाचे री-केवायसी पालकासोबत शाखेत होते, हा फॉर्म फक्त मोठ्यांसाठी भरला जातो. मूल आणि पालक दोघांना घेऊन शाखेत जा.",
        "en": "A child under 18 does Re-KYC at the branch with a guardian; this form is filled only for adults. Take the child and the guardian to the branch.",
    },
    "apy_tax_payer_not_eligible": {
        "gu": "યોજનાના નિયમ પ્રમાણે ઇન્કમ ટેક્સ ભરનાર વ્યક્તિ અટલ પેન્શન યોજનામાં જોડાઈ શકતી નથી, એટલે બેંક આ ફોર્મ સ્વીકારશે નહીં. મેં બાકીના પ્રશ્નો બંધ કર્યા છે. જવાબ ખોટો હોય તો 'ના' કહો.",
        "hi": "योजना के नियम के अनुसार आयकर भरने वाला व्यक्ति अटल पेंशन योजना में शामिल नहीं हो सकता, इसलिए बैंक यह फ़ॉर्म स्वीकार नहीं करेगा। मैंने बाकी सवाल बंद कर दिए हैं। जवाब गलत हो तो 'नहीं' कहें।",
        "mr": "योजनेच्या नियमाप्रमाणे इन्कम टॅक्स भरणारी व्यक्ती अटल पेन्शन योजनेत सामील होऊ शकत नाही, म्हणून बँक हा फॉर्म घेणार नाही. मी बाकीचे प्रश्न थांबवले आहेत. उत्तर चुकले असेल तर 'नाही' म्हणा.",
        "en": "By the scheme's rules an income-tax payer cannot join Atal Pension Yojana, so the bank will not accept this form. I have stopped the remaining questions. If that answer was wrong, say 'no'.",
    },
    "apy_fatca_declaration_by_hand": {
        "gu": "તમે હા કહ્યું, એટલે બેંકને આ ફોર્મના પછીના પાનાં પરનું FATCA/CRS ઘોષણાપત્ર પણ જોઈશે. એ પાનાં હું ભરી શકતો નથી; શાખામાં હાથથી ભરજો.",
        "hi": "आपने हाँ कहा, इसलिए बैंक को इस फ़ॉर्म के अगले पन्नों का FATCA/CRS घोषणा-पत्र भी चाहिए। वे पन्ने मैं नहीं भर सकता; शाखा में हाथ से भर लें।",
        "mr": "तुम्ही हो म्हणालात, म्हणून बँकेला या फॉर्मच्या पुढच्या पानांवरचे FATCA/CRS घोषणापत्रही लागेल. ती पाने मी भरू शकत नाही; शाखेत हाताने भरा.",
        "en": "Because you said yes, the bank also needs the FATCA/CRS declaration on the next pages of this form. I cannot fill those pages; please fill them by hand at the branch.",
    },
    # --- Voice over the socket (V-2): spoken while the customer waits, and after a long silence.
    "one_moment": {"gu": "એક ક્ષણ.", "hi": "एक क्षण।", "mr": "एक मिनिट.", "en": "One moment."},
    "still_there": {
        "gu": "તમે હજી અહીં છો? તૈયાર હો ત્યારે જવાબ બોલો.",
        "hi": "क्या आप अभी यहाँ हैं? तैयार हों तब जवाब बोलिए।",
        "mr": "तुम्ही अजून इथे आहात का? तयार झालात की उत्तर सांगा.",
        "en": "Are you still there? Speak your answer when you are ready.",
    },
    # --- A phone call (C2): app/channels/phone.py. Every line here is spoken, so it is short.
    # Nothing promises what does not exist: no SMS, no later call, no recording.
    "phone_intro": {
        "gu": "નમસ્તે, હું બોલો સેવા. બેંકનું ફોર્મ ભરવામાં તમારી મદદ કરીશ. આ કોલ રેકોર્ડ થતો નથી.",
        "hi": "नमस्ते, मैं बोलो सेवा हूँ। बैंक का फ़ॉर्म भरने में आपकी मदद करूँगी। यह कॉल रिकॉर्ड नहीं होती।",
        "mr": "नमस्कार, मी बोलो सेवा. बँकेचा फॉर्म भरायला तुम्हाला मदत करेन. हा कॉल रेकॉर्ड होत नाही.",
        "en": "Hello, I am Bolo Seva. I will help you fill a bank form. This call is not recorded.",
    },
    "phone_keys": {
        "gu": "હા માટે 1 અને ના માટે 2 દબાવી શકો. નંબર બટનથી લખી હેશ દબાવી શકો.",
        "hi": "हाँ के लिए 1 और नहीं के लिए 2 दबा सकते हैं। नंबर बटन से लिखकर हैश दबा सकते हैं।",
        "mr": "'हो' साठी 1 आणि 'नाही' साठी 2 दाबू शकता. नंबर बटणांनी लिहून हॅश दाबू शकता.",
        "en": "You can press 1 for yes and 2 for no. You can type a number on the keypad and press hash.",
    },
    # Said once, at the start, when the caller may speak over our words.
    "phone_talk_over": {
        "gu": "મારી વાત પૂરી થાય તે પહેલાં પણ તમે જવાબ આપી શકો.",
        "hi": "मेरी बात पूरी होने से पहले भी आप जवाब दे सकते हैं।",
        "mr": "माझे बोलणे पूर्ण होण्याआधीही तुम्ही उत्तर देऊ शकता.",
        "en": "You can answer before I finish speaking.",
    },
    "phone_holding": {
        "gu": "ભલે, હું રાહ જોઉં છું. તૈયાર થાઓ ત્યારે બોલો.",
        "hi": "ठीक है, मैं रुकी हूँ। तैयार हों तब बोलिए।",
        "mr": "ठीक आहे, मी थांबते. तयार झालात की बोला.",
        "en": "All right, I will wait. Speak when you are ready.",
    },
    # Said in the Gujarati greeting only. "Hindi" and "English" are the same words in every
    # language here, so a caller who follows no Gujarati still hears the one word that matters.
    "phone_other_language": {
        "gu": "હિન્દી માટે 'હિન્દી' બોલો, અંગ્રેજી માટે 'ઇંગ્લિશ'.",
        "hi": "गुजराती के लिए 'गुजराती' बोलिए, अंग्रेज़ी के लिए 'इंग्लिश'।",
        "mr": "हिंदीसाठी 'हिंदी' म्हणा, इंग्रजीसाठी 'इंग्लिश'.",
        "en": "For Hindi, say 'Hindi'. For Gujarati, say 'Gujarati'.",
    },
    "phone_own_number": {
        "gu": "જે નંબર પરથી તમે કોલ કર્યો છે, છેલ્લા આંકડા {digits}, તે જ મોબાઇલ નંબર ફોર્મમાં લખું?",
        "hi": "जिस नंबर से आपने कॉल किया है, आख़िरी अंक {digits}, वही मोबाइल नंबर फ़ॉर्म में लिखूँ?",
        "mr": "ज्या नंबरवरून तुम्ही कॉल केला आहे, शेवटचे अंक {digits}, तोच मोबाइल नंबर फॉर्ममध्ये लिहू का?",
        "en": "The number you are calling from, ending {digits}: shall I write that as the mobile number?",
    },
    "phone_left_3": {
        "gu": "હવે ફક્ત ત્રણ સવાલ બાકી છે.",
        "hi": "अब सिर्फ़ तीन सवाल बाक़ी हैं।",
        "mr": "आता फक्त तीन प्रश्न बाकी आहेत.",
        "en": "Only three questions left.",
    },
    "phone_left_2": {
        "gu": "હવે ફક્ત બે સવાલ બાકી છે.",
        "hi": "अब सिर्फ़ दो सवाल बाक़ी हैं।",
        "mr": "आता फक्त दोन प्रश्न बाकी आहेत.",
        "en": "Only two questions left.",
    },
    # A word the engine reads as "change this box" (app.agent.intents._CHANGE), after the box's name.
    "phone_change_word": {"gu": "બદલો", "hi": "बदलो", "mr": "बदला", "en": "change"},
    # An email address on a call, asked for in two halves after it was not understood whole.
    "phone_email_name": {
        "gu": "ઈમેલ બે ભાગમાં લઈએ. પહેલાં, એટ ધ રેટ પહેલાંનો ભાગ કહો. જેમ કે: રમેશ એક બે ત્રણ.",
        "hi": "ईमेल दो हिस्सों में लेते हैं। पहले, एट द रेट से पहले का हिस्सा बोलिए। जैसे: रमेश एक दो तीन।",
        "mr": "ईमेल दोन भागांत घेऊ. आधी, ॲट द रेटच्या आधीचा भाग सांगा. जसे: रमेश एक दोन तीन.",
        "en": "Let us take the email in two parts. First, say the part before the at sign. For example: ramesh one two three.",
    },
    "phone_email_host": {
        "gu": "હવે પછીનો ભાગ. જીમેલ છે? 'હા' કહો, નહીં તો નામ કહો, જેમ કે યાહૂ.",
        "hi": "अब बाद का हिस्सा। जीमेल है? 'हाँ' कहिए, नहीं तो नाम बोलिए, जैसे याहू।",
        "mr": "आता नंतरचा भाग. जीमेल आहे का? 'हो' म्हणा, नाहीतर नाव सांगा, जसे याहू.",
        "en": "Now the part after it. Is it Gmail? Say yes, or say the name, like Yahoo.",
    },
    "phone_email_again": {
        "gu": "એ સમજાયું નહીં.",
        "hi": "वह समझ नहीं आया।",
        "mr": "ते समजले नाही.",
        "en": "I did not get that.",
    },
    "phone_back_hint": {
        "gu": "પાછલા સવાલ પર જવા 'પાછા' બોલો.",
        "hi": "पिछले सवाल पर जाने के लिए 'पीछे' बोलिए।",
        "mr": "मागच्या प्रश्नावर जायला 'मागे' म्हणा.",
        "en": "To go to the question before, say 'go back'.",
    },
    "phone_no_send_now": {
        "gu": "ધ્યાન આપો: અત્યારે આ ફોન પરથી ભરેલું ફોર્મ તમને મોકલી શકાતું નથી. ફોર્મ હાથમાં જોઈતું હોય તો બોલો સેવાની વેબસાઇટ કે હેલ્પ ડેસ્ક પર ભરો.",
        "hi": "ध्यान दीजिए: अभी इस फ़ोन से भरा हुआ फ़ॉर्म आपको भेजा नहीं जा सकता। फ़ॉर्म हाथ में चाहिए तो बोलो सेवा की वेबसाइट या हेल्प डेस्क पर भरिए।",
        "mr": "लक्ष द्या: आत्ता या फोनवरून भरलेला फॉर्म तुम्हाला पाठवता येत नाही. फॉर्म हातात हवा असेल तर बोलो सेवाच्या वेबसाइटवर किंवा हेल्प डेस्कवर भरा.",
        "en": "Please note: right now the filled form cannot be sent to you from this call. To get the form in your hands, fill it on the Bolo Seva website or at a help desk.",
    },
    "phone_resume_ask": {
        "gu": "નમસ્તે, હું બોલો સેવા. તમે એક ફોર્મ ભરી રહ્યા હતા. આ કોલ રેકોર્ડ થતો નથી. આગળ ભરવા 1 દબાવો કે 'હા' કહો. નવેસરથી શરૂ કરવા 2 દબાવો કે 'ના' કહો.",
        "hi": "नमस्ते, मैं बोलो सेवा हूँ। आप एक फ़ॉर्म भर रहे थे। यह कॉल रिकॉर्ड नहीं होती। आगे भरने के लिए 1 दबाइए या 'हाँ' कहिए। नए सिरे से शुरू करने के लिए 2 दबाइए या 'नहीं' कहिए।",
        "mr": "नमस्कार, मी बोलो सेवा. तुम्ही एक फॉर्म भरत होता. हा कॉल रेकॉर्ड होत नाही. पुढे भरायला 1 दाबा किंवा 'हो' म्हणा. नव्याने सुरू करायला 2 दाबा किंवा 'नाही' म्हणा.",
        "en": "Hello, I am Bolo Seva. You were filling a form. This call is not recorded. To continue, press 1 or say 'yes'. To start again, press 2 or say 'no'.",
    },
    "phone_resume_go": {
        "gu": "ભલે, જ્યાં અટક્યા હતા ત્યાંથી આગળ વધીએ.",
        "hi": "ठीक है, जहाँ रुके थे वहीं से आगे बढ़ते हैं।",
        "mr": "ठीक आहे, जिथे थांबलो होतो तिथून पुढे जाऊया.",
        "en": "All right, we go on from where we stopped.",
    },
    "phone_type_digits": {
        "gu": "ફોનના બટનથી લખી હેશ દબાવી શકો.",
        "hi": "फ़ोन के बटन से लिखकर हैश दबा सकते हैं।",
        "mr": "फोनच्या बटणांनी लिहून हॅश दाबू शकता.",
        "en": "You can type it on the keypad and press hash.",
    },
    "phone_type_date": {
        "gu": "બટનથી લખવું હોય તો દિવસ, મહિનો, વર્ષ આઠ આંકડામાં લખી હેશ દબાવો.",
        "hi": "बटन से लिखना हो तो दिन, महीना, साल आठ अंकों में लिखकर हैश दबाइए।",
        "mr": "बटणांनी लिहायचे असेल तर दिवस, महिना, वर्ष आठ अंकांत लिहून हॅश दाबा.",
        "en": "To type it: day, month, year as eight digits, then hash.",
    },
    "phone_menu": {
        "gu": "બટન દબાવીને પસંદ કરો.",
        "hi": "बटन दबाकर चुनिए।",
        "mr": "बटण दाबून निवडा.",
        "en": "Choose with a key.",
    },
    "phone_menu_option": {
        "gu": "{name} માટે {n} દબાવો.",
        "hi": "{name} के लिए {n} दबाइए।",
        "mr": "{name} साठी {n} दाबा.",
        "en": "For {name}, press {n}.",
    },
    "phone_not_heard": {
        "gu": "માફ કરજો, મને સંભળાયું નહીં.",
        "hi": "माफ़ कीजिए, मुझे सुनाई नहीं दिया।",
        "mr": "माफ करा, मला ऐकू आले नाही.",
        "en": "Sorry, I could not hear that.",
    },
    "phone_still_there": {
        "gu": "તમે લાઇન પર છો?",
        "hi": "क्या आप लाइन पर हैं?",
        "mr": "तुम्ही लाइनवर आहात का?",
        "en": "Are you on the line?",
    },
    "phone_bye_silent": {
        "gu": "મને કંઈ સંભળાતું નથી, એટલે કોલ પૂરો કરું છું.",
        "hi": "मुझे कुछ सुनाई नहीं दे रहा, इसलिए कॉल पूरी कर रही हूँ।",
        "mr": "मला काही ऐकू येत नाही, म्हणून कॉल बंद करत आहे.",
        "en": "I cannot hear anything, so I am ending the call.",
    },
    "phone_call_again": {
        "gu": "બાર કલાકની અંદર આ જ નંબર પરથી ફરી કોલ કરશો તો જ્યાં અટક્યા ત્યાંથી આગળ વધીશું.",
        "hi": "बारह घंटे के अंदर इसी नंबर से फिर कॉल करेंगे तो जहाँ रुके वहीं से आगे बढ़ेंगे।",
        "mr": "बारा तासांच्या आत याच नंबरवरून पुन्हा कॉल केलात तर जिथे थांबलो तिथून पुढे जाऊ.",
        "en": "Call again from this same number within twelve hours and we go on from where we stopped.",
    },
    "phone_time_warning": {
        "gu": "આ કોલ બે મિનિટમાં પૂરો થશે.",
        "hi": "यह कॉल दो मिनट में पूरी हो जाएगी।",
        "mr": "हा कॉल दोन मिनिटांत संपेल.",
        "en": "This call ends in two minutes.",
    },
    "phone_time_up": {
        "gu": "આ કોલનો સમય પૂરો થયો.",
        "hi": "इस कॉल का समय पूरा हो गया।",
        "mr": "या कॉलची वेळ संपली.",
        "en": "The time for this call is over.",
    },
    "phone_offer_caller": {
        "gu": "ફોર્મ WhatsApp પર મોકલું? જે નંબર પરથી તમે કોલ કર્યો છે, છેલ્લા આંકડા {digits}. હા માટે 1 દબાવો. બીજા નંબર માટે 2 દબાવો.",
        "hi": "फ़ॉर्म WhatsApp पर भेजूँ? जिस नंबर से आपने कॉल किया है, आख़िरी अंक {digits}। हाँ के लिए 1 दबाइए। दूसरे नंबर के लिए 2 दबाइए।",
        "mr": "फॉर्म WhatsApp वर पाठवू का? ज्या नंबरवरून तुम्ही कॉल केला आहे, शेवटचे अंक {digits}. 'हो' साठी 1 दाबा. दुसऱ्या नंबरसाठी 2 दाबा.",
        "en": "Shall I send the form by WhatsApp to the number you are calling from, ending {digits}? Press 1 for yes. Press 2 for another number.",
    },
    "phone_ask_mobile": {
        "gu": "જે મોબાઇલ નંબર પર WhatsApp છે તેના દસ આંકડા બટનથી લખો અને હેશ દબાવો.",
        "hi": "जिस मोबाइल नंबर पर WhatsApp है उसके दस अंक बटन से लिखिए और हैश दबाइए।",
        "mr": "ज्या मोबाईल नंबरवर WhatsApp आहे त्याचे दहा अंक बटणांनी लिहा आणि हॅश दाबा.",
        "en": "Type the ten digits of the mobile number that has WhatsApp, then press hash.",
    },
    "phone_confirm_mobile": {
        "gu": "નંબર છે: {digits}. સાચો હોય તો 1 દબાવો. ફરી લખવા 2 દબાવો.",
        "hi": "नंबर है: {digits}। सही हो तो 1 दबाइए। फिर लिखने के लिए 2 दबाइए।",
        "mr": "नंबर आहे: {digits}. बरोबर असेल तर 1 दाबा. पुन्हा लिहायला 2 दाबा.",
        "en": "The number is: {digits}. Press 1 if it is right. Press 2 to type it again.",
    },
    "phone_bad_mobile": {
        "gu": "આ દસ આંકડાનો મોબાઇલ નંબર નથી.",
        "hi": "यह दस अंकों का मोबाइल नंबर नहीं है।",
        "mr": "हा दहा अंकांचा मोबाईल नंबर नाही.",
        "en": "That is not a ten-digit mobile number.",
    },
    "phone_sent": {
        "gu": "ફોર્મ WhatsApp પર મોકલ્યું છે, છેલ્લા આંકડા {digits} વાળા નંબર પર.",
        "hi": "फ़ॉर्म WhatsApp पर भेज दिया है, आख़िरी अंक {digits} वाले नंबर पर।",
        "mr": "फॉर्म WhatsApp वर पाठवला आहे, शेवटचे अंक {digits} असलेल्या नंबरवर.",
        "en": "The form is sent by WhatsApp to the number ending {digits}.",
    },
    "phone_not_on_whatsapp": {
        "gu": "આ નંબર WhatsApp પર નથી.",
        "hi": "यह नंबर WhatsApp पर नहीं है।",
        "mr": "हा नंबर WhatsApp वर नाही.",
        "en": "That number is not on WhatsApp.",
    },
    "phone_send_failed": {
        "gu": "ફોર્મ મોકલી શકાયું નહીં.",
        "hi": "फ़ॉर्म भेजा नहीं जा सका।",
        "mr": "फॉर्म पाठवता आला नाही.",
        "en": "The form could not be sent.",
    },
    "phone_cannot_send": {
        "gu": "ફોન કોલ પરથી ફોર્મ મોકલી શકાતું નથી. SMS નહીં આવે અને અમારો કોલ પણ નહીં આવે. ફોર્મ મેળવવા બોલો સેવાની વેબસાઇટ કે હેલ્પ ડેસ્ક પર ફોર્મ ભરો; ત્યાંથી તે ડાઉનલોડ અને પ્રિન્ટ થાય છે.",
        "hi": "फ़ोन कॉल से फ़ॉर्म भेजा नहीं जा सकता। SMS नहीं आएगा और हमारी कॉल भी नहीं आएगी। फ़ॉर्म पाने के लिए बोलो सेवा की वेबसाइट या हेल्प डेस्क पर फ़ॉर्म भरिए; वहाँ से वह डाउनलोड और प्रिंट होता है।",
        "mr": "फोन कॉलवरून फॉर्म पाठवता येत नाही. SMS येणार नाही आणि आमचा कॉलही येणार नाही. फॉर्म मिळवायला बोलो सेवाच्या वेबसाइटवर किंवा हेल्प डेस्कवर फॉर्म भरा; तिथून तो डाउनलोड आणि प्रिंट करता येतो.",
        "en": "The form cannot be sent from a phone call. No SMS will come and we will not call you. To get the form, fill it on the Bolo Seva website or at a help desk; there it can be downloaded and printed.",
    },
    "phone_bye": {"gu": "આભાર. આવજો.", "hi": "धन्यवाद। नमस्ते।", "mr": "धन्यवाद. नमस्कार.", "en": "Thank you. Goodbye."},
    "yes": {"gu": "હા", "hi": "हाँ", "mr": "हो", "en": "yes"},
    "no": {"gu": "ના", "hi": "नहीं", "mr": "नाही", "en": "no"},
}


def lang_key(lang: Language | str) -> str:
    return str(lang)[:2]


def t(key: str, lang: Language | str, **kwargs: object) -> str:
    """The text of ``key`` in ``lang``. Integer arguments use the language's digits."""
    entry = S[key]
    template = entry.get(lang_key(lang)) or entry["en"]
    args = {k: localize_digits(str(v), str(lang)) if isinstance(v, int) else v for k, v in kwargs.items()}
    if "the {label}" in template and isinstance(args.get("label"), str):
        # "Please tell me the Their bank" is not English: a box named "Their bank",
        # "Your PAN" or "Who you are paying" goes in without "the", in small letters.
        label = args["label"]
        if label.split(" ", 1)[0] in _OWN_ARTICLE:
            template = template.replace("the {label}", "{label_bare}")
            args["label_bare"] = label[:1].lower() + label[1:]
    return template.format(**args)


# English box names that bring their own article: "the" must not go before them.
_OWN_ARTICLE = frozenset({"Your", "Their", "My", "Who", "Where", "Which", "How", "What", "When"})


def ask_question(label: str, lang: Language | str, options: str | None = None) -> str:
    """The question for a box. A box whose name is already a question ("Are you married?")
    is asked as it is, with its choices after it; any other name gets "say …" around it."""
    if label.rstrip().endswith("?"):
        if not options:
            return label.rstrip()
        return f"{label.rstrip()} {options}{'।' if lang_key(lang) == 'hi' else '.'}"
    return t("ask_choice", lang, label=label, options=options) if options else t("ask_field", lang, label=label)


def loc(text: LocalizedText | None, lang: Language | str) -> str:
    """A ``LocalizedText`` in ``lang``, with English as the fallback."""
    if text is None:
        return ""
    return getattr(text, lang_key(lang), None) or text.en


def has(key: str) -> bool:
    return key in S
