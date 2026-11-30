"""Match a spoken answer to an enum option code (task B1.6).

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

import difflib
from collections.abc import Mapping, Sequence

from app.forms.models import LocalizedText
from app.language.normalize import phrase_in, tokens

FUZZY_RATIO = 0.85

# Synonyms for common option codes. They apply only when the field has that code.
# Single-letter codes (M/F/T) are field-specific, so they live in FIELD_SYNONYMS.
COMMON_SYNONYMS: dict[str, list[str]] = {
    "farmer": ["ખેડૂત", "ખેતી", "કિસાન", "किसान", "खेती", "kisan", "kheti", "farmer", "agriculture"],
    "salaried": ["નોકરી", "પગારદાર", "नौकरी", "वेतनभोगी", "salaried", "service", "job"],
    "self_employed": ["ધંધો", "વેપાર", "પોતાનો ધંધો", "व्यापार", "धंधा", "business", "self employed"],
    "housewife": ["ગૃહિણી", "ઘરકામ", "गृहिणी", "housewife", "homemaker"],
    "student": ["વિદ્યાર્થી", "विद्यार्थी", "छात्र", "student"],
    "retired": ["નિવૃત્ત", "પેન્શનર", "सेवानिवृत्त", "रिटायर", "retired", "pensioner"],
    "labourer": ["મજૂર", "મજૂરી", "मजदूर", "मजदूरी", "labourer", "daily wage"],
}

FIELD_SYNONYMS: dict[str, dict[str, list[str]]] = {
    "title": {
        "mr": ["શ્રી", "મિસ્ટર", "mr", "mister", "श्री"],
        "mrs": ["શ્રીમતી", "મિસિસ", "mrs", "श्रीमती"],
        "ms": ["કુમારી", "મિસ", "ms", "miss", "कुमारी", "सुश्री"],
    },
    "residential_status": {
        "resident": ["ભારતમાં", "ભારતમાં રહું છું", "resident", "resident indian", "india", "भारत में"],
        "nri": ["એનઆરઆઈ", "nri", "non resident", "વિદેશમાં", "विदेश में"],
        "pio_oci": ["pio", "oci"],
    },
    "qualification": {
        "under_graduate": ["૧૦ પાસ", "૧૨ પાસ", "ધોરણ", "એસએસસી", "એચએસસી", "ssc", "hsc", "10th", "12th", "under graduate", "matric", "दसवीं", "बारहवीं"],
        "graduate": ["ગ્રેજ્યુએટ", "સ્નાતક", "graduate", "bachelor", "ba", "bcom", "bsc", "स्नातक"],
        "post_graduate": ["અનુસ્નાતક", "પોસ્ટ ગ્રેજ્યુએટ", "માસ્ટર", "post graduate", "master", "ma", "mcom", "msc", "mba", "स्नातकोत्तर"],
        "others": ["ભણ્યા નથી", "અભણ", "અન્ય", "other", "others", "none", "अन्य"],
    },
    "internet_banking": {"yes": ["હા", "હાં", "જોઈએ", "yes", "हाँ", "हां", "चाहिए"], "no": ["ના", "નથી જોઈતું", "no", "नहीं", "ना"]},
    "sms_alert": {"yes": ["હા", "હાં", "જોઈએ", "yes", "हाँ", "हां", "चाहिए"], "no": ["ના", "નથી જોઈતું", "no", "नहीं", "ना"]},
    "marital_status": {
        "married": ["પરિણીત", "લગ્ન થયા છે", "લગ્ન થયેલ", "શાદીશુદા", "विवाहित", "शादीशुदा", "married"],
        "single": ["અપરિણીત", "કુંવારો", "કુંવારી", "લગ્ન નથી થયા", "अविवाहित", "कुंवारा", "कुंवारी", "single", "unmarried", "not married"],
        "unmarried": ["અપરિણીત", "કુંવારો", "કુંવારી", "લગ્ન નથી થયા", "अविवाहित", "कुंवारा", "कुंवारी", "single", "unmarried", "not married"],
        "others": ["વિધવા", "વિધુર", "છૂટાછેડા", "विधवा", "विधुर", "तलाकशुदा", "widow", "widowed", "widower", "divorced", "separated"],
    },
    # The Bank of Baroda account form ticks one of six columns. It has no "farmer"
    # column: a farmer works for themself, so farming ticks Self Employed.
    "occupation": {
        "self_employed": COMMON_SYNONYMS["farmer"] + COMMON_SYNONYMS["self_employed"] + ["દુકાન", "दुकान", "shop"],
        "salaried": COMMON_SYNONYMS["salaried"],
        "professional": ["ડૉક્ટર", "ડોક્ટર", "વકીલ", "એન્જિનિયર", "डॉक्टर", "वकील", "इंजीनियर", "doctor", "lawyer", "engineer", "chartered accountant", "professional"],
        "housewife": COMMON_SYNONYMS["housewife"],
        "student": COMMON_SYNONYMS["student"],
        "others": COMMON_SYNONYMS["retired"] + COMMON_SYNONYMS["labourer"] + ["બેરોજગાર", "बेरोजगार", "unemployed"],
    },
    "gender": {
        "M": ["પુરુષ", "ભાઈ", "પુરૂષ", "पुरुष", "आदमी", "male", "man", "purush"],
        "F": ["સ્ત્રી", "મહિલા", "બહેન", "स्त्री", "महिला", "औरत", "female", "woman", "mahila"],
        "T": ["તૃતીય લિંગ", "ટ્રાન્સજેન્ડર", "तृतीय लिंग", "ट्रांसजेंडर", "transgender", "third gender"],
    },
}


def synonyms_for(field_id: str, codes: Sequence[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for code in codes:
        names = list(FIELD_SYNONYMS.get(field_id, {}).get(code, []))
        if len(code) > 1:
            names += COMMON_SYNONYMS.get(code, [])
        if names:
            out[code] = names
    return out


def _names(code: str, label: LocalizedText | None, extra: Sequence[str]) -> list[list[str]]:
    raw = [code.replace("_", " ")]
    if label is not None:
        raw += [x for x in (label.en, label.gu, label.hi) if x]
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
