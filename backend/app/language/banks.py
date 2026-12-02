"""A bank named aloud -> the bank's official English name.

    match_bank("સ્ટેટ બેંક ઓફ ઇન્ડિયા")  -> "STATE BANK OF INDIA"
    match_bank("એસબીઆઈ")              -> "STATE BANK OF INDIA"
    match_bank("बैंक ऑफ़ बड़ौदा")        -> "BANK OF BARODA"
    match_bank("HDFC")                -> "HDFC BANK"
    match_bank("South Indian Bank")   -> None  (not in the list: the caller keeps its own reading)

A bank name is English words said in Gujarati or Hindi. Written letter by
letter it prints as "STET BENK OF INDIYA", and the IFSC cross-check then warns
about a code that is right. Only the banks below are known; any other name
gives None and is handled as before.

Matching is by whole words, never by a close spelling. The words before the
name must be filler ("મારી બેંક ..."), so "South Indian Bank" is not "Indian
Bank"; and "State Bank of <another place>" is not matched by "State Bank".
"""

from __future__ import annotations

import re

from app.language.normalize import phrase_in, tokens
from app.language.spelling import LETTERS
from app.language.translit import to_latin_caps

# Official name -> the ways people say it (Gujarati, Hindi, English, short forms).
_BANKS: dict[str, list[str]] = {
    "STATE BANK OF INDIA": [
        "state bank of india", "state bank", "sbi", "સ્ટેટ બેંક ઓફ ઇન્ડિયા", "સ્ટેટ બેંક", "એસબીઆઈ", "એસબીઆઇ",
        "ભારતીય સ્ટેટ બેંક", "स्टेट बैंक ऑफ इंडिया", "स्टेट बैंक", "एसबीआई", "भारतीय स्टेट बैंक",
    ],
    "BANK OF BARODA": [
        "bank of baroda", "baroda bank", "bob", "બેંક ઓફ બરોડા", "બરોડા બેંક", "બેંક ઓફ વડોદરા", "બીઓબી",
        "बैंक ऑफ बड़ौदा", "बैंक ऑफ बड़ोदा", "बैंक ऑफ बरोडा", "बैंक ऑफ बरोदा", "बीओबी",
    ],
    "PUNJAB NATIONAL BANK": [
        "punjab national bank", "punjab national", "pnb", "પંજાબ નેશનલ બેંક", "પંજાબ નેશનલ", "પીએનબી",
        "पंजाब नेशनल बैंक", "पंजाब नेशनल", "पीएनबी",
    ],
    "CANARA BANK": [
        "canara bank", "canara", "કેનેરા બેંક", "કેનરા બેંક", "કેનારા બેંક", "કેનેરા", "કેનરા",
        "केनरा बैंक", "कैनरा बैंक", "केनरा", "कैनरा",
    ],
    "UNION BANK OF INDIA": [
        "union bank of india", "union bank", "યુનિયન બેંક ઓફ ઇન્ડિયા", "યુનિયન બેંક",
        "यूनियन बैंक ऑफ इंडिया", "यूनियन बैंक",
    ],
    "BANK OF INDIA": ["bank of india", "boi", "બેંક ઓફ ઇન્ડિયા", "બીઓઆઈ", "बैंक ऑफ इंडिया", "बीओआई"],
    "INDIAN BANK": ["indian bank", "ઇન્ડિયન બેંક", "ઈન્ડિયન બેંક", "इंडियन बैंक"],
    "CENTRAL BANK OF INDIA": [
        "central bank of india", "central bank", "સેન્ટ્રલ બેંક ઓફ ઇન્ડિયા", "સેન્ટ્રલ બેંક",
        "सेंट्रल बैंक ऑफ इंडिया", "सेंट्रल बैंक",
    ],
    "INDIAN OVERSEAS BANK": [
        "indian overseas bank", "indian overseas", "iob", "ઇન્ડિયન ઓવરસીઝ બેંક", "ઈન્ડિયન ઓવરસીઝ બેંક",
        "આઈઓબી", "इंडियन ओवरसीज बैंक", "आईओबी",
    ],
    "UCO BANK": ["uco bank", "uco", "યુકો બેંક", "યુકો", "यूको बैंक", "यूको"],
    "BANK OF MAHARASHTRA": [
        "bank of maharashtra", "maharashtra bank", "બેંક ઓફ મહારાષ્ટ્ર", "મહારાષ્ટ્ર બેંક",
        "बैंक ऑफ महाराष्ट्र", "महाराष्ट्र बैंक",
    ],
    "PUNJAB AND SIND BANK": [
        "punjab and sind bank", "punjab sind bank", "punjab and sindh bank", "પંજાબ એન્ડ સિંધ બેંક",
        "પંજાબ અને સિંધ બેંક", "पंजाब एंड सिंध बैंक", "पंजाब और सिंध बैंक",
    ],
    "HDFC BANK": ["hdfc bank", "hdfc", "એચડીએફસી બેંક", "એચડીએફસી", "एचडीएफसी बैंक", "एचडीएफसी"],
    "ICICI BANK": [
        "icici bank", "icici", "આઈસીઆઈસીઆઈ બેંક", "આઈસીઆઈસીઆઈ", "આઇસીઆઇસીઆઇ બેંક", "આઇસીઆઇસીઆઇ",
        "आईसीआईसीआई बैंक", "आईसीआईसीआई",
    ],
    "AXIS BANK": ["axis bank", "axis", "એક્સિસ બેંક", "એક્સિસ", "एक्सिस बैंक", "एक्सिस"],
    "KOTAK MAHINDRA BANK": [
        "kotak mahindra bank", "kotak mahindra", "kotak bank", "kotak", "કોટક મહિન્દ્રા બેંક", "કોટક મહિન્દ્રા",
        "કોટક બેંક", "કોટક", "कोटक महिंद्रा बैंक", "कोटक महिंद्रा", "कोटक बैंक", "कोटक",
    ],
    # Never "yes" alone: that is the customer agreeing, not naming a bank.
    "YES BANK": ["yes bank", "યસ બેંક", "યેસ બેંક", "यस बैंक", "येस बैंक"],
    "INDUSIND BANK": [
        "indusind bank", "indusind", "indus ind bank", "ઇન્ડસઇન્ડ બેંક", "ઇન્ડસઇન્ડ", "ઈન્ડસઈન્ડ બેંક",
        "ઇન્ડસ ઇન્ડ બેંક", "इंडसइंड बैंक", "इंडसइंड", "इंडस इंड बैंक",
    ],
    "IDFC FIRST BANK": [
        "idfc first bank", "idfc first", "idfc bank", "idfc", "આઈડીએફસી ફર્સ્ટ બેંક", "આઈડીએફસી ફર્સ્ટ",
        "આઈડીએફસી બેંક", "આઈડીએફસી", "आईडीएफसी फर्स्ट बैंक", "आईडीएफसी फर्स्ट", "आईडीएफसी बैंक", "आईडीएफसी",
    ],
    "FEDERAL BANK": ["federal bank", "ફેડરલ બેંક", "फेडरल बैंक"],
}

# Words that may stand before the bank's name in an answer.
_LEAD_IN = [
    "the", "my", "bank", "name", "is", "in", "મારી", "મારું", "મારુ", "મારો", "બેંક", "નામ", "मेरा", "मेरी", "बैंक", "नाम",
    "माझी", "माझे", "माझा", "माझं", "बँक", "नाव",  # Marathi
]

# Marathi spells the same English words its own way ("बँक", "नॅशनल", "युनियन",
# "ओव्हरसीज", "एसबीआय"). Only the names whose words differ from the Hindi
# spelling are listed: "बँक" and "बैंक" already give the same key (BANK).
_MARATHI_ALIASES: dict[str, list[str]] = {
    "STATE BANK OF INDIA": ["एसबीआय", "भारतीय स्टेट बँक"],
    "BANK OF BARODA": ["बँक ऑफ बडोदा", "बडोदा बँक", "बँक ऑफ बरोडा"],
    "PUNJAB NATIONAL BANK": ["पंजाब नॅशनल बँक", "पंजाब नॅशनल"],
    "CANARA BANK": ["कॅनरा बँक", "कॅनरा", "कॅनेरा बँक"],
    "UNION BANK OF INDIA": ["युनियन बँक ऑफ इंडिया", "युनियन बँक"],
    "BANK OF INDIA": ["बीओआय"],
    "CENTRAL BANK OF INDIA": ["सेंट्रल बँक ऑफ इंडिया", "सेंट्रल बँक"],
    "INDIAN OVERSEAS BANK": ["इंडियन ओव्हरसीज बँक", "आयओबी"],
    "UCO BANK": ["युको बँक", "युको"],
    "BANK OF MAHARASHTRA": ["बँक ऑफ महाराष्ट्र", "महाराष्ट्र बँक", "महाबँक"],
    "PUNJAB AND SIND BANK": ["पंजाब अँड सिंध बँक", "पंजाब आणि सिंध बँक"],
    "ICICI BANK": ["आयसीआयसीआय बँक", "आयसीआयसीआय"],
    "AXIS BANK": ["ॲक्सिस बँक", "ॲक्सिस", "अॅक्सिस बँक", "अॅक्सिस"],
    "YES BANK": ["येस बँक", "यस बँक"],
    "IDFC FIRST BANK": ["आयडीएफसी फर्स्ट बँक", "आयडीएफसी फर्स्ट", "आयडीएफसी बँक", "आयडीएफसी"],
}
for _name, _aliases in _MARATHI_ALIASES.items():
    _BANKS[_name].extend(_aliases)
# "State Bank of ...", "Union Bank and ...": the name goes on, so a short form does not match.
_GOES_ON = {"OF", "AND"}


def _key(text: str) -> list[str]:
    """Words in Latin capitals, whatever the script; letters said one by one are joined.

    "એસ બી આઈ" and "S B I" both give ["SBI"]; "બેન્ક"/"बैंक" give "BANK".
    """
    out: list[str] = []
    spelling = False  # the last word in ``out`` was built from single letters
    for tok in tokens(text):
        letter = LETTERS.get(tok)
        if letter is not None:
            if spelling:
                out[-1] += letter
            else:
                out.append(letter)
            spelling = True
            continue
        spelling = False
        word = re.sub(r"[^A-Z0-9]", "", to_latin_caps(tok))
        if word:
            out.append(word)
    return out


_ALIASES: list[tuple[list[str], str]] = sorted(
    ((_key(alias), name) for name, aliases in _BANKS.items() for alias in aliases),
    key=lambda pair: -len(pair[0]),
)
_LEAD_IN_KEYS = {word for w in _LEAD_IN for word in _key(w)}


def match_bank(text: str) -> str | None:
    """The official name of the bank named in ``text``, or None if it is not a known one."""
    said = _key(text)
    if not said:
        return None
    best: tuple[int, str] | None = None
    for alias, name in _ALIASES:  # longest first: "STATE BANK OF INDIA" before "BANK OF INDIA"
        if best is not None and len(alias) < best[0]:
            break
        if not phrase_in(alias, said):
            continue
        at = next(i for i in range(len(said) - len(alias) + 1) if said[i : i + len(alias)] == alias)
        after = said[at + len(alias):]
        if any(w not in _LEAD_IN_KEYS for w in said[:at]) or (after and after[0] in _GOES_ON):
            continue
        if best is not None and best[1] != name:
            return None  # two banks fit equally well: never guess
        best = (len(alias), name)
    return best[1] if best else None
