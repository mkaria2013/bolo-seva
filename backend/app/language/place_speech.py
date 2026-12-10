"""Place names and address words in English capitals, as a Gujarati, Hindi or Marathi voice says them.

The form prints "RAJKOT, GUJARAT": that is what the bank needs, and what the
screen shows. Read out by a Gujarati voice, the same letters come out as
English, or letter by letter ("આર એ જે કોટ" on a live call). For the voice
only, the words are written in the session's own script: "રાજકોટ, ગુજરાત".

Only whole words in capitals are changed, and only words on the lists below
(every state, every district of Gujarat and Maharashtra, and the address words
of ``translit.EXCEPTIONS``). Anything else is left as it was, and English is
never changed.
"""

from __future__ import annotations

import re
from functools import lru_cache

from app.language.translit import EXCEPTIONS

# Latin capitals -> (Gujarati, Devanagari). The spellings people read on signs and maps.
PLACES: dict[str, tuple[str, str]] = {
    # States and union territories, as the postal directory names them.
    "ANDAMAN & NICOBAR ISLANDS": ("આંદામાન અને નિકોબાર ટાપુઓ", "अंडमान और निकोबार द्वीपसमूह"),
    "ANDHRA PRADESH": ("આંધ્ર પ્રદેશ", "आंध्र प्रदेश"),
    "ARUNACHAL PRADESH": ("અરુણાચલ પ્રદેશ", "अरुणाचल प्रदेश"),
    "ASSAM": ("આસામ", "असम"),
    "BIHAR": ("બિહાર", "बिहार"),
    "CHANDIGARH": ("ચંડીગઢ", "चंडीगढ़"),
    "CHHATTISGARH": ("છત્તીસગઢ", "छत्तीसगढ़"),
    "DELHI": ("દિલ્હી", "दिल्ली"),
    "GOA": ("ગોવા", "गोवा"),
    "GUJARAT": ("ગુજરાત", "गुजरात"),
    "HARYANA": ("હરિયાણા", "हरियाणा"),
    "HIMACHAL PRADESH": ("હિમાચલ પ્રદેશ", "हिमाचल प्रदेश"),
    "JHARKHAND": ("ઝારખંડ", "झारखंड"),
    "KARNATAKA": ("કર્ણાટક", "कर्नाटक"),
    "KERALA": ("કેરળ", "केरल"),
    "LAKSHADWEEP": ("લક્ષદ્વીપ", "लक्षद्वीप"),
    "MADHYA PRADESH": ("મધ્ય પ્રદેશ", "मध्य प्रदेश"),
    "MAHARASHTRA": ("મહારાષ્ટ્ર", "महाराष्ट्र"),
    "MANIPUR": ("મણિપુર", "मणिपुर"),
    "MEGHALAYA": ("મેઘાલય", "मेघालय"),
    "MIZORAM": ("મિઝોરમ", "मिज़ोरम"),
    "NAGALAND": ("નાગાલેન્ડ", "नागालैंड"),
    "ODISHA": ("ઓડિશા", "ओडिशा"),
    "PUDUCHERRY": ("પુડુચેરી", "पुडुचेरी"),
    "PUNJAB": ("પંજાબ", "पंजाब"),
    "RAJASTHAN": ("રાજસ્થાન", "राजस्थान"),
    "SIKKIM": ("સિક્કિમ", "सिक्किम"),
    "TAMIL NADU": ("તમિલનાડુ", "तमिलनाडु"),
    "TRIPURA": ("ત્રિપુરા", "त्रिपुरा"),
    "UTTAR PRADESH": ("ઉત્તર પ્રદેશ", "उत्तर प्रदेश"),
    "UTTARAKHAND": ("ઉત્તરાખંડ", "उत्तराखंड"),
    "WEST BENGAL": ("પશ્ચિમ બંગાળ", "पश्चिम बंगाल"),
    "INDIA": ("ભારત", "भारत"),
    # Gujarat: the districts of the postal directory, and the names people also use.
    "AHMEDABAD": ("અમદાવાદ", "अहमदाबाद"),
    "AMRELI": ("અમરેલી", "अमरेली"),
    "ANAND": ("આણંદ", "आणंद"),
    "BANASKANTHA": ("બનાસકાંઠા", "बनासकांठा"),
    "BHARUCH": ("ભરૂચ", "भरूच"),
    "BHAVNAGAR": ("ભાવનગર", "भावनगर"),
    "DAHOD": ("દાહોદ", "दाहोद"),
    "GANDHI NAGAR": ("ગાંધીનગર", "गांधीनगर"),
    "GANDHINAGAR": ("ગાંધીનગર", "गांधीनगर"),
    "JAMNAGAR": ("જામનગર", "जामनगर"),
    "JUNAGADH": ("જૂનાગઢ", "जूनागढ़"),
    "KACHCHH": ("કચ્છ", "कच्छ"),
    "KUTCH": ("કચ્છ", "कच्छ"),
    "KHEDA": ("ખેડા", "खेड़ा"),
    "MAHESANA": ("મહેસાણા", "मेहसाणा"),
    "MEHSANA": ("મહેસાણા", "मेहसाणा"),
    "NARMADA": ("નર્મદા", "नर्मदा"),
    "NAVSARI": ("નવસારી", "नवसारी"),
    "PANCH MAHALS": ("પંચમહાલ", "पंचमहल"),
    "PATAN": ("પાટણ", "पाटण"),
    "PORBANDAR": ("પોરબંદર", "पोरबंदर"),
    "RAJKOT": ("રાજકોટ", "राजकोट"),
    "SABARKANTHA": ("સાબરકાંઠા", "साबरकांठा"),
    "SURAT": ("સુરત", "सूरत"),
    "SURENDRA NAGAR": ("સુરેન્દ્રનગર", "सुरेंद्रनगर"),
    "SURENDRANAGAR": ("સુરેન્દ્રનગર", "सुरेंद्रनगर"),
    "THE DANGS": ("ડાંગ", "डांग"),
    "VADODARA": ("વડોદરા", "वडोदरा"),
    "BARODA": ("બરોડા", "बड़ौदा"),
    "VALSAD": ("વલસાડ", "वलसाड"),
    "MORBI": ("મોરબી", "मोरबी"),
    "BHUJ": ("ભુજ", "भुज"),
    "NADIAD": ("નડિયાદ", "नडियाद"),
    "GODHRA": ("ગોધરા", "गोधरा"),
    "PALANPUR": ("પાલનપુર", "पालनपुर"),
    # Maharashtra: the districts of the postal directory, in Marathi spelling.
    "AHMED NAGAR": ("અહમદનગર", "अहमदनगर"),
    "AHMEDNAGAR": ("અહમદનગર", "अहमदनगर"),
    "AKOLA": ("અકોલા", "अकोला"),
    "AMRAVATI": ("અમરાવતી", "अमरावती"),
    "AURANGABAD": ("ઔરંગાબાદ", "औरंगाबाद"),
    "BEED": ("બીડ", "बीड"),
    "BHANDARA": ("ભંડારા", "भंडारा"),
    "BULDHANA": ("બુલઢાણા", "बुलढाणा"),
    "CHANDRAPUR": ("ચંદ્રપુર", "चंद्रपूर"),
    "DHULE": ("ધુળે", "धुळे"),
    "GADCHIROLI": ("ગઢચિરોલી", "गडचिरोली"),
    "GONDIA": ("ગોંદિયા", "गोंदिया"),
    "HINGOLI": ("હિંગોલી", "हिंगोली"),
    "JALGAON": ("જલગાંવ", "जळगाव"),
    "JALNA": ("જાલના", "जालना"),
    "KOLHAPUR": ("કોલ્હાપુર", "कोल्हापूर"),
    "LATUR": ("લાતુર", "लातूर"),
    "MUMBAI": ("મુંબઈ", "मुंबई"),
    "NAGPUR": ("નાગપુર", "नागपूर"),
    "NANDED": ("નાંદેડ", "नांदेड"),
    "NANDURBAR": ("નંદુરબાર", "नंदुरबार"),
    "NASHIK": ("નાશિક", "नाशिक"),
    "OSMANABAD": ("ઉસ્માનાબાદ", "उस्मानाबाद"),
    "PARBHANI": ("પરભણી", "परभणी"),
    "PUNE": ("પુણે", "पुणे"),
    "RAIGARH(MH)": ("રાયગઢ", "रायगड"),
    "RAIGAD": ("રાયગઢ", "रायगड"),
    "RATNAGIRI": ("રત્નાગિરિ", "रत्नागिरी"),
    "SANGLI": ("સાંગલી", "सांगली"),
    "SATARA": ("સાતારા", "सातारा"),
    "SINDHUDURG": ("સિંધુદુર્ગ", "सिंधुदुर्ग"),
    "SOLAPUR": ("સોલાપુર", "सोलापूर"),
    "THANE": ("થાણે", "ठाणे"),
    "WARDHA": ("વર્ધા", "वर्धा"),
    "WASHIM": ("વાશિમ", "वाशिम"),
    "YAVATMAL": ("યવતમાળ", "यवतमाळ"),
}

_GUJARATI = re.compile(r"[઀-૿]")
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")


@lru_cache(maxsize=1)
def _words() -> dict[str, tuple[str | None, str | None]]:
    """Every known word: the lists above first, then translit's address words turned round."""
    out: dict[str, tuple[str | None, str | None]] = {k: v for k, v in PLACES.items()}
    for native, latin in EXCEPTIONS.items():
        if not re.fullmatch(r"[A-Z][A-Z-]*", latin) or latin in PLACES:
            continue
        gu, dev = out.get(latin, (None, None))
        # The first spelling written for a word is the usual one ("ROAD" -> "રોડ").
        if gu is None and _GUJARATI.search(native):
            gu = native
        if dev is None and _DEVANAGARI.search(native):
            dev = native
        out[latin] = (gu, dev)
    return out


@lru_cache(maxsize=1)
def _pattern() -> re.Pattern[str]:
    # Longest first, so "WEST BENGAL" is one place and not "WEST" and "BENGAL".
    keys = sorted(_words(), key=len, reverse=True)
    alternatives = "|".join(re.escape(k).replace(r"\ ", r"\s+") for k in keys)
    # A whole word in capitals only: not part of an email, a code or a longer word.
    return re.compile(rf"(?<![A-Za-z0-9@._-])(?:{alternatives})(?![A-Za-z0-9@_-])(?!\.[A-Za-z])")


def for_speech(text: str, language: str) -> str:
    """``text`` with known place and address words in the voice's own script. The screen keeps the capitals."""
    lang = str(language or "").lower()
    if lang.startswith("gu"):
        index = 0
    elif lang.startswith(("hi", "mr")):
        index = 1
    else:
        return text  # English reads English
    words = _words()

    def native(m: re.Match[str]) -> str:
        key = re.sub(r"\s+", " ", m.group(0))
        said = words.get(key, (None, None))[index]
        return said or m.group(0)

    return _pattern().sub(native, text)
