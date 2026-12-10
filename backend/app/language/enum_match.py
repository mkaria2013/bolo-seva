"""Match a spoken answer to an enum option code.

    match_enum("ખેડૂત", {"farmer": ..., "salaried": ...})  -> "farmer"
    match_enum("महिला", gender_options)                    -> "F"

Order of the checks, and the first one with exactly one match wins:

1. the whole answer equals an option's code, label or synonym
2. a label or synonym occurs as whole words in the answer ("હું ખેડૂત છું")
3. a close spelling (difflib ratio >= 0.85)

If no option matches, or two options match, the result is None and the agent
asks again. The matcher never guesses between two options.
"""

from __future__ import annotations

import re

import difflib
from collections.abc import Mapping, Sequence

from app.forms.models import LocalizedText
from app.language.normalize import phrase_in, tokens

FUZZY_RATIO = 0.85

# Synonyms for common option codes. They apply only when the field has that code.
# Single-letter codes (M/F/T) are field-specific, so they live in FIELD_SYNONYMS.
COMMON_SYNONYMS: dict[str, list[str]] = {
    "farmer": ["ખેડૂત", "ખેતી", "કિસાન", "किसान", "खेती", "kisan", "kheti", "farmer", "agriculture", "शेतकरी", "शेती"],
    "salaried": ["નોકરી", "પગારદાર", "नौकरी", "वेतनभोगी", "salaried", "service", "job", "नोकरी", "नोकरदार", "पगारदार"],
    "self_employed": [
        "ધંધો", "વેપાર", "પોતાનો ધંધો", "व्यापार", "धंधा", "business", "self employed",
        "धंदा", "स्वतःचा धंदा", "स्वतःचा व्यवसाय", "व्यापारी",
    ],
    "housewife": ["ગૃહિણી", "ઘરકામ", "गृहिणी", "housewife", "homemaker", "घरकाम"],
    "student": ["વિદ્યાર્થી", "विद्यार्थी", "छात्र", "student", "विद्यार्थिनी"],
    "retired": ["નિવૃત્ત", "પેન્શનર", "सेवानिवृत्त", "रिटायर", "retired", "pensioner", "निवृत्त", "पेन्शनर"],
    "labourer": ["મજૂર", "મજૂરી", "मजदूर", "मजदूरी", "labourer", "daily wage", "मजूर", "मजुरी", "रोजंदारी"],
}

# Marathi yes and no for a choice box ("इंटरनेट बँकिंग हवे का?").
_MR_YES = ["हो", "होय", "हवे", "हवं", "हवी", "पाहिजे"]
_MR_NO = ["नाही", "नको"]

FIELD_SYNONYMS: dict[str, dict[str, list[str]]] = {
    "title": {
        "mr": ["શ્રી", "મિસ્ટર", "mr", "mister", "श्री"],
        "mrs": ["શ્રીમતી", "મિસિસ", "mrs", "श्रीमती", "सौभाग्यवती"],
        "ms": ["કુમારી", "મિસ", "ms", "miss", "कुमारी", "सुश्री"],
    },
    "residential_status": {
        "resident": ["ભારતમાં", "ભારતમાં રહું છું", "resident", "resident indian", "india", "भारत में", "भारतात", "भारतात राहतो", "भारतात राहते"],
        "nri": ["એનઆરઆઈ", "nri", "non resident", "વિદેશમાં", "विदेश में", "परदेशात", "एनआरआय"],
        "pio_oci": ["pio", "oci"],
    },
    "qualification": {
        "under_graduate": [
            "૧૦ પાસ", "૧૨ પાસ", "ધોરણ", "એસએસસી", "એચએસસી", "ssc", "hsc", "10th", "12th", "under graduate", "matric", "दसवीं", "बारहवीं",
            "दहावी", "बारावी", "दहावी पास", "बारावी पास",
        ],
        "graduate": ["ગ્રેજ્યુએટ", "સ્નાતક", "graduate", "bachelor", "ba", "bcom", "bsc", "स्नातक", "पदवीधर", "पदवी"],
        "post_graduate": [
            "અનુસ્નાતક", "પોસ્ટ ગ્રેજ્યુએટ", "માસ્ટર", "post graduate", "master", "ma", "mcom", "msc", "mba", "स्नातकोत्तर",
            "पदव्युत्तर",
        ],
        "others": ["ભણ્યા નથી", "અભણ", "અન્ય", "other", "others", "none", "अन्य", "इतर", "शिकलेले नाही", "अशिक्षित"],
    },
    "internet_banking": {
        "yes": ["હા", "હાં", "જોઈએ", "yes", "हाँ", "हां", "चाहिए", *_MR_YES],
        "no": ["ના", "નથી જોઈતું", "no", "नहीं", "ना", *_MR_NO],
    },
    "sms_alert": {
        "yes": ["હા", "હાં", "જોઈએ", "yes", "हाँ", "हां", "चाहिए", *_MR_YES],
        "no": ["ના", "નથી જોઈતું", "no", "नहीं", "ना", *_MR_NO],
    },
    "marital_status": {
        "married": ["પરિણીત", "લગ્ન થયા છે", "લગ્ન થયેલ", "શાદીશુદા", "विवाहित", "शादीशुदा", "married", "लग्न झाले आहे", "लग्न झालेले आहे", "लग्न झालंय"],
        "single": [
            "અપરિણીત", "કુંવારો", "કુંવારી", "લગ્ન નથી થયા", "अविवाहित", "कुंवारा", "कुंवारी", "single", "unmarried", "not married",
            "लग्न झालेले नाही", "लग्न नाही झाले", "लग्न झाले नाही",
        ],
        "unmarried": [
            "અપરિણીત", "કુંવારો", "કુંવારી", "લગ્ન નથી થયા", "अविवाहित", "कुंवारा", "कुंवारी", "single", "unmarried", "not married",
            "लग्न झालेले नाही", "लग्न नाही झाले", "लग्न झाले नाही",
        ],
        "others": [
            "વિધવા", "વિધુર", "છૂટાછેડા", "विधवा", "विधुर", "तलाकशुदा", "widow", "widowed", "widower", "divorced", "separated",
            "घटस्फोटित", "घटस्फोट",
        ],
    },
    # The Bank of Baroda account form ticks one of six columns. It has no "farmer"
    # column: a farmer works for themself, so farming ticks Self Employed.
    "occupation": {
        "self_employed": COMMON_SYNONYMS["farmer"] + COMMON_SYNONYMS["self_employed"] + ["દુકાન", "दुकान", "shop", "दुकानदार"],
        "salaried": COMMON_SYNONYMS["salaried"],
        "professional": [
            "ડૉક્ટર", "ડોક્ટર", "વકીલ", "એન્જિનિયર", "डॉक्टर", "वकील", "इंजीनियर", "doctor", "lawyer", "engineer", "chartered accountant", "professional",
            "इंजिनिअर", "इंजिनियर", "अभियंता",
        ],
        "housewife": COMMON_SYNONYMS["housewife"],
        "student": COMMON_SYNONYMS["student"],
        "others": COMMON_SYNONYMS["retired"] + COMMON_SYNONYMS["labourer"] + ["બેરોજગાર", "बेरोजगार", "unemployed", "बेकार"],
    },
    "gender": {
        # The English words as people say and write them in Gujarati and Hindi
        # ("મેલ", "ફીમેલ", "લેડીઝ") are as common as the Gujarati ones.
        "M": [
            "પુરુષ", "ભાઈ", "ભાઇ", "પુરૂષ", "મેલ", "મેઈલ", "મેઇલ", "જેન્ટ્સ", "છોકરો",
            "पुरुष", "आदमी", "मर्द", "मेल", "लड़का", "male", "man", "gents", "purush", "aadmi", "admi", "boy",
            "पुरूष", "मुलगा",  # Marathi
        ],
        "F": [
            "સ્ત્રી", "મહિલા", "બહેન", "બેન", "ફીમેલ", "ફિમેલ", "ફીમેઈલ", "ફિમેઇલ", "ફીમેઇલ", "લેડીઝ", "લેડિઝ",
            "લેડી", "છોકરી", "स्त्री", "महिला", "औरत", "फीमेल", "फिमेल", "लेडीज", "लेडी", "लड़की",
            "female", "woman", "ladies", "lady", "mahila", "aurat", "stri", "girl",
            "बाई", "मुलगी",  # Marathi
        ],
        "T": [
            "તૃતીય લિંગ", "ટ્રાન્સજેન્ડર", "થર્ડ જેન્ડર", "થર્ડ જેંડર", "ત્રીજું લિંગ", "કિન્નર",
            "तृतीय लिंग", "ट्रांसजेंडर", "थर्ड जेंडर", "किन्नर", "transgender", "third gender", "trans",
            "तृतीयपंथी", "तृतीय पंथी", "ट्रान्सजेंडर",  # Marathi
        ],
    },
}


def _field_table(field_id: str) -> dict[str, list[str]]:
    """The synonym table of a field. "nominee_gender" and "gender_of_applicant"
    are gender boxes too: any form, not only the bundled packs, gets the words."""
    if field_id in FIELD_SYNONYMS:
        return FIELD_SYNONYMS[field_id]
    parts = field_id.split("_")
    for key in sorted(FIELD_SYNONYMS, key=len, reverse=True):
        want = key.split("_")
        if any(parts[i : i + len(want)] == want for i in range(len(parts) - len(want) + 1)):
            return FIELD_SYNONYMS[key]
    return {}


def synonyms_for(field_id: str, codes: Sequence[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    table = _field_table(field_id)
    for code in codes:
        names = list(table.get(code, []))
        if len(code) > 1:
            names += COMMON_SYNONYMS.get(code, [])
        if names:
            out[code] = names
    return out


def _names(code: str, label: LocalizedText | None, extra: Sequence[str]) -> list[list[str]]:
    raw = [code.replace("_", " ")]
    if label is not None:
        raw += [x for x in (label.en, label.gu, label.hi, label.mr) if x]
    raw += list(extra)
    seen: list[list[str]] = []
    for name in raw:
        toks = tokens(name)
        if toks and toks not in seen:
            seen.append(toks)
    return seen


def match_enum(
    text: str,
    options: Mapping[str, LocalizedText | None],
    synonyms: Mapping[str, Sequence[str]] | None = None,
) -> str | None:
    synonyms = synonyms or {}
    # The "not" of a word split off by speech-to-text: "અપરિણીત" (unmarried) was heard as
    # "અં પરિણીત" and matched "પરિણીત" (married), the opposite (website voice test, 10 December 2026).
    text = re.sub(r"(?<!\S)અં?\s+(?=\S)", "અ", text)
    text = re.sub(r"(?<!\S)अं?\s+(?=\S)", "अ", text)
    answer = tokens(text)
    if not answer:
        return None
    names = {code: _names(code, label, synonyms.get(code, [])) for code, label in options.items()}

    def unique(hits: set[str]) -> str | None:
        return next(iter(hits)) if len(hits) == 1 else None

    exact = {c for c, ns in names.items() if answer in ns}
    if exact:
        return unique(exact)

    contained = {
        c
        for c, ns in names.items()
        for n in ns
        if (len(n) > 1 or len(n[0]) > 1) and phrase_in(n, answer)
    }
    if contained:
        return unique(contained)

    joined = " ".join(answer)
    fuzzy: set[str] = set()
    for c, ns in names.items():
        for n in ns:
            name = " ".join(n)
            if len(name) < 3:
                continue
            candidates = [joined] + (answer if len(n) == 1 else [])
            if any(difflib.SequenceMatcher(None, name, a).ratio() >= FUZZY_RATIO for a in candidates):
                fuzzy.add(c)
    return unique(fuzzy)
