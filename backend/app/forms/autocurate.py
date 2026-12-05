"""Decide which proposed boxes the agent asks, and how (N12.4).

The scanner (``ingest.propose``) reports every label it can place. This step
judges the labels: what must stay blank (office use, OTP, ...), headings and
tick-box captions that are not boxes at all, and a better type guess.

Everything here is a fixed rule on the label text and the box geometry. There
is no network call and no model, so the same file always gives the same
questions, and a rule such as "never ask for an OTP" cannot be talked around.

Nothing in this module logs a label or a value. A half-filled upload can
carry personal data; only counts are logged.

The contract other modules rely on is ``curate``.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from typing import Any

from app.forms import ingest
from app.forms.ingest import ProposedField, Proposal
from app.forms.models import FieldType

log = logging.getLogger(__name__)

SKIP_SIGNATURE = "signature"
SKIP_OFFICE = "office_use"
SKIP_SECRET = "secret"
SKIP_HEADING = "heading"
SKIP_OPTION = "option"
SKIP_UNREADABLE = "unreadable"

# A phrase with more words than this (brackets not counted) is a sentence.
MAX_FIELD_WORDS = 6

# Types the scanner sets from the PDF itself (a choice list, a tick box).
# A label keyword must not replace them.
_FIXED_TYPES = {FieldType.ENUM.value, FieldType.BOOL.value}
_ALLOWED_TYPES = {t.value for t in FieldType}

_FLAGS = re.IGNORECASE

# --- Never ask: secrets (scam guard) ----------------------------------------

_SECRET_RE = re.compile(
    r"\botp\b|one[\s-]*time[\s-]*pass(?:word|code)|pass\s*word|\bpasscode\b"
    r"|\bcvv2?\b|\bcvc2?\b|\bcvn\b|security code|\b[mt]-?pin\b"
    r"|ઓટીપી|ઓ\.?ટી\.?પી|પાસવર્ડ|સીવીવી"
    r"|ओटीपी|ओ\.?टी\.?पी|पासवर्ड|सीवीवी",
    _FLAGS,
)
_PIN_RE = re.compile(r"\bpin\b|પિન|पिन", _FLAGS)
# A postal PIN code is an address part, not a secret.
_PINCODE_RE = re.compile(
    r"pin\s*code|postal|\bpost\b|\bzip\b|પિન\s*કોડ|પીન\s*કોડ|पिन\s*कोड", _FLAGS
)
_PIN_CONTEXT_RE = re.compile(
    r"\batm\b|\bupi\b|card|debit|credit|secret|transaction|login|net\s*banking"
    r"|એટીએમ|કાર્ડ|યુપીઆઈ|एटीएम|कार्ड|यूपीआई",
    _FLAGS,
)
_CARD_NUMBER_RE = re.compile(
    r"card\s*(?:no|number|num|#)|(?:debit|credit|atm)\s*card.*(?:expiry|valid)"
    r"|કાર્ડ\s*(?:નંબર|નં)|कार्ड\s*(?:नंबर|संख्या|सं)",
    _FLAGS,
)
# "Aadhaar card number" is an identity number, not a payment card.
_ID_CARD_RE = re.compile(
    r"aadhaa?r|adhar|\bpan\b|ration|\bjob\b|voter|identity|\bid\b|health|election"
    r"|labou?r|આધાર|પાન|રેશન|आधार|पैन|राशन",
    _FLAGS,
)

# --- Never ask: the bank fills these ----------------------------------------

_OFFICE_RE = re.compile(
    r"\bfor\s+(?:the\s+)?(?:office|bank|branch|official)\b"
    r"|\b(?:office|bank|branch|official)(?:'s)?\s+use\b"
    r"|\b(?:verified|checked|approved|passed|entered|scrutini[sz]ed|sanctioned"
    r"|processed|received)\s+by\b"
    r"|\bauthori[sz]ed\s+signator(?:y|ies)\b"
    r"|\bofficer(?:'s)?\b|\bofficials?\b(?!\s+(?:address|e-?mail|designation))"
    r"|\bseal\b|\bstamp\b|\bmanager\b|\b(?:clerk|cashier|teller|operator)\b"
    r"|\bcustomer\s*id\b|\bcust\.?\s*id\b|\bcif\b|\ballott?ed\b|\bscroll\s+no\b"
    # Gujarati
    r"|કાર્યાલય(?:ના|ની|ન)?\s*(?:ઉપયોગ|વપરાશ)|ઓફિસ(?:ના)?\s*ઉપયોગ|કચેરી(?:ના)?\s*ઉપયોગ"
    r"|(?:બેંક|બેન્ક|શાખા)(?:ના|ની)?\s*ઉપયોગ|અધિકારી|અધિકૃત\s*સહી|સિક્કો|ચકાસણી\s*કરનાર"
    # Hindi
    r"|कार्यालय(?:ीन)?\s*(?:के\s*)?(?:उपयोग|प्रयोग)|(?:बैंक|शाखा)\s*(?:के\s*)?(?:उपयोग|प्रयोग)"
    r"|अधिकारी|प्राधिकृत\s*हस्ताक्षर|मुहर|सील|सत्यापित|सत्यापनकर्ता",
    _FLAGS,
)

# Signature words the scanner's English-only pattern does not know.
_SIGNATURE_EXTRA_RE = re.compile(
    r"\bsign\b|હસ્તાક્ષર|સહી|અંગૂઠ|અંગુઠ|ફોટો|हस्ताक्षर|अंगूठ|फोटो", _FLAGS
)

# --- Headings and instructions ----------------------------------------------

# Words that give an order or state a rule. A field label names a thing.
_INSTRUCTION_RE = re.compile(
    r"\b(?:please|kindly|tick|ticked|strike|refer|note|hereby|declare[sd]?"
    r"|declaration|undertak\w*|certify|agree|instructions?|annexure|appendix"
    r"|enclos\w*|attach\w*|submit\w*|provide|fill(?:ed)?|select|must|should"
    r"|shall|which|wherever|whichever)\b"
    r"|\bi\s*/\s*we\b|\bwe\s*/\s*i\b|\bform\s+no\b"
    r"|\bif\b(?!\s+(?:any|applicable|available))"
    r"|કૃપા|ઘોષણા|એકરાર|સૂચના|कृपया|घोषणा|अनुदेश|निर्देश|सूचना",
    _FLAGS,
)
# A bank or branch name printed as the title of the page.
_BANK_OF_RE = re.compile(r"\bbank\s+of\s+\w+|बैंक\s+ऑफ|બેંક\s+ઓફ|બેન્ક\s+ઓફ", _FLAGS)
_BANK_END_RE = re.compile(r"\bbank(?:\s+(?:ltd|limited))?$", _FLAGS)
_BANK_FIELD_RE = re.compile(r"\bname\b|\bof\b|\bbranch\b", _FLAGS)
# Section and table headings.
_SECTION_RE = re.compile(r"\b(?:details|particulars|description|information)\b", _FLAGS)
_STATEMENT_RE = re.compile(r"\b(?:is|are)\b", _FLAGS)
_PARENS_RE = re.compile(r"\([^()]*\)")

# --- Tick-box captions -------------------------------------------------------

OPTION_CAPTIONS: frozenset[str] = frozenset(
    {
        # Gender, title, marital status.
        "male", "female", "third gender", "transgender", "other", "others",
        "m", "f", "t", "mr", "mrs", "ms", "miss", "shri", "smt", "kum", "dr",
        "married", "unmarried", "single", "divorced", "widow", "widower", "widowed",
        # Yes and no.
        "yes", "no", "y", "n",
        # Account and customer kinds.
        "savings", "saving", "current", "sb", "ca", "cc", "od", "joint", "individual",
        "resident", "non resident", "nri", "resident individual",
        "non resident indian", "foreign national", "person of indian origin",
        "pio", "oci", "indian", "minor", "major", "self",
        "simplified", "small", "normal", "new", "update", "existing",
        # Payment modes.
        "cash", "cheque", "transfer", "neft", "rtgs", "imps",
        # Occupation, community, area.
        "salaried", "self employed", "business", "retired", "housewife", "student",
        "private sector", "public sector", "government sector", "not categorized",
        "general", "obc", "sc", "st", "urban", "rural", "semi urban", "metro",
        # Gujarati.
        "પુરુષ", "સ્ત્રી", "મહિલા", "અન્ય", "હા", "ના", "શ્રી", "શ્રીમતી", "કુમારી",
        "પરિણીત", "અપરિણીત", "બચત", "ચાલુ", "નિવાસી", "બિન નિવાસી",
        # Hindi.
        "पुरुष", "महिला", "स्त्री", "अन्य", "हाँ", "हां", "नहीं", "श्री", "श्रीमती",
        "कुमारी", "विवाहित", "अविवाहित", "बचत", "चालू", "निवासी", "अनिवासी",
    }
)
# A code printed before a caption: "O-Others", "IN-Indian".
_CODE_PREFIX_RE = re.compile(r"^[A-Za-z]{1,2}\s*-\s*(.+)$")

# --- Types -------------------------------------------------------------------

_TEXT = FieldType.TEXT.value
_NAME = FieldType.NAME.value

# The first matching row wins, so the order matters: PAN ("permanent account
# number") before the account row, "amount in words" before the amount row,
# and "bank name" before the person-name row.
# Each row: type, a regex on the lower-case label, whole words to look for.
# Short Indic words are matched as whole words; ``\b`` does not work inside
# Devanagari or Gujarati text, where vowel signs are not word characters.
_TYPE_ROWS: tuple[tuple[str, re.Pattern[str] | None, frozenset[str]], ...] = (
    (
        FieldType.AADHAAR.value,
        re.compile(r"aadhaa?r|\badhar\b|\buid\b|આધાર|आधार"),
        frozenset(),
    ),
    (
        FieldType.PAN.value,
        re.compile(r"\bpan\b|permanent account|પાન\s*કાર્ડ|पैन\s*कार्ड"),
        frozenset({"પાન", "पैन"}),
    ),
    (
        FieldType.IFSC.value,
        re.compile(r"\bifsc?\b|આઈએફએસ|આઇએફએસ|आईएफएस|आईएफ़एस"),
        frozenset(),
    ),
    (_TEXT, re.compile(r"\bin\s+words\b|શબ્દોમાં|शब्दों"), frozenset()),
    (
        FieldType.MOBILE_IN.value,
        re.compile(r"mobile|\bmob\b|\bphone\b|\bcell\b|મોબાઇલ|મોબાઈલ|मोबाइल|मोबाईल"),
        frozenset(),
    ),
    (
        FieldType.PINCODE.value,
        re.compile(
            r"pin\s*code|\bpin\b|postal code|\bzip\b"
            r"|પિન\s*કોડ|પીન\s*કોડ|पिन\s*कोड"
        ),
        frozenset({"પિન", "પીન", "पिन"}),
    ),
    (
        FieldType.DATE.value,
        re.compile(
            r"date of birth|\bdob\b|\bd\.o\.b|birth date|\bdate\b"
            r"|જન્મ\s*તારીખ|તારીખ|जन्म\s*तिथि|तिथि|दिनांक|तारीख"
        ),
        frozenset(),
    ),
    (
        _TEXT,
        re.compile(
            r"\b(?:account|a/c|acct)\b.*\b(?:no|number|num|type)\b"
            r"|\b(?:bank|branch|company|employer|firm|village|city|town|district"
            r"|state|country|scheme|document)\b.*\bname\b"
            r"|\bname\s+of\s+(?:the\s+)?(?:bank|branch|company|employer|firm"
            r"|village|city|town|district|state|country|scheme|document)\b"
            r"|\be-?mail\b|\baddress\b|\bplace\b|\bcity\b|\btown\b|\bvillage\b"
            r"|\bdistrict\b|\bstate\b|\bcountry\b|\btaluka\b|\boccupation\b"
            r"|\bnationality\b|સરનામું|ગામ|જિલ્લો|ખાતા\s*નંબર|पता|गांव|गाँव|जिला|खाता\s*संख्या"
        ),
        frozenset(),
    ),
    (
        FieldType.INR_AMOUNT.value,
        re.compile(r"amount|deposit|income|\brs\b|rupees|રકમ|રૂપિયા|राशि|रकम|रुपये"),
        frozenset(),
    ),
    (_NAME, re.compile(r"\bname\b"), frozenset({"નામ", "नाम"})),
)

# The number of character cells says what goes in them when the label does not.
CELL_HINTS: dict[int, str] = {
    12: FieldType.AADHAAR.value,
    10: FieldType.MOBILE_IN.value,
    6: FieldType.PINCODE.value,
    11: FieldType.IFSC.value,
    8: FieldType.DATE.value,
}

_TOKEN_SPLIT_RE = re.compile(r"[\s/\\,.():;\-–—*_'\"`|\[\]]+")
# Two dependent vowel signs in a row, Devanagari or Gujarati.
_DOUBLE_MATRA_RE = re.compile(r"[ा-ौ]{2}|[ા-ૌ]{2}")


# --- Pure helpers ------------------------------------------------------------


def _clean(label: str) -> str:
    """One spelling for one label: composed characters, plain quotes, single spaces."""
    text = unicodedata.normalize("NFC", label).replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", text).strip()


def _without_brackets(text: str) -> str:
    """Drop "(...)" hints, so "(if any)" does not make a label an instruction."""
    return re.sub(r"\s+", " ", _PARENS_RE.sub(" ", text)).strip()


def is_secret_label(label: str) -> bool:
    """Return true when the label asks for a secret no form may collect by voice.

    A scammer's "form" asks for an OTP, a card number or an ATM PIN. The agent
    must refuse those whatever else the form looks like.
    """
    text = _clean(label)
    if _SECRET_RE.search(text):
        return True
    if _CARD_NUMBER_RE.search(text) and not _ID_CARD_RE.search(text):
        return True
    return bool(
        _PIN_RE.search(text)
        and not _PINCODE_RE.search(text)
        and _PIN_CONTEXT_RE.search(text)
    )


def is_office_label(label: str) -> bool:
    """Return true when the bank, not the citizen, fills this box."""
    return _OFFICE_RE.search(_clean(label)) is not None


def skip_reason_for(label: str) -> str | None:
    """Return why a box with this label is never asked, or None.

    The secret rule comes first: "OTP verified by officer" is still a secret.
    """
    if is_secret_label(label):
        return SKIP_SECRET
    if is_office_label(label):
        return SKIP_OFFICE
    if ingest.is_signature_label(label) or _SIGNATURE_EXTRA_RE.search(_clean(label)):
        return SKIP_SIGNATURE
    return None


def better_type(label: str, cells: int | None = None) -> tuple[str, bool]:
    """Guess the field type from a gu/hi/en label, then from the cell count.

    Return the type and a flag. The flag is true when a keyword or the cell
    count decided; false means the type fell back to plain text.
    """
    text = _clean(label).lower()
    tokens = {t for t in _TOKEN_SPLIT_RE.split(text) if t}
    for type_name, pattern, words in _TYPE_ROWS:
        if (pattern is not None and pattern.search(text)) or (words & tokens):
            return type_name, True
    hint = CELL_HINTS.get(cells) if cells else None
    if hint is not None:
        return hint, True
    return _TEXT, False


def is_option_caption(label: str) -> bool:
    """Return true when the label is the caption of a tick box ("Male", "Yes").

    Asking "Male?" as a text question makes no sense; the label that owns the
    group ("Gender") is the question.
    """
    text = _clean(label)
    coded = _CODE_PREFIX_RE.match(text)
    if coded and _option_key(coded.group(1)) in OPTION_CAPTIONS:
        return True
    parts = [_option_key(p) for p in text.split("/")]
    parts = [p for p in parts if p]
    return bool(parts) and all(p in OPTION_CAPTIONS for p in parts)


def _option_key(text: str) -> str:
    key = text.lower().replace(".", "").replace("-", " ")
    return re.sub(r"\s+", " ", key).strip()


def is_garbled_indic(label: str) -> bool:
    """Return true when Devanagari or Gujarati text cannot be real words.

    Old bank PDFs use fonts that map glyphs to the wrong characters. The text
    layer then has a vowel sign at the start of a word, or two vowel signs in
    a row. No real word has either, and such a label cannot be read aloud.
    """
    text = _clean(label)
    if _DOUBLE_MATRA_RE.search(text):
        return True
    return any(
        unicodedata.category(token[0]) in ("Mn", "Mc")
        for token in _TOKEN_SPLIT_RE.split(text)
        if token
    )


def _is_line_from_text(field: ProposedField) -> bool:
    """True for the one kind of box that can be a false find: free space next to text.

    Character cells and AcroForm fields are drawn by the form itself.
    """
    return field.strategy == "text" and field.placement.get("type") == "line"


def looks_like_option(field: ProposedField) -> bool:
    """Return true when a weakly found line is really a tick-box caption."""
    return (
        _is_line_from_text(field)
        and field.confidence <= ingest.CONFIDENCE_LINE
        and is_option_caption(field.label)
    )


def looks_like_heading(field: ProposedField) -> bool:
    """Return true when a line "field" is a heading or an instruction.

    Strong signs (an instruction verb, a cut-off sentence, a bank title) hold
    even next to a drawn line. Weak signs (all capitals, a long phrase) only
    count when no line was drawn, because an underline is real evidence of a box.
    """
    if not _is_line_from_text(field):
        return False
    label = _clean(field.label)
    if label.count("(") != label.count(")"):
        return True  # A piece of a wrapped sentence.
    core = _without_brackets(label)
    if not core or not core[0].isalnum():
        return True
    if _INSTRUCTION_RE.search(core):
        return True
    words = core.split()
    if _BANK_OF_RE.search(core) and not re.search(r"\bname\b", core, _FLAGS):
        return True
    if len(words) >= 3 and _BANK_END_RE.search(core) and not _BANK_FIELD_RE.search(core):
        return True
    if field.confidence >= ingest.CONFIDENCE_UNDERLINE:
        return False
    if len(words) > MAX_FIELD_WORDS or _SECTION_RE.search(core):
        return True
    if better_type(label)[1]:
        return False
    if _STATEMENT_RE.search(core):
        return True
    alpha_words = [w for w in words if any(ch.isalpha() for ch in w)]
    if len(alpha_words) >= 2 and core.isupper():
        return True
    return len(words) >= 3 and core[0].islower()


def _cells_of(field: ProposedField) -> int | None:
    """The number of character cells of a box, or None for a free line."""
    if field.placement.get("type") == "comb":
        cells = field.placement.get("cells")
        return int(cells) if cells else None
    if field.comb and field.max_chars:
        return field.max_chars
    return None


def _render_with_type(render: dict[str, Any], type_name: str, cells: int | None) -> dict[str, Any]:
    """Keep the render hints in step with the type, as ``ingest._render_for`` does."""
    out = dict(render)
    if type_name in ingest.UPPER_TYPES:
        out["case"] = "upper"
    elif out.get("case") == "upper":
        del out["case"]
    if type_name == FieldType.DATE.value and cells == 8:
        out["format"] = "DDMMYYYY"
    elif out.get("format") == "DDMMYYYY":
        del out["format"]
    return out


def _curate_field(field: ProposedField) -> ProposedField:
    """Return the curated copy of one field."""
    reason = field.skip_reason
    if reason is None:
        reason = skip_reason_for(field.label)
    if reason is None and looks_like_option(field):
        reason = SKIP_OPTION
    if reason is None and looks_like_heading(field):
        reason = SKIP_HEADING
    if reason is None and _is_line_from_text(field) and is_garbled_indic(field.label):
        reason = SKIP_UNREADABLE

    update: dict[str, Any] = {"skip_reason": reason}
    if reason == SKIP_SIGNATURE:
        # An area that stays empty by design has no type.
        update["type_guess"] = None
        update["type_matched"] = False
    elif field.type_guess is not None and field.type_guess not in _FIXED_TYPES:
        cells = _cells_of(field)
        type_name, matched = better_type(field.label, cells)
        if type_name in _ALLOWED_TYPES:
            update["type_guess"] = type_name
            update["type_matched"] = matched
            update["render"] = _render_with_type(field.render, type_name, cells)

    # The gate. A box someone turned off stays off: ``field.ask`` is kept when
    # nothing forbids the question, and it is never switched on here.
    if reason is not None or field.confidence < ingest.ASK_THRESHOLD:
        update["ask"] = False
    else:
        update["ask"] = field.ask
    return field.model_copy(update=update, deep=True)


def curate(proposal: Proposal) -> Proposal:
    """Return a curated copy of the proposal. The input is not changed.

    The order of the fields is kept: the scanner already emits page order,
    then top to bottom, left to right. Running it twice changes nothing more.
    """
    fields = [_curate_field(f) for f in proposal.fields]
    out = proposal.model_copy(deep=True, update={"fields": fields})
    # Counts only: a label can carry a person's name on a half-filled form.
    log.info(
        "Curated proposal: %d field(s), %d to ask, %d skipped with a reason.",
        len(fields),
        sum(1 for f in fields if f.ask),
        sum(1 for f in fields if f.skip_reason is not None),
    )
    return out
