"""Gujarati or Devanagari names -> Latin capitals.

    to_latin_caps("રમેશભાઈ પટેલ")  -> "RAMESHBHAI PATEL"
    to_latin_caps("કમલેશ")          -> "KAMLESH"
    to_latin_caps("नरेन्द्र")         -> "NARENDRA"

Bank forms need names in English block capitals. The spelling here is a
reasonable default, not the truth: a person's name must match their PAN and
Aadhaar, so the agent reads the Latin form back and the user can correct it.

How it works:

* Gujarati (U+0A80) and Devanagari (U+0900) have the same layout, so one table
  indexed by the offset inside the block serves both scripts.
* Each consonant carries an inherent "a" unless a vowel sign or a virama follows.
* Schwa deletion (the key to readable names): the inherent "a" is dropped
  - at the end of a word ("રમેશ" -> RAMESH, not RAMESHA), except after a
    conjunct that ends in R or Y ("નરેન્દ્ર" -> NARENDRA, "આદિત્ય" -> ADITYA);
  - in the middle of a word, between a vowel and a consonant that has its own
    vowel ("કમલેશ" -> KAMLESH, "રમેશભાઈ" -> RAMESHBHAI). Work from right to left.
* Long and short vowels give the same letter: "દીપ" -> DIP. Users who write
  DEEP correct it in the read-back, or type the spelling.
* ``EXCEPTIONS`` overrides whole words where the rules are wrong.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from app.language.digits import to_ascii_digits

GU_BASE, DEV_BASE = 0x0A80, 0x0900

_CONSONANTS = {
    0x15: "K", 0x16: "KH", 0x17: "G", 0x18: "GH", 0x19: "N",
    0x1A: "CH", 0x1B: "CHH", 0x1C: "J", 0x1D: "JH", 0x1E: "N",
    0x1F: "T", 0x20: "TH", 0x21: "D", 0x22: "DH", 0x23: "N",
    0x24: "T", 0x25: "TH", 0x26: "D", 0x27: "DH", 0x28: "N", 0x29: "N",
    0x2A: "P", 0x2B: "PH", 0x2C: "B", 0x2D: "BH", 0x2E: "M",
    0x2F: "Y", 0x30: "R", 0x31: "R", 0x32: "L", 0x33: "L", 0x34: "L",
    0x35: "V", 0x36: "SH", 0x37: "SH", 0x38: "S", 0x39: "H",
    # Devanagari precomposed nukta letters
    0x58: "K", 0x59: "KH", 0x5A: "G", 0x5B: "Z", 0x5C: "R", 0x5D: "RH", 0x5E: "F", 0x5F: "Y",
}
# Gujarati names write "ફ" as F: ફાલ્ગુની -> FALGUNI.
# "ઝ" is Z in Gujarati names and places (ઝવેરી ZAVERI, ઝાલા ZALA, ઝાલોદ ZALOD);
# Hindi "झ" stays JH (झा JHA, झांसी JHANSI), and Hindi writes Z as "ज़".
_GU_OVERRIDES = {0x2B: "F", 0x1D: "Z"}
# A nukta after these consonants changes the sound: ड़ -> R, ज़ -> Z, फ़ -> F.
_NUKTA = {0x21: "R", 0x22: "RH", 0x1C: "Z", 0x2B: "F", 0x15: "K", 0x16: "KH", 0x17: "G"}

_VOWELS = {  # independent vowels
    0x05: "A", 0x06: "A", 0x07: "I", 0x08: "I", 0x09: "U", 0x0A: "U", 0x0B: "RU",
    0x0D: "E", 0x0E: "E", 0x0F: "E", 0x10: "AI", 0x11: "O", 0x12: "O", 0x13: "O", 0x14: "AU",
    0x72: "A",  # Devanagari "ॲ", the Marathi letter for the English "a" of "axis", "address"
}
_MATRAS = {  # dependent vowel signs
    0x3E: "A", 0x3F: "I", 0x40: "I", 0x41: "U", 0x42: "U", 0x43: "RU", 0x44: "RU",
    0x45: "E", 0x46: "E", 0x47: "E", 0x48: "AI", 0x49: "O", 0x4A: "O", 0x4B: "O", 0x4C: "AU",
}
CHANDRABINDU, ANUSVARA, VISARGA, NUKTA, VIRAMA, AVAGRAHA = 0x01, 0x02, 0x03, 0x3C, 0x4D, 0x3D
_LABIALS = {"P", "PH", "F", "B", "BH", "M"}

INHERENT = "\0a"  # marker for the inherent vowel, before schwa deletion

# Whole-word overrides, keyed by the word as written. Add names here when the
# rules give a spelling that people do not use.
EXCEPTIONS: dict[str, str] = {
    "ચૌધરી": "CHAUDHARI",
    "सिंह": "SINGH",
    "जी": "JI",
    # Places and address words: the spelling on maps, IDs and bank records, not the
    # letter-by-letter one ("GUJRAT", "AMDAVAD", "GANDHINGAR" would print otherwise).
    "ગુજરાત": "GUJARAT", "गुजरात": "GUJARAT", "મહારાષ્ટ્ર": "MAHARASHTRA", "महाराष्ट्र": "MAHARASHTRA",
    "રાજસ્થાન": "RAJASTHAN", "राजस्थान": "RAJASTHAN", "ભારત": "INDIA", "भारत": "INDIA",
    "અમદાવાદ": "AHMEDABAD", "अहमदाबाद": "AHMEDABAD", "ગાંધીનગર": "GANDHINAGAR", "गांधीनगर": "GANDHINAGAR",
    "વડોદરા": "VADODARA", "बड़ौदा": "VADODARA", "વડોદરા": "VADODARA", "બરોડા": "BARODA",
    "સુરત": "SURAT", "सूरत": "SURAT", "રાજકોટ": "RAJKOT", "राजकोट": "RAJKOT",
    "આણંદ": "ANAND", "ભાવનગર": "BHAVNAGAR", "જામનગર": "JAMNAGAR", "જૂનાગઢ": "JUNAGADH",
    "મહેસાણા": "MEHSANA", "નડિયાદ": "NADIAD", "ભરૂચ": "BHARUCH", "વલસાડ": "VALSAD",
    "નવસારી": "NAVSARI", "પાટણ": "PATAN", "પોરબંદર": "PORBANDAR", "મોરબી": "MORBI",
    "કચ્છ": "KUTCH", "ભુજ": "BHUJ", "ગોધરા": "GODHRA", "પાલનપુર": "PALANPUR", "અમરેલી": "AMRELI",
    "મુંબઈ": "MUMBAI", "मुंबई": "MUMBAI", "દિલ્હી": "DELHI", "दिल्ली": "DELHI",
    "રોડ": "ROAD", "रोड": "ROAD", "સોસાયટી": "SOCIETY", "सोसाइटी": "SOCIETY",
    "ફ્લેટ": "FLAT", "फ्लैट": "FLAT", "એપાર્ટમેન્ટ": "APARTMENT", "स्टेशन": "STATION", "સ્ટેશન": "STATION",
    "મંદિર": "MANDIR", "मंदिर": "MANDIR",
    # Names where the letter-by-letter spelling is not the one people write.
    "નહેરુ": "NEHRU", "નેહરુ": "NEHRU", "નહેરૂ": "NEHRU", "મહેતા": "MEHTA",
    # English words inside an Indian address or a bank name. Spoken, they are
    # written in Gujarati or Hindi letters; on the form they are English words.
    "નંબર": "NUMBER", "नंबर": "NUMBER", "नम्बर": "NUMBER",
    "બસ": "BUS", "बस": "BUS", "સ્ટેન્ડ": "STAND", "સ્ટેંડ": "STAND", "स्टैंड": "STAND", "स्टैण्ड": "STAND",
    "હાઈવે": "HIGHWAY", "હાઇવે": "HIGHWAY", "हाईवे": "HIGHWAY", "हाइवे": "HIGHWAY",
    "સ્ટ્રીટ": "STREET", "स्ट्रीट": "STREET", "કોલોની": "COLONY", "कॉलोनी": "COLONY", "कालोनी": "COLONY",
    "એપાર્ટમેન્ટ્સ": "APARTMENTS", "અપાર્ટમેન્ટ": "APARTMENT", "अपार्टमेंट": "APARTMENT",
    "બ્લોક": "BLOCK", "ब्लॉक": "BLOCK", "ब्लाक": "BLOCK", "સેક્ટર": "SECTOR", "सेक्टर": "SECTOR",
    "પ્લોટ": "PLOT", "प्लॉट": "PLOT", "प्लाट": "PLOT", "પોસ્ટ": "POST", "पोस्ट": "POST",
    "ઓફિસ": "OFFICE", "ઑફિસ": "OFFICE", "ऑफिस": "OFFICE", "आफिस": "OFFICE",
    "સ્કૂલ": "SCHOOL", "સ્કુલ": "SCHOOL", "स्कूल": "SCHOOL",
    "હોસ્પિટલ": "HOSPITAL", "हॉस्पिटल": "HOSPITAL",
    "માર્કેટ": "MARKET", "मार्केट": "MARKET", "ક્રોસ": "CROSS", "क्रॉस": "CROSS",
    "સર્કલ": "CIRCLE", "सर्कल": "CIRCLE", "ટાવર": "TOWER", "टावर": "TOWER",
    "કોમ્પ્લેક્ષ": "COMPLEX", "કોમ્પ્લેક્સ": "COMPLEX", "कॉम्प्लेक्स": "COMPLEX",
    "પાર્ક": "PARK", "पार्क": "PARK", "હાઉસ": "HOUSE", "हाउस": "HOUSE",
    "રેલવે": "RAILWAY", "રેલ્વે": "RAILWAY", "रेलवे": "RAILWAY",
    "બિલ્ડિંગ": "BUILDING", "બિલ્ડીંગ": "BUILDING", "बिल्डिंग": "BUILDING",
    "ફ્લોર": "FLOOR", "फ्लोर": "FLOOR", "વિંગ": "WING", "विंग": "WING",
    "રિંગ": "RING", "રીંગ": "RING", "रिंग": "RING", "ગેટ": "GATE", "गेट": "GATE",
    "કોલેજ": "COLLEGE", "कॉलेज": "COLLEGE", "હોટલ": "HOTEL", "હોટેલ": "HOTEL", "होटल": "HOTEL",
    "નિયર": "NEAR", "नियर": "NEAR", "ઓપોઝિટ": "OPPOSITE", "अपोजिट": "OPPOSITE",
    "બેંક": "BANK", "બેન્ક": "BANK", "बैंक": "BANK", "बैन्क": "BANK",
    "ઓફ": "OF", "ઑફ": "OF", "ऑफ": "OF", "ऑफ़": "OF", "आफ": "OF",
    "ઇન્ડિયા": "INDIA", "ઈન્ડિયા": "INDIA", "इंडिया": "INDIA", "इण्डिया": "INDIA",
    "સ્ટેટ": "STATE", "स्टेट": "STATE", "નેશનલ": "NATIONAL", "नेशनल": "NATIONAL",
    "સેન્ટ્રલ": "CENTRAL", "सेंट्रल": "CENTRAL", "યુનિયન": "UNION", "यूनियन": "UNION",
    "કો-ઓપરેટિવ": "CO-OPERATIVE", "કોઓપરેટિવ": "CO-OPERATIVE", "को-ऑपरेटिव": "CO-OPERATIVE",
    # More English words of Indian addresses, letter by letter "YUNIVRSITI", "SETELAIT".
    "યુનિવર્સિટી": "UNIVERSITY", "युनिवर्सिटी": "UNIVERSITY", "यूनिवर्सिटी": "UNIVERSITY",
    "સેટેલાઇટ": "SATELLITE", "સેટેલાઈટ": "SATELLITE", "सैटेलाइट": "SATELLITE", "सॅटेलाइट": "SATELLITE",
    "એરિયા": "AREA", "एरिया": "AREA", "ગાર્ડન": "GARDEN", "गार्डन": "GARDEN",
    "રેસિડેન્સી": "RESIDENCY", "रेसिडेंसी": "RESIDENCY", "હાઇટ્સ": "HEIGHTS", "हाइट्स": "HEIGHTS",
    "ટેનામેન્ટ": "TENAMENT", "ટેનામેન્ટ્સ": "TENAMENTS", "એસ્ટેટ": "ESTATE", "इस्टेट": "ESTATE",
    "ઇન્ડસ્ટ્રિયલ": "INDUSTRIAL", "इंडस्ट्रियल": "INDUSTRIAL", "પ્લાઝા": "PLAZA", "प्लाजा": "PLAZA",
    "સ્ક્વેર": "SQUARE", "स्क्वेयर": "SQUARE", "લેન": "LANE", "लेन": "LANE",
    "ન્યુ": "NEW", "ન્યૂ": "NEW", "न्यू": "NEW", "ઓલ્ડ": "OLD", "ओल्ड": "OLD",
    "ઈસ્ટ": "EAST", "ઇસ્ટ": "EAST", "ईस्ट": "EAST", "વેસ્ટ": "WEST", "वेस्ट": "WEST",
    "નોર્થ": "NORTH", "नॉर्थ": "NORTH", "સાઉથ": "SOUTH", "साउथ": "SOUTH",
    "પેલેસ": "PALACE", "पैलेस": "PALACE", "શોપ": "SHOP", "शॉप": "SHOP", "મોલ": "MALL", "मॉल": "MALL",
    # Heard on the website voice test, 10 December 2026: "સાંઈ દર્શન" printed SANI, "મેઇન બજાર"
    # MEIN BAJAR, "એમજી રોડ" EMJI ROAD.
    "સાંઈ": "SAI", "સાઈ": "SAI", "સાંઇ": "SAI", "साईं": "SAI", "साई": "SAI",
    "મેઇન": "MAIN", "મેઈન": "MAIN", "मेन": "MAIN", "બજાર": "BAZAR", "બઝાર": "BAZAR", "बाजार": "BAZAR", "बाज़ार": "BAZAR",
    "એમજી": "MG", "એમ.જી.": "MG", "एमजी": "MG", "एम.जी.": "MG",
    # --- Marathi -----------------------------------------------------------------
    # Surnames and first names as Marathi speakers write them on an Aadhaar card.
    # The rules above give KULAKRNI, PAVAR, CHAVHAN, JNANESHVAR: Marathi keeps the
    # vowel before a conjunct, writes "व" as W in many names and "ज्ञ" as DNY.
    "कुलकर्णी": "KULKARNI", "नाडकर्णी": "NADKARNI", "चव्हाण": "CHAVAN", "गायकवाड": "GAIKWAD",
    "ठाकरे": "THAKARE", "फडणवीस": "FADNAVIS", "पवार": "PAWAR", "सावंत": "SAWANT", "वाघ": "WAGH",
    "वाघमारे": "WAGHMARE", "वानखेडे": "WANKHEDE", "गोखले": "GOKHALE", "रानडे": "RANADE",
    "गावस्कर": "GAVASKAR", "सोनावणे": "SONAWANE", "सोनवणे": "SONAWANE", "गवळी": "GAWALI",
    "सूर्यवंशी": "SURYAWANSHI", "तावडे": "TAWDE", "गडकरी": "GADKARI", "आठवले": "ATHAWALE",
    "लिमये": "LIMAYE", "सहस्रबुद्धे": "SAHASRABUDDHE", "घोरपडे": "GHORPADE", "राव": "RAO",
    "ज्ञानेश्वर": "DNYANESHWAR", "ज्ञानदेव": "DNYANDEV", "ज्ञानेश": "DNYANESH", "ज्ञानोबा": "DNYANOBA",
    "प्रज्ञा": "PRADNYA", "विठ्ठल": "VITTHAL", "यशवंत": "YASHWANT", "चंद्रकांत": "CHANDRAKANT",
    "प्रथमेश": "PRATHAMESH", "कृष्ण": "KRISHNA", "कृष्णा": "KRISHNA", "बाळकृष्ण": "BALKRISHNA",
    "अश्विनी": "ASHWINI", "स्वाती": "SWATI", "पल्लवी": "PALLAVI", "शकुंतला": "SHAKUNTALA",
    "भाग्यश्री": "BHAGYASHRI", "राजश्री": "RAJASHRI", "जयश्री": "JAYASHRI", "ऐश्वर्या": "AISHWARYA",
    "पार्वती": "PARVATI", "द्रौपदी": "DRAUPADI", "छत्रपती": "CHHATRAPATI",
    # Places in Maharashtra, as on maps and in bank records.
    "अहमदनगर": "AHMEDNAGAR", "अमरावती": "AMRAVATI", "परभणी": "PARBHANI", "चंद्रपूर": "CHANDRAPUR",
    "बारामती": "BARAMATI", "बीड": "BEED", "रायगड": "RAIGAD", "वर्धा": "WARDHA", "चिंचवड": "CHINCHWAD",
    "गाव": "GAON", "वाडी": "WADI", "वाडा": "WADA",
    # The Pune "peths" are named after the days of the week.
    "सोमवार": "SOMWAR", "मंगळवार": "MANGALWAR", "बुधवार": "BUDHWAR", "गुरुवार": "GURUWAR",
    "शुक्रवार": "SHUKRAWAR", "शनिवार": "SHANIWAR", "रविवार": "RAVIWAR",
    # English words in a Marathi address or bank name, in the Marathi spelling.
    "बँक": "BANK", "बॅंक": "BANK", "बॅँक": "BANK", "सोसायटी": "SOCIETY", "फ्लॅट": "FLAT", "कॉलनी": "COLONY",
    "चाळ": "CHAWL", "हायवे": "HIGHWAY", "टॉवर": "TOWER", "स्टँड": "STAND", "स्टॅंड": "STAND",
    "नॅशनल": "NATIONAL", "युनियन": "UNION", "अँड": "AND", "ॲण्ड": "AND", "ओव्हरसीज": "OVERSEAS",
    "को-ऑपरेटिव्ह": "CO-OPERATIVE", "अपार्टमेंट्स": "APARTMENTS", "ॲव्हेन्यू": "AVENUE",
    "ॲक्सिस": "AXIS", "अॅक्सिस": "AXIS",
}
# "શાંતિનગર", "रामनगर": the place ending NAGAR keeps both vowels. The general
# rule would drop the first one (SHANTINGAR), which is not how anyone writes it.
_NAGAR = ("નગર", "नगर")
# Marathi endings that people write another way than the letters say: a village
# name ends in GAON ("जळगाव" JALGAON, "मालेगाव"), a man's name in RAO ("बाजीराव"
# BAJIRAO, "भालेराव"). Only after two letters or more, so a short Hindi word
# ("लगाव") keeps its old reading.
_MARATHI_ENDINGS = (("गाव", "GAON"), ("राव", "RAO"))
# Punctuation after a word ("અમદાવાદ,") does not hide it from the table.
_TRAILING_PUNCT = ",.;:!?)"


@dataclass
class _Unit:
    cons: list[tuple[str, int]] = field(default_factory=list)  # (latin, offset)
    vowel: str | None = INHERENT  # None: no vowel (virama, or deleted schwa)
    nasal: bool = False
    visarga: bool = False
    open_cluster: bool = False  # the last mark was a virama

    def has_vowel(self) -> bool:
        return self.vowel is not None


def _offset(ch: str) -> tuple[int, bool] | None:
    cp = ord(ch)
    if GU_BASE <= cp <= GU_BASE + 0x7F:
        return cp - GU_BASE, True
    if DEV_BASE <= cp <= DEV_BASE + 0x7F:
        return cp - DEV_BASE, False
    return None


def _word(word: str) -> str:
    if word in EXCEPTIONS:
        return EXCEPTIONS[word]
    bare = word.rstrip(_TRAILING_PUNCT)
    if bare != word and bare in EXCEPTIONS:
        return EXCEPTIONS[bare] + word[len(bare):]
    for ending in _NAGAR:
        if bare.endswith(ending) and len(bare) > len(ending):
            return _word(bare[: -len(ending)]) + "NAGAR" + word[len(bare):]
    for ending, latin_ending in _MARATHI_ENDINGS:
        head = bare[: -len(ending)]
        # The head must end in a full syllable: after a virama the ending is part of a conjunct.
        if bare.endswith(ending) and len(head) >= 2 and ord(head[-1]) != DEV_BASE + VIRAMA:
            return _word(head) + latin_ending + word[len(bare):]
    units: list[_Unit] = []
    latin_tail: list[str] = []  # non-Indic characters inside the word

    for ch in word:
        info = _offset(ch)
        if info is None:
            latin_tail.append(ch.upper())
            continue
        off, gujarati = info
        if off in _CONSONANTS:
            latin = _GU_OVERRIDES.get(off, _CONSONANTS[off]) if gujarati else _CONSONANTS[off]
            if units and units[-1].open_cluster:
                units[-1].cons.append((latin, off))
                units[-1].open_cluster = False
                units[-1].vowel = INHERENT
            else:
                units.append(_Unit(cons=[(latin, off)]))
        elif off in _MATRAS and units:
            units[-1].vowel = _MATRAS[off]
            units[-1].open_cluster = False
        elif off in _VOWELS:
            units.append(_Unit(vowel=_VOWELS[off]))
        elif off == VIRAMA and units:
            units[-1].vowel = None
            units[-1].open_cluster = True
        elif off == NUKTA and units and units[-1].cons:
            latin, base = units[-1].cons[-1]
            units[-1].cons[-1] = (_NUKTA.get(base, latin), base)
        elif off in (ANUSVARA, CHANDRABINDU) and units:
            units[-1].nasal = True
        elif off == VISARGA and units:
            units[-1].visarga = True
        # avagraha, digits and other signs carry no sound in a name

    _delete_schwas(units)

    out: list[str] = []
    for i, u in enumerate(units):
        out.extend(latin for latin, _ in u.cons)
        if u.vowel == INHERENT:
            out.append("A")
        elif u.vowel:
            out.append(u.vowel)
        if u.nasal:
            nxt = units[i + 1].cons[0][0] if i + 1 < len(units) and units[i + 1].cons else ""
            out.append("M" if nxt in _LABIALS else "N")
        if u.visarga:
            out.append("H")
    return "".join(out) + "".join(latin_tail)


def _delete_schwas(units: list[_Unit]) -> None:
    if not units:
        return
    last = units[-1]
    if last.vowel == INHERENT and last.cons and not last.nasal and not last.visarga and len(units) > 1:
        keep = len(last.cons) > 1 and last.cons[-1][0] in {"R", "Y"}
        if not keep:
            last.vowel = None
    # medial schwas, right to left: V C(a) C V  ->  V C C V
    for i in range(len(units) - 2, 0, -1):
        u = units[i]
        if u.vowel != INHERENT or u.nasal or u.visarga or not u.cons:
            continue
        prev, nxt = units[i - 1], units[i + 1]
        if prev.has_vowel() and nxt.cons and nxt.has_vowel():
            u.vowel = None


def plain_latin(text: str) -> str:
    """Drop accents ("José" -> "Jose", "Zoë" -> "Zoe") and keep only what the
    built-in PDF fonts can print (Windows-1252): no emoji, no other scripts."""
    out = []
    for ch in unicodedata.normalize("NFKD", text):
        if unicodedata.combining(ch):
            continue
        try:
            ch.encode("cp1252")
            out.append(ch)
        except UnicodeEncodeError:
            out.append(" ")
    return re.sub(r" +", " ", "".join(out)).strip()


def to_latin_caps(text: str) -> str:
    """Transliterate each word; Latin text is upper-cased. Spaces are collapsed."""
    text = unicodedata.normalize("NFC", to_ascii_digits(text))
    # Gujarati "જ્ઞ" is written GN in names: Pragnesh, Yagnesh, Gnan. Letter by letter it
    # comes out JN ("PRAJNESH"), which no one of that name writes. Heard on a live call.
    text = text.replace("જ્ઞ", "ગ્ન")
    # The danda ends a sentence in what speech-to-text writes ("... સરદારનગર।"). Joined to
    # the last word it changed its spelling: "SARDARANGAR", "RAMANGAR". It is a full stop.
    text = text.replace("।", ". ").replace("॥", ". ")
    words = [w for w in re.split(r"\s+", text.strip()) if w]
    return plain_latin(" ".join(_word(w) for w in words)).upper()
