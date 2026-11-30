<div align="center">

# બોલો સેવા · Bolo Seva

### You speak. We fill the bank's form.

A Gujarati-first voice agent that fills **real bank forms** and hands back a
print-ready PDF. You sign it. You submit it. **We never touch your money.**

`one command` · `zero API keys` · `3 real bank forms` · `works offline`

<img src="docs/images/app-home.png" alt="Bolo Seva home screen, in Gujarati" width="820">

</div>

---

## The problem

A Bank of Baroda account opening form runs **20 pages**. Labels in English.
Names in character boxes, one letter to a box, block capitals only.

Someone who speaks Gujarati but cannot read English capitals cannot fill it
alone. So they pay an agent ₹100–200, or lose a day's wage queueing, or hand
their Aadhaar number to a stranger to write for them. **One wrong box means
rejection**, and rejection means another trip.

It is not only about opening an account. The RBI has told banks to *urgently*
reduce frozen accounts caused by pending KYC updation — and the form behind
those frozen accounts is the CKYC declaration, which this project already maps.

---

## Run it

Needs only Docker. No API keys, no `.env` file, no database setup, no seed step.

```bash
git clone https://github.com/mkaria2013/bolo-seva.git
cd bolo-seva
docker compose up --build
```

Then open **<http://localhost:8080>**

> If the build fails while pulling a base image, that is a Docker Hub hiccup —
> run the command again.

---

## It works with no keys at all

| | Works with **zero keys** | Needs a key |
|---|---|---|
| **Conversation** | Typing in Gujarati, Hindi or English | — |
| **Voice** | The browser's own speech engine (Chrome) | Sarvam or OpenAI, for better accuracy |
| **Understanding** | Rule-based parsers per field type | OpenAI or Sarvam, for free-form speech |
| **The form** | Bundled, SHA-256-verified official PDFs | Live fetch from the bank's own URL |
| **Bank facts** | Dated JSON packs | — |
| **The filled PDF** | Built locally, no network | — |
| **Delivery** | Download in the browser | WhatsApp / email |

Anything that needs a key shows **"key not set"** in the Setup status panel and
the app carries on. The entire demo path — speak, fill, download — has **no key
dependency**.

---

## Proof it works

Not a mock-up. These came out of the running application.

<table>
<tr>
<td width="50%" valign="top">

**The filled form**

The bank's own PDF, one character to a cell, signature box deliberately empty.

<img src="docs/images/filled-form.png" alt="A filled Bank of Baroda account opening form" width="100%">

</td>
<td width="50%" valign="top">

**The summary sheet**

Page 1 of the download is ours: every value in plain words, where to sign, and
what the account costs.

<img src="docs/images/summary-sheet.png" alt="The Bolo Seva pre-fill summary sheet" width="100%">

</td>
</tr>
</table>

### Verified end to end

From a **clean clone with no `.env` file**, on the judges' exact path:

```
✓ docker compose up --build       both containers report healthy
✓ http://localhost:8080           HTTP 200, <title>Bolo Seva</title>
✓ /api/status                     keyless: true · 4 form packs · 0 pack errors
✓ full Gujarati conversation      greeting → bank → fields → read-back → "હા"
✓ POST /api/sessions/{id}/render  200 application/pdf, a real %PDF download
```

A real transcript from that run:

```
agent   કઈ બેંકનું ફોર્મ ભરવું છે?              Which bank's form shall we fill?
user    બેંક ઓફ બરોડા                           Bank of Baroda
agent   જન્મ તારીખ કહો.                         Tell me your date of birth.
user    ૧૭ એપ્રિલ ૧૯૯૧                          17 April 1991
agent   એક એક અંક: ૯ ૮ ૭ ૬ ૫ ૪ ૩ ૨ ૧ ૦. બરાબર?   One by one: 9 8 7 6 5 4 3 2 1 0. Correct?
```

**627 tests pass** — 563 backend (1 skipped), 64 in the browser.

---

## How it works

```
  You speak  →  It picks the form  →  It explains the account  →  It asks only
  (Gujarati)    (the bank's own       (interest, balance, card     what matters
                 official PDF)         fees — each with its date)   (22 of 47 boxes)

            →  It checks in code  →  It reads back  →  You say "હા"  →  PDF out
               (Verhoeff, PAN,        section by        logged with      (+ summary
                IFSC, font width)     section           the transcript)   sheet)
```

**The rule that makes it trustworthy:** a deterministic state machine chooses
the next question. The language model never does — and a test proves the field
order does not change when the model is switched on.

---

## What is inside

### Form packs

Each pack holds the bank's PDF **unmodified**, plus a reviewed field map, the
services that use it, and its rules. Every pack records its source URL and
SHA-256.

| Pack | Form | Pages | Fields mapped | Services |
|---|---|---|---|---|
| `bob_aof_individual` | Account Opening Form for Individuals | 20 | 46 | savings, minor + guardian |
| `bob_neft_rtgs_slip` | NEFT / RTGS paying slip (Form 404) | 2 | 16 | transfer |
| `bob_ckyc_declaration` | CKYC supplementary declaration | 6 | 6 | KYC declaration |
| `mock_demo_form` | Specimen, generated by us | 1 | 7 | demo |

Three are real Bank of Baroda documents. The fourth is our own specimen, used by
the tests.

### Product packs

Interest, minimum balance and debit-card fees for SBI products. **Every figure
carries a source URL, an as-of date and a confidence tag.** The model may
rephrase a fact; it may never produce a number. A fact we do not have makes the
agent say it does not know.

### The under-18 case

A minor cannot operate an account — a guardian must. The guardian section sits
elsewhere on the form and is not marked optional, so it is commonly missed.
The moment a date of birth under 18 is confirmed, the plan changes
mid-conversation: the service switches, the guardian's details become required,
and what a minor cannot have is not offered. The rule lives in a JSON file:

```json
"minor": {
  "trigger": "age(dob) < 18",
  "effects": ["switch_service:savings_minor_guardian", "require:guardian_*"]
}
```

---

## What it refuses to do

| Never | Always |
|---|---|
| Log in to a bank | Signature, thumb and photo boxes left empty |
| Ask for or enter an OTP | An explicit spoken yes before anything prints |
| Submit to any bank system | Aadhaar masked everywhere but its own box |
| Move or hold money | Document photos deleted the moment they are read |
| Sign on the citizen's behalf | Every stated figure with its date and source |
| Give advice or rank products | Every field map unverified until a human checks it |

The bank's own pages are never restyled, re-branded or watermarked. We add a
text layer and nothing else.

Full list: **[docs/design-rules.md](docs/design-rules.md)**.

---

## Project layout

```
backend/
  app/
    agent/         the deterministic state machine, intents, extraction
    forms/         field maps, the PDF filler, preflight checks, the cover sheet
    form_packs/    one directory per form: PDF + fieldmap + services + rules
    products/      bank product facts, with dates and sources
    language/      Gujarati/Hindi/English parsers, transliteration, detection
    validators/    Aadhaar (Verhoeff), PAN, IFSC, mobile, PIN, dates
    providers/     speech chains: Sarvam → OpenAI → browser
    api/  ws/      REST endpoints and the voice WebSocket
  scripts/
    ingest_form.py scans a bank PDF and proposes a field map
    make_pack.py   curates a proposal into a form pack
frontend/src/      React + Vite + Tailwind, mobile-first, Gujarati fonts
nginx/             serves the built app on :8080 and proxies /api and /ws
docs/              the pitch deck and the design rules
```

---

## Development

```bash
# backend
cd backend && pip install -r requirements.txt && pytest

# frontend
cd frontend && npm install && npm run typecheck && npm test && npm run build

# run the frontend against a local backend instead of nginx
BOLO_API=http://127.0.0.1:8000 npm run dev
```

### Adding a bank form

This is the whole cost of supporting a new bank — no new code:

```bash
python scripts/ingest_form.py some-bank-form.pdf --out proposal.json
python scripts/make_pack.py <pack_id> proposal.json some-bank-form.pdf
```

The ingester finds label anchors and measures character-cell pitch; a human then
curates which fields the service needs. Placements are anchored to the label
text rather than to raw coordinates, so a re-issued PDF does not silently break
the map.

---

## Status and honest limitations

**Works today:** Gujarati voice and typing · three real bank forms · bank product
facts with their dates · service-aware filling · validation in code ·
digit-by-digit confirmation · read-back and a spoken yes · a downloadable filled
PDF with a summary sheet · one command, no keys.

**Not yet proved, and we would rather say so:**

- **Field maps are unverified** against a printed branch copy. Every field ships
  `"verified": false` and the summary sheet warns the user.
- **Gujarati speech recognition** with local accents, code-mixing and background
  noise is untested on our own data. The typed path works regardless.
- **Some bank forms are image-only scans** with no text layer. Those need OCR
  before they can be mapped; we found one and said so rather than faking it.
- **Branch acceptance** of a printed pre-fill is not yet validated at scale.

---

## Documents

- **[Pitch deck (PDF)](docs/pitch-deck.pdf)** — 30 pages. [Text version](docs/pitch-deck.md).
- **[Design rules](docs/design-rules.md)** — what the code is built to, and why.

---

## Licence and attribution

All code written by the team during the hackathon. Bank forms under
`backend/app/form_packs/` are the banks' own public documents, unmodified, with
their source URL and download date recorded in each pack's `source.json`. The
bundled Lohit fonts are redistributed under their OFL / GPL+FE licence.

**Bolo Seva is not affiliated with any bank.** Submission and KYC happen at the
branch, by you.
