"""Answer-understanding gaps found by the accuracy benchmark, and their traps.

Each block has the answers that must now be read, and the answers that look
alike and must NOT change: a wrong value printed on a bank form is worse than
asking again. Every value here is made up.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.agent.extract import clean_name_text, extract
from app.forms.models import LocalizedText
from app.forms.pack import PACKS_DIR, load_all
from app.language.address import normalize_address
from app.language.banks import match_bank
from app.language.codes import IFSC_FILLERS, PAN_FILLERS, read_code
from app.language.dates import parse_date, parse_date_detail
from app.language.enum_match import match_enum, synonyms_for
from app.language.mobile import collect_digits, parse_mobile
from app.language.numbers import parse_amount, word_value
from app.language.translit import to_latin_caps

TODAY = dt.date(2026, 11, 29)
PACKS = load_all(PACKS_DIR).packs
AOF = PACKS["bob_aof_individual"].fieldmap
NEFT = PACKS["bob_neft_rtgs_slip"].fieldmap


def _value(field_id: str, said: str, fieldmap=AOF):
    r = extract(fieldmap.get(field_id), said, today=TODAY)
    return r.value if r.ok else None


# --- 1. amounts typed in Latin letters ---------------------------------------


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("dedh lakh", 150_000), ("adhi lakh", 250_000), ("dhai lakh", 250_000), ("sava lakh", 125_000),
        ("sade teen hajar", 3_500), ("saade panch lakh", 550_000), ("pone be lakh", 175_000),
        ("डेढ़ लाख", 150_000), ("ढाई लाख", 250_000), ("सवा लाख", 125_000), ("साढ़े तीन हज़ार", 3_500),
        ("do lakh", 200_000), ("be lakh pachas hajar", 250_000), ("panch so", 500), ("teen sau", 300),
        ("pachas hajar", 50_000), ("ek lakh", 100_000), ("about a lakh", 100_000),
    ],
)
def test_amounts_in_latin_letters(text, value):
    assert parse_amount(text) == value


@pytest.mark.parametrize(
    ("text", "value"),
    [
        # "be", "do", "so" are English words: a number only right before a multiplier.
        ("to be 5000", 5_000), ("I do so 5000", 5_000), ("50000 so please", 50_000), ("it will be 2 lakh", 200_000),
        # An unknown Latin word where the number belongs: refused, never "one thousand".
        ("xyzzy hajar", None), ("pachhotter thousand", None),
        ("one lakh fifty thousand", 150_000), ("1.5 lakh", 150_000), ("50k", 50_000),
    ],
)
def test_latin_number_words_do_not_misread_english(text, value):
    assert parse_amount(text) == value


# --- number tables: zero words, spelling variants ---------------------------


@pytest.mark.parametrize(
    ("word", "value"),
    [
        ("મીંડું", 0), ("મીંડુ", 0), ("શૂન્ય", 0), ("ઝીરો", 0), ("शून्य", 0), ("जीरो", 0), ("ज़ीरो", 0),
        ("અઠ્યાસી", 88), ("ઈઠ્યાસી", 88), ("વીશ", 20), ("ચાળીસ", 40), ("પચીસ", 25), ("એકાણુ", 91),
        ("નવાણું", 99), ("એંશી", 80), ("बाइस", 22), ("पैतालीस", 45), ("अठासी", 88),
    ],
)
def test_number_word_variants(word, value):
    from app.language.normalize import fold

    assert word_value(fold(word)) == value


@pytest.mark.parametrize("word", ["એસી", "નવું", "છે", "સોલા", "બારડોલી", "तेरा", "hello", "be", "do"])
def test_words_that_are_not_numbers(word):
    from app.language.normalize import fold

    assert word_value(fold(word)) is None


def test_zero_words_in_a_mobile_number_and_a_pin():
    assert parse_mobile("છ ત્રણ પાંચ એક બે ચાર સાત આઠ નવ મીંડું") == "6351247890"
    assert collect_digits("ત્રણ આઠ ચાર મીંડું મીંડું બે") == "384002"
    assert _value("address_pincode", "ત્રણ આઠ ચાર મીંડું મીંડું બે") == "384002"


def test_a_pin_said_as_one_number():
    assert _value("address_pincode", "ત્રણ લાખ ચોસઠ હજાર એક") == "364001"
    assert _value("address_pincode", "380015") == "380015"
    assert _value("address_pincode", "બે હજાર") is None  # 2000: not six digits
    assert _value("address_pincode", "ત્રણ આઠ શૂન્ય") is None


# --- 2. sentence frames around a name ---------------------------------------


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("હું કિરણ દેસાઈ છું", "કિરણ દેસાઈ"), ("જી, મારું નામ હિતેશ સોલંકી છે", "હિતેશ સોલંકી"),
        ("જી રમેશ પટેલ", "રમેશ પટેલ"), ("हाँ जी रमेश पटेल", "रमेश पटेल"), ("ji Ramesh Patel", "ramesh patel"),
        ("mera naam Ramesh Patel hai", "ramesh patel"), ("maru naam Ramesh Patel chhe", "ramesh patel"),
        ("my name is Ramesh Patel", "ramesh patel"), ("naam Ramesh Patel che", "ramesh patel"),
        ("main Ramesh Patel hoon", "ramesh patel"), ("मैं राजेश कुमार हूँ", "राजेश कुमार"),
    ],
)
def test_the_sentence_around_a_name_is_cut(said, name):
    assert clean_name_text(said) == name


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("જીતેન્દ્ર શાહ", "જીતેન્દ્ર શાહ"),  # "જી" inside a name
        ("જી કે પટેલ", "જી કે પટેલ"), ("જી. કે. પટેલ", "જી. કે. પટેલ"),  # the initials G. K.
        ("રમેશજી પટેલ", "રમેશજી પટેલ"), ("Hai Nguyen", "hai nguyen"), ("Che Patel", "che patel"),
        ("Ramesh Hai", "ramesh hai"),  # no "mera naam" before it: "Hai" stays
        ("Yes Bank", "yes bank"), ("રમેશ પટેલ", "રમેશ પટેલ"),
    ],
)
def test_real_name_parts_are_not_cut(said, name):
    assert clean_name_text(said) == name


def test_names_through_extract():
    assert _value("full_name", "હું કિરણ દેસાઈ છું", PACKS["mock_demo_form"].fieldmap) == "KIRAN DESAI"
    assert _value("full_name", "જી, મારું નામ હિતેશ સોલંકી છે", PACKS["mock_demo_form"].fieldmap) == "HITESH SOLANKI"
    assert _value("full_name", "mera naam Ramesh Patel hai", PACKS["mock_demo_form"].fieldmap) == "RAMESH PATEL"
    assert _value("full_name", "હા", PACKS["mock_demo_form"].fieldmap) is None
    assert _value("full_name", "હા જી", PACKS["mock_demo_form"].fieldmap) is None


# --- 3. transliteration ------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "latin"),
    [
        ("ઝવેરચંદ મેઘાણી", "ZAVERCHAND MEGHANI"), ("ઝાલા", "ZALA"), ("ઝવેરી", "ZAVERI"),
        ("શાંતિનગર", "SHANTINAGAR"), ("રામનગર", "RAMNAGAR"), ("શ્રીનગર", "SHRINAGAR"), ("विजयनगर", "VIJAYNAGAR"),
        ("નહેરુ નગર", "NEHRU NAGAR"), ("नेहरू नगर", "NEHRU NAGAR"), ("મહેતા", "MEHTA"),
        ("ફ્લેટ નંબર", "FLAT NUMBER"), ("मकान नंबर", "MAKAN NUMBER"), ("બસ સ્ટેન્ડ સામે, હાઈવે રોડ", "BUS STAND SAME, HIGHWAY ROAD"),
        ("પોસ્ટ ઓફિસ", "POST OFFICE"), ("સેક્ટર", "SECTOR"), ("બ્લોક", "BLOCK"), ("ચાર રસ્તા", "CHAR RASTA"),
    ],
)
def test_transliteration_fixes(text, latin):
    assert to_latin_caps(text) == latin


@pytest.mark.parametrize(
    ("text", "latin"),
    [
        ("झा", "JHA"), ("झांसी", "JHANSI"),  # Hindi "झ" stays JH
        ("ગાંધીનગર", "GANDHINAGAR"), ("ભાવનગર", "BHAVNAGAR"), ("નગર", "NAGAR"), ("મંદિર", "MANDIR"),
        ("મહેશ", "MAHESH"), ("કમલેશ", "KAMLESH"), ("રમેશભાઈ પટેલ", "RAMESHBHAI PATEL"),
    ],
)
def test_transliteration_that_must_not_change(text, latin):
    assert to_latin_caps(text) == latin


# --- 4. addresses ------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "want"),
    [
        ("બાર શાંતિનગર સોસાયટી, સ્ટેશન રોડ", "12 SHANTINAGAR SOCIETY, STATION ROAD"),
        ("ફ્લેટ નંબર ત્રણસો બે, શિવમ એપાર્ટમેન્ટ", "FLAT NUMBER 302, SHIVAM APARTMENT"),
        ("પ્લોટ નંબર પિસ્તાલીસ, નવરંગપુરા", "PLOT NUMBER 45, NAVRANGPURA"),
        ("સાત, નહેરુ નગર, આંબાવાડી", "7, NEHRU NAGAR, AMBAVADI"),
        ("બી એકસો એક, ગોકુલધામ સોસાયટી", "B 101, GOKULDHAM SOCIETY"),
        ("એ ચાર, સરદાર પટેલ નગર", "A 4, SARDAR PATEL NAGAR"),
        ("એ 4 સરદાર પટેલ નગર", "A 4 SARDAR PATEL NAGAR"),
        ("पैंतालीस नेहरू नगर, स्टेशन रोड", "45 NEHRU NAGAR, STATION ROAD"),
        ("गांधी नगर, मकान नंबर दस", "GANDHI NAGAR, MAKAN NUMBER 10"),
        ("flat three zero two, Shivam Apartment", "flat 302, Shivam Apartment"),
        ("twelve Lake View Society, Ring Road", "12 Lake View Society, Ring Road"),
        ("મારું સરનામું રામજી મંદિર પાસે, ગામ વાવોલ છે", "RAMJI MANDIR PASE, GAM VAVOL"),
        ("શિવમ એપાર્ટમેન્ટ બી 204", "SHIVAM APARTMENT B 204"),
        ("12 બી, શાંતિનગર", "12 B, SHANTINAGAR"),
        ("બ્લોક સી, સેક્ટર પાંચ", "BLOCK C, SECTOR 5"),
        ("એક સો પાંચ, આનંદ નગર", "105, ANAND NAGAR"),
    ],
)
def test_address_numbers_and_letters(said, want):
    assert _value("address_line_1", said) == want


@pytest.mark.parametrize(
    ("said", "want"),
    [
        ("બારડોલી રોડ, સુરત", "BARDOLI ROAD, SURAT"),  # "બાર" inside a place name
        ("ચાર રસ્તા પાસે, આણંદ", "CHAR RASTA PASE, ANAND"),  # a crossroads, not house 4
        ("ત્રણ દરવાજા પાસે", "TRAN DARVAJA PASE"),
        ("પાંચ બત્તી, ભરૂચ", "PANCH BATTI, BHARUCH"),
        ("સાત બંગલા રોડ", "SAT BANGLA ROAD"),
        ("નવ જીવન સોસાયટી", "NAV JIVAN SOCIETY"),  # "નવ" is "new" here
        ("મંદિર પાસે દસ દુકાન", "MANDIR PASE DAS DUKAN"),  # a number word in the middle stays a word
        ("મંદિર પાસે એ ઘર", "MANDIR PASE E GHAR"),  # "એ" is "that", with no number after it
        ("रामजी मंदिर के पास", "RAMJI MANDIR KE PAS"),  # Hindi "के" is not the letter K
        ("गली नंबर 5 के 12 नंबर", "GALI NUMBER 5 KE 12 NUMBER"),
        ("સો ફૂટ રોડ", "SO FUT ROAD"),
        ("Seven Hills Society", "Seven Hills Society"),
        ("12 Gandhi Road", "12 Gandhi Road"),  # English is kept as typed
    ],
)
def test_address_traps_stay_as_said(said, want):
    assert _value("address_line_1", said) == want


def test_number_words_change_only_in_an_address_line():
    # A city box is not a street address: "બાર" stays a word there.
    assert _value("city_state", "બાર ગામ") == "BAR GAM"
    assert normalize_address("ઘર ચાર રસ્તા પાસે") == "ઘર ચાર રસ્તા પાસે"
    assert normalize_address("ઘર નંબર સાત") == "ઘર નંબર 7"


def test_the_read_back_keeps_the_customers_words():
    r = extract(AOF.get("address_line_1"), "બાર શાંતિનગર", today=TODAY)
    assert r.value == "12 SHANTINAGAR" and r.original == "બાર શાંતિનગર"


# --- 5 and 6. IFSC and PAN said aloud ---------------------------------------


@pytest.mark.parametrize(
    ("said", "code"),
    [
        ("એસ બી આઈ એન 0001234", "SBIN0001234"),
        ("એસ બી આઈ એન શૂન્ય શૂન્ય શૂન્ય એક બે ત્રણ ચાર", "SBIN0001234"),
        ("I N D B zero zero zero zero eight six four", "INDB0000864"),
        ("F D R L triple zero one nine two eight", "FDRL0001928"),
        ("IFSC code is CNRB0002345", "CNRB0002345"),
        ("वाई ई एस बी शून्य शून्य शून्य शून्य दो चार छह", "YESB0000246"),
        ("બી એ આર બી 0 વી એ ડી ઓ ડી એ", "BARB0VADODA"),
        ("sbin0001234", "SBIN0001234"), ("SBIN 0001234", "SBIN0001234"),
    ],
)
def test_ifsc_said_aloud(said, code):
    assert _value("beneficiary_ifsc", said, NEFT) == code


@pytest.mark.parametrize(
    ("said", "code"),
    [
        ("એ બી સી પી ડી એક બે ત્રણ ચાર ઈ", "ABCPD1234E"),
        ("U V W P B double six double nine T", "UVWPB6699T"),
        ("my PAN is MNOPU3397N", "MNOPU3397N"), ("PAN JKLPC1357D", "JKLPC1357D"),
        ("एफ जी एच पी एस एक एक दो दो क्यू", "FGHPS1122Q"),
        ("એ બી સી પી ડી બાર ચોત્રીસ ઈ", "ABCPD1234E"),  # the digits said in pairs
        ("A B C P D twenty three forty five E", "ABCPD2345E"),
        ("abcpe 1234 f", "ABCPE1234F"),
    ],
)
def test_pan_said_aloud(said, code):
    assert _value("pan_no", said) == code


@pytest.mark.parametrize(
    "said",
    [
        "pan BCPD1234E",  # nine signs: the word "pan" must not supply the missing letter
        "જી એ બી સી પી ડી 1234 ઈ",  # "જી" is the letter G in a code: one sign too many
        "it's ABCPD1234E maybe",  # unlisted Latin words stay and break the format
        "હા",
    ],
)
def test_a_pan_is_never_guessed(said):
    assert _value("pan_no", said) is None


def test_letter_names_are_read_only_in_code_fields():
    assert read_code("એ બી સી") == "ABC"
    assert read_code("IFSC code SBIN0001234", IFSC_FILLERS) == "SBIN0001234"
    assert read_code("my pan number is ABCPD1234E", PAN_FILLERS) == "ABCPD1234E"
    # The same words in a name box are a name, not letters.
    assert _value("full_name", "કે બી પટેલ", PACKS["mock_demo_form"].fieldmap) == "KE BI PATEL"


# --- 7. dates ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "day"),
    [
        ("પહેલી જાન્યુઆરી બે હજાર", dt.date(2000, 1, 1)), ("પહેલી જાન્યુઆરી 2000", dt.date(2000, 1, 1)),
        ("બીજી ઓક્ટોબર ઓગણીસો સાઠ", dt.date(1960, 10, 2)), ("2જી ઓક્ટોબર 1960", dt.date(1960, 10, 2)),
        ("ત્રીસ જૂન ઓગણીસો અઠ્યાસી", dt.date(1988, 6, 30)), ("સત્તરમી એપ્રિલ ઓગણીસો એકાણું", dt.date(1991, 4, 17)),
        ("दूसरी अक्टूबर उन्नीस सौ साठ", dt.date(1960, 10, 2)), ("વીસ સાત છ્યાસી", dt.date(1986, 7, 20)),
        ("twelve June nineteen ninety four", dt.date(1994, 6, 12)), ("twenty first June nineteen ninety four", dt.date(1994, 6, 21)),
        ("first of May two thousand five", dt.date(2005, 5, 1)), ("17th of April 1991", dt.date(1991, 4, 17)),
        ("June 12 1994", dt.date(1994, 6, 12)), ("12 June twenty ten", dt.date(2010, 6, 12)),
        ("મારી જન્મ તારીખ સત્તર એપ્રિલ ઓગણીસો એકાણું છે", dt.date(1991, 4, 17)),
    ],
)
def test_spoken_dates(said, day):
    assert parse_date(said, TODAY) == (day, None)


@pytest.mark.parametrize(
    "said",
    [
        "પાંચ મે બે હજાર ચૌદહ",  # an unknown word after "બે હજાર": the year must not be cut to 2000
        "ત્રીસ જૂન ઓગણીસો અઠ્યાસી પછી",
        "નવ આઠ સાત છ પાંચ ચાર",  # six digits said aloud are not a date
        "twenty twenty", "hello",
    ],
)
def test_a_date_is_not_read_from_half_a_number(said):
    assert parse_date(said, TODAY)[0] is None
    assert _value("dob", said, PACKS["mock_demo_form"].fieldmap) is None


@pytest.mark.parametrize(
    ("said", "iso", "warned"),
    [
        ("17/04/26", "2026-04-17", True), ("17/04/27", "1927-04-17", True), ("17-4-91", "1991-04-17", True),
        ("17 એપ્રિલ 91", "1991-04-17", True), ("સત્તર એપ્રિલ એકાણું", "1991-04-17", True),
        ("વીસ સાત છ્યાસી", "1986-07-20", True), ("મારો જન્મ 17 4 91 ના રોજ", "1991-04-17", True),
        ("17/04/1991", "1991-04-17", False), ("1991-04-17", "1991-04-17", False), ("17041991", "1991-04-17", False),
        ("સત્તર એપ્રિલ ઓગણીસો એકાણું", "1991-04-17", False), ("twelve June nineteen ninety four", "1994-06-12", False),
    ],
)
def test_a_two_digit_year_carries_a_warning(said, iso, warned):
    r = extract(PACKS["mock_demo_form"].fieldmap.get("dob"), said, today=TODAY)
    assert r.ok and r.value == iso
    assert r.warning == ("two_digit_year" if warned else None)


def test_the_date_reader_says_when_the_century_was_guessed():
    assert parse_date_detail("17/04/26", TODAY).two_digit_year
    assert not parse_date_detail("17/04/2026", TODAY).two_digit_year


# --- 9. gender words ---------------------------------------------------------

GENDER = {
    "M": LocalizedText(en="Male", gu="પુરુષ", hi="पुरुष"),
    "F": LocalizedText(en="Female", gu="સ્ત્રી", hi="महिला"),
    "T": LocalizedText(en="Third Gender", gu="તૃતીય લિંગ", hi="तृतीय लिंग"),
}


@pytest.mark.parametrize(
    ("said", "code"),
    [
        ("મેલ", "M"), ("મેઈલ", "M"), ("ભાઇ", "M"), ("gents", "M"), ("मर्द", "M"),
        ("ફીમેલ", "F"), ("ફિમેલ", "F"), ("લેડીઝ", "F"), ("લેડિઝ", "F"), ("ladies", "F"), ("લેડીઝ છું", "F"),
        ("aurat", "F"), ("फीमेल", "F"), ("થર્ડ જેન્ડર", "T"), ("किन्नर", "T"),
    ],
)
@pytest.mark.parametrize("field_id", ["gender", "nominee_gender", "gender_of_applicant"])
def test_gender_words_on_any_form(said, code, field_id):
    assert match_enum(said, GENDER, synonyms_for(field_id, list(GENDER))) == code


def test_gender_is_never_guessed():
    words = synonyms_for("gender", list(GENDER))
    assert match_enum("male or female", GENDER, words) is None
    assert match_enum("મેલ કે ફીમેલ", GENDER, words) is None
    assert match_enum("ખબર નથી", GENDER, words) is None
    assert synonyms_for("agenda", list(GENDER)) == {}  # "gender" must be a whole part of the id


# --- bank names --------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("સ્ટેટ બેંક ઓફ ઇન્ડિયા", "STATE BANK OF INDIA"), ("સ્ટેટ બેન્ક", "STATE BANK OF INDIA"), ("એસબીઆઈ", "STATE BANK OF INDIA"),
        ("એસ બી આઈ", "STATE BANK OF INDIA"), ("SBI", "STATE BANK OF INDIA"), ("स्टेट बैंक ऑफ़ इंडिया", "STATE BANK OF INDIA"),
        ("બેંક ઓફ બરોડા", "BANK OF BARODA"), ("बैंक ऑफ़ बड़ौदा", "BANK OF BARODA"), ("bob", "BANK OF BARODA"),
        ("પંજાબ નેશનલ બેંક", "PUNJAB NATIONAL BANK"), ("PNB", "PUNJAB NATIONAL BANK"), ("एचडीएफसी", "HDFC BANK"),
        ("એચ ડી એફ સી બેંક", "HDFC BANK"), ("icici", "ICICI BANK"), ("એક્સિસ બેંક", "AXIS BANK"), ("કોટક", "KOTAK MAHINDRA BANK"),
        ("યુનિયન બેંક", "UNION BANK OF INDIA"), ("બેંક ઓફ ઇન્ડિયા", "BANK OF INDIA"), ("ઇન્ડિયન બેંક", "INDIAN BANK"),
        ("સેન્ટ્રલ બેંક ઓફ ઇન્ડિયા", "CENTRAL BANK OF INDIA"), ("ઇન્ડિયન ઓવરસીઝ બેંક", "INDIAN OVERSEAS BANK"),
        ("યુકો બેંક", "UCO BANK"), ("બેંક ઓફ મહારાષ્ટ્ર", "BANK OF MAHARASHTRA"), ("punjab and sind bank", "PUNJAB AND SIND BANK"),
        ("કેનેરા બેંક", "CANARA BANK"), ("Yes Bank", "YES BANK"), ("indusind bank", "INDUSIND BANK"),
        ("idfc first bank", "IDFC FIRST BANK"), ("ફેડરલ બેંક", "FEDERAL BANK"),
        ("મારી બેંક એચડીએફસી છે", "HDFC BANK"), ("સ્ટેટ બેંક ઓફ ઇન્ડિયા આણંદ શાખા", "STATE BANK OF INDIA"),
    ],
)
def test_known_banks(said, name):
    assert match_bank(said) == name
    assert _value("beneficiary_bank", said, NEFT) == name


@pytest.mark.parametrize(
    "said", ["South Indian Bank", "State Bank of Patiala", "yes", "આણંદ", "કાલુપુર કો-ઓપરેટિવ બેંક", "Union Bank of California"]
)
def test_an_unknown_bank_is_not_matched(said):
    assert match_bank(said) is None


def test_an_unknown_bank_gets_its_english_words_right():
    assert _value("beneficiary_bank", "કાલુપુર બેંક", NEFT) == "KALUPUR BANK"
    assert _value("beneficiary_bank", "South Indian Bank", NEFT) == "SOUTH INDIAN BANK"
    # A person's name box never becomes a bank name.
    assert _value("beneficiary_name", "કોટક", NEFT) == "KOTAK"
    assert _value("beneficiary_branch", "સ્ટેટ બેંક રોડ", NEFT) == "STATE BANK ROAD"
