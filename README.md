<div align="center">

[![CI](https://github.com/mkaria2013/bolo-seva/actions/workflows/ci.yml/badge.svg)](https://github.com/mkaria2013/bolo-seva/actions/workflows/ci.yml)

# બોલો સેવા · Bolo Seva

### You speak. We fill the bank's form.

A Gujarati-first voice agent that fills **real bank forms** and hands back a
print-ready PDF. You sign it. You submit it. **We never touch your money.**

`one command` · `zero API keys` · `6 real forms` · `any PDF form` · `no cloud account`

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
| **Voice** | The browser's own speech engine (Chrome), or [a small model of our own](#a-voice-of-our-own) | Sarvam or OpenAI, for better accuracy |
| **Understanding** | Rule-based parsers per field type | OpenAI or Sarvam, for free-form speech |
| **The form** | Bundled, SHA-256-verified official PDFs | Live fetch from the bank's own URL |
| **Bank facts** | Dated JSON packs | — |
| **The filled PDF** | Built locally, no network | — |
| **Any other form** | Upload a PDF with a text layer or fillable fields, or take a photo of the paper form (read on this machine by Tesseract) | A scanned PDF with no text (not built yet) |
| **Branch Verify QR** | Signed with a public demo key; the page says so | Your own signing key |
| **Delivery** | Download in the browser | WhatsApp (Meta or Evolution) or email (SMTP), password-protected |
| **WhatsApp chat** | — | A WhatsApp number: the whole conversation runs inside a chat |

Anything that needs a key shows **"key not set"** in the Setup status panel and
the app carries on. The entire demo path — speak, fill, download — has **no key
dependency**.

**Where the voice goes.** With no key and nothing installed, speech runs
through the browser's own engine, so the audio goes wherever that browser sends
it (Chrome sends it to Google) and never to a server we run. [A voice of our
own](#a-voice-of-our-own) keeps it off both. The filled PDF is built on your
machine either way. For Sarvam-quality Gujarati without a key of your own, set
`HOSTED_SPEECH_URL=on` to borrow the public Bolo Seva server; that is off until
you ask for it, and when it is on the agent says so, in the customer's own
language, in the consent question it will not move past without a spoken yes.

### A voice of our own

Without a key the agent speaks through the browser's engine, which reads
Gujarati poorly and sends the text to whoever made the browser. A 22.5M-parameter
model fixes both, and there are two ways to use it — install them together and
they work together.

**Bake the fixed lines.** Most of what the agent says holds no customer data:
the greeting, the consent question, and the question for every box of every
form. Those can be spoken once, before the first customer arrives, and read off
the disk afterwards.

```bash
cd backend
python -m pip install -r requirements-voice.txt
python -I scripts/prebake_voice.py --dry-run      # how many lines, how many MB
python -I scripts/prebake_voice.py --language gu-IN
```

That writes `backend/voice_cache/`, which the `prebaked` provider serves with
no key and no network. Gujarati is 233 lines and about 35 MB; add
`--language hi-IN --language mr-IN --language en-IN` for the rest, at roughly
40 MB each.

**Or speak anything.** A read-back holds a name and a mobile number, so it can
never be baked. The `local` provider loads the same model into the server and
says those sentences as they come, at about 11× real time: 0.07 s for *one
moment*, 0.15 s for a name, 1.1 s for the longest thing the agent ever says, an
Aadhaar number read out digit by digit. All of it inside the 1.5 s the voice
loop waits before it plays a filler. The model is loaded while the server
starts, so no turn pays the second that costs.

```bash
cd backend
python -I scripts/prebake_voice.py --fetch-model --no-bake --language gu-IN
```

That unpacks `backend/voice_model/gu-IN/` (96 MB). `onnxruntime` and `numpy`
stay installed for this one; nothing else changes, and no audio is written
down — the bytes go from the model to the browser and are gone.

Neither is required. With nothing baked and no model unpacked, both providers
support no language and the router steps over them, exactly as before they
existed. In Docker each is one build arg:

```bash
docker compose build --build-arg PREBAKE_VOICE="gu-IN" --build-arg WITH_LOCAL_VOICE="gu-IN" backend
```

Keep `prebaked` and `local` **below** the keyed providers in `TTS_CHAIN`, where
they are by default. Above them they would read the prompts in one voice while
Sarvam speaks the read-backs in another, and the voice would change
mid-conversation. The two share a voice with each other, so the order between
them only decides which does the work.

The voice is [indic-tiny-tts-gujarati](https://huggingface.co/sulabhkatiyar/indic-tiny-tts-gujarati)
and its siblings — 22.5M parameters, CC-BY-4.0, CPU only, about 7× faster than
real time on one x86 core — trained on AI4Bharat's Rasa recordings (CC-BY-4.0).
Both licences ask for credit, so keep this paragraph in anything you ship.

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

**2,454 tests pass** — 2,202 backend, 252 in the browser.

The clean-clone run above was made before the newer features below (upload,
Branch Verify, the scam guard, the shorter conversation). Those are covered by
the automated tests; they have not yet had the same clean-clone, hands-on pass.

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

### A short conversation, with the same checks

Most of the people this is for have never filled a form alone. Every extra
question is a place to give up, so the agent asks as little as it safely can.

- **A yes only where a mistake costs something.** A name, a mobile number, an
  Aadhaar number, a PAN, an IFSC code, an account number and an amount are read
  back and wait for a spoken yes. A date, a PIN code, a choice and a line of
  address are written at once and echoed with the next question; saying "ના"
  takes the box back, and "ના, 18 એપ્રિલ" replaces it.
- **Never without a yes:** a value the model rewrote, a value with a warning,
  or a value that changes the form (a date of birth under 18 brings in the
  guardian section).
- **Today's date is never asked.** A plain "Date" box is filled with the
  current day. A date of birth is still asked.
- **The read-back comes in small parts**, at most five boxes each, with a yes
  for each. A correction re-reads its own part, not the whole form.
- **Answers are checked against each other** as they are given: a PIN code
  against the state, an IFSC code against the bank's name, the two account
  numbers of a transfer, a date of birth against the kind of account. A likely
  slip is said once and the customer decides; something that cannot be right
  is asked again at once.
- **The PIN code says the town and the state.** The PIN code is asked first;
  the city and state are then offered from the postal directory ("From the PIN
  code: ANAND, GUJARAT. Is that right?") and one yes fills them. Where the
  directory is not sure, the box is asked as usual.
- **Two answers in one sentence are both used.** "12 ગાંધી રોડ, આણંદ 388001"
  fills the address and the PIN code. Only values with an unmistakable shape
  (a mobile number, a PIN code, a PAN, an IFSC code) and only for the next two
  boxes; each is still confirmed.
- **Nobody is stuck on one box.** "પછી" moves a box to the end. Still no
  answer the second time: it stays empty, the form prints, and the summary
  sheet says to write it by hand at the bank. After three failed tries the
  agent says how to do this.
- **A correction can carry the new value.** "ના, મારો મોબાઇલ નંબર 9876543211
  છે" is read back at once, not answered with "say the number".
- **Before the final yes** the agent says how many checks the form passed.
  After it, the agent says what to carry to the bank.

`CONFIRM_MODE=all_explicit` brings back a spoken yes for every single box.

Whole conversations are kept as data in `backend/tests/conversations/` and
replayed against the engine on every test run: a change that alters what a
customer hears, or what is printed, fails a test. On the 21-box account form
the lighter confirmation takes 34 customer turns where a yes for every box
takes 40.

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
| `bob_pmjjby_consent` | PMJJBY life insurance, consent-cum-declaration | 7 | 30 | enrolment |
| `bob_pmsby_consent` | PMSBY accident insurance, consent-cum-declaration | 7 | 33 | enrolment |
| `pfrda_apy_registration` | Atal Pension Yojana subscriber registration | 4 | 22 | registration |
| `mock_demo_form` | Specimen, generated by us | 1 | 7 | demo |

Five are Bank of Baroda's own documents, one is the pension regulator's APY
form (used by every bank), and the last is our own specimen, used by the tests.

**Scheme forms say who may join, and stop when someone may not.** Before a
scheme form is filled the agent says the premium, the cover and the age limits,
each from a dated official source. A date of birth outside the limits (or, for
APY, an income-tax payer) ends the form with the reason: no PDF is made, and
the customer can correct the answer or choose another form. The limits live in
the pack's `rules.json` with their source, never in code.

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

### Fill any form

Open **/upload** and give it a PDF the application has never seen. It removes
scripts and attachments from the file, finds the boxes (fillable fields, labels
with character cells, labels with a writing line), and starts the same
conversation on it.

- A file that is byte for byte one of the bundled forms switches to the
  reviewed pack by itself.
- Signature, photo and "for bank use" boxes are left empty. A box that asks
  for an OTP, a PIN, a CVV or a password is never asked and never filled.
- A helper can open a review screen, see every box on the page, and turn a box
  on or off or fix its label. It is optional: "Start filling" skips it.
- An uploaded form is marked **auto-mapped** on the screen, on the summary
  sheet and in the Verify QR. It is never called verified.
- The upload lives in memory for 12 hours and is never written to disk.

### The bank can verify every box

The last page of every download is a **Branch Verify** page with a signed QR.

- Any phone camera opens `/verify`, which shows "Genuine" or "Not valid" and
  every value that was printed. A box changed with a pen no longer matches.
- The check runs in the browser with the public key alone (Ed25519). The code
  is never sent to a server.
- The QR holds what is already on the paper, with Aadhaar and PAN masked.
- With no `VERIFY_SIGNING_KEY`, a fixed public demo key signs and the page
  says so: it catches a changed box, it does not prove who printed the sheet.

The same page prints what was checked before printing and a consent receipt:
when the customer agreed, what the answers were used for, how long they are
kept (12 hours at most, or until the helper starts the next customer).

### Sending the form, and filling it in a WhatsApp chat

With a channel set up, the form can leave by WhatsApp or email as well as by
download.

- **Protected.** A file that leaves the device is encrypted (AES-256). The
  password is the customer's date of birth as eight digits, or else the last
  six digits of the number it goes to. The message says which rule applies and
  never carries the password. No password possible: nothing is sent.
- **Asked, read back, then sent.** After the final yes the agent offers the
  customer's own number by its last four digits. Any other number or address
  is read back digit by digit before it is used. On the desk the same steps
  are buttons.
- **In a chat.** A customer can write or send voice notes to the WhatsApp
  number, and the same conversation runs there; the form arrives in the same
  chat. `DELETE` erases their details. The number is stored only as a hash.
  Voice notes need ffmpeg in the image (`--build-arg WITH_FFMPEG=1`); without
  it the bot asks for typed answers.
- **Shut by default.** Each webhook refuses every call until its secret is set
  (`META_WA_APP_SECRET`, `EVOLUTION_WEBHOOK_SECRET`). Speech, document and send
  endpoints are rate-limited, and the voice socket accepts only our own pages.

With no channel set up, none of this shows: the conversation ends at the
download, exactly as before.

### Counted, not claimed

`GET /api/stats` and a strip on the home and admin pages show what this
installation has counted: forms finished, the usual minutes for a form, the
share filled by voice alone, scam warnings given. Each count is a row with no
session id, no name and no answer, so it stays when the session is deleted.
Nothing is shown until a real form has been finished; the demo seed is not
counted. The same endpoint lists the boxes customers stumble on most (asked,
not understood, rejected at the read-back), by form and box only.

### More ways to reach it

- **By phone, for people without a smartphone.** A caller is asked the same
  questions by voice and types numbers on the keypad; a missed call is called
  back. The form goes to their WhatsApp. Needs a telephony account
  (`TELEPHONY_PROVIDER`): [docs/phone-setup.md](docs/phone-setup.md) has the steps. See
  the limitations below.
- **Installed on a phone or a shared computer.** The site installs as an app
  and opens without a network (answers still need the server).
  `/desk?kiosk=1` is for a shared computer at a service centre: a large
  microphone, and after a form is done it clears itself for the next person.
- **Bigger text and a slower voice** from the desk's menu, or `?a11y=1`.
- **The QR on an Aadhaar card** can be scanned to offer the name, date of birth
  and address exactly as the card spells them. Each is still read out and
  confirmed. The Aadhaar number is never taken from it.
- **Form Studio** (admin page): a curator reviews an uploaded form and saves it
  as a pack on disk. Refused in production without `STUDIO_TOKEN`. Every box
  stays unverified.
- **Marathi** is built as a fourth language: the spoken sentences, the answer
  parsers, the savings form's labels and the screens. Like Hindi it is hidden
  from the language switch until a native speaker has reviewed the wording; add
  `"mr"` to `VISIBLE_LANGS` in `frontend/src/i18n/index.tsx` to show it.

Set `PUBLIC_BASE_URL` to an address a phone can reach. The QR link is built
from it, and the default `http://localhost:8080` opens only on the same machine.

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
| Say an Aadhaar number aloud in full | Aadhaar confirmed by its last four digits only |
| Keep an OTP that was read out | A warning and the 1930 helpline when an OTP, a PIN or a password is mentioned |

The bank's own pages are never restyled, re-branded or watermarked. We add a
text layer and nothing else.

Full list: **[docs/design-rules.md](docs/design-rules.md)**.

---

## Project layout

```
backend/
  app/
    agent/         the deterministic state machine, intents, extraction,
                   the scam guard, confirmation by risk and the read-back parts
    forms/         field maps, the PDF filler, preflight checks, the cover sheet,
                   the form scanner, uploaded-form packs, the Verify QR
    form_packs/    one directory per form: PDF + fieldmap + services + rules
    products/      bank product facts, with dates and sources
    language/      Gujarati/Hindi/English parsers, transliteration, detection
    validators/    Aadhaar (Verhoeff), PAN, IFSC, mobile, PIN, dates
    providers/     speech chains: Sarvam → OpenAI → baked audio → local model → browser
    api/  ws/      REST endpoints and the voice WebSocket
    demo_seed.py   makes one finished form as a fallback for a live demo
  scripts/
    ingest_form.py scans a bank PDF and proposes a field map
    make_pack.py   curates a proposal into a form pack
    prebake_voice.py bakes the fixed lines and fetches the local voice model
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

### Settings

Everything runs with none of these set.

| Variable | Default | What it does |
|---|---|---|
| `PUBLIC_BASE_URL` | `http://localhost:8080` | The address in the Verify QR link. Set it to one a phone can reach. |
| `VERIFY_SIGNING_KEY` | empty (public demo key) | Base64 Ed25519 private key that signs the Verify QR. Make one with `python -c "from app.forms.verify_qr import new_key_b64; print(new_key_b64())"`. |
| `CONFIRM_MODE` | `tiered` | `all_explicit` asks for a spoken yes on every box. |
| `WHATSAPP_PROVIDER`, `EMAIL_PROVIDER` | `mock` (nothing is sent) | Sending the form and the WhatsApp chat. See [docs/whatsapp-setup.md](docs/whatsapp-setup.md) and [docs/email-setup.md](docs/email-setup.md). |
| `TELEPHONY_PROVIDER` | `mock` (no phone line) | `exotel` for the phone line; needs `TELEPHONY_WEBHOOK_SECRET`, the Exotel settings, and a server-side speech provider (a Sarvam or OpenAI key, or `HOSTED_SPEECH_URL=on`). |
| `STUDIO_TOKEN` | empty | Lets Form Studio save a pack when `APP_ENV` is not a development name. |
| `AADHAAR_QR_CERT_PATH` | empty | A certificate to check the signature of an Aadhaar QR. Without it every QR is "not verified". |
| `ALLOWED_ORIGINS` | empty | Other addresses whose pages may open the voice socket. |
| `TTS_PREBAKE_DIR` | `backend/voice_cache` | Where [the baked voice](#a-voice-of-our-own) is read from. An empty or missing directory switches it off. |
| `TTS_LOCAL_MODEL_DIR` | `backend/voice_model` | Where [the local model](#a-voice-of-our-own) is read from, one directory per language. No model there switches it off. |
| `TTS_LOCAL_VOICE` | `female` | The local model's voice: `female` or `male`. |

The speech and model keys, and every other setting, are listed in `.env.example`.

Lookup data in `backend/app/data/` is built once with
`python scripts/build_lookups.py pincodes <csv>` (India Post's directory from
data.gov.in) and `... ifsc <directory of the RBI's .xlsx files>`. Each output
records its source, the file's SHA-256 and the build date.

### For a live demo

```bash
# Straight to the bank's savings form: no bank or service question.
http://localhost:8080/desk?demo=1        # three quick taps on the logo start a fresh customer

# One finished, confirmed form with an invented customer, as a fallback.
docker compose exec backend python -m app.demo_seed --out /tmp/demo.pdf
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

**Works today:** Gujarati voice and typing · six real forms · bank product
facts with their dates · service-aware filling · validation in code ·
digit-by-digit confirmation · read-back and a spoken yes · a downloadable filled
PDF with a summary sheet · one command, no keys · upload of any PDF form · a
signed Branch Verify QR · a scam guard · a shorter conversation.

**Not yet proved, and we would rather say so:**

- **Field maps are unverified** against a printed branch copy. Every field ships
  `"verified": false` and the summary sheet warns the user.
- **Gujarati speech recognition** with local accents, code-mixing and background
  noise is untested on our own data. The typed path works regardless.
- **Some forms carry no text layer we can trust**: an image-only scan, a form
  whose labels are drawn as outlines rather than written as words, or a Gujarati
  or Hindi form typed in a pre-Unicode font, which carries words that come out
  as the wrong letters. The last is the common case in state and municipal
  forms, and it breaks in two ways: an Ahmedabad housing affidavit reads back as
  `Ɇું સહ કરનાર` where it says `હું સહી કરનાર`, and an Ahmedabad
  right-to-information page reads back as `Bttrn<e(bu¤JJtlt) yr^fth`, with no
  Gujarati character left in it at all, where it says `માહિતી(મેળવવાના) અધિકાર`.
  Checked against five real forms: 21 such pages were found and re-read, and the
  47 pages of the seven forms this app already carries were left alone. All of
  these are now read by OCR (Docker only). What comes
  back is weaker than a real text layer: a word read wrongly gives a wrong
  question. The upload says so and the review screen is where it is put right.
  The font-mangled case is the one where the file's own words are dropped rather
  than added to, because keeping them would give two readings of every label.
- **Branch acceptance** of a printed pre-fill is not yet validated at scale.
- **An uploaded form is mapped by the scanner alone.** A dense bank form still
  gives some wrong questions (a caption read as a box). Tick boxes on an
  uploaded form are left empty, and its questions use the form's own English
  labels. A form with no usable text layer is read by OCR (Docker only); it keeps the
  cells drawn on the page, so answers still land in them, but a word read
  wrongly gives a wrong question, and reading one adds up to a minute. A photo
  of a paper form is read (Docker only), but more weakly still: the cells
  drawn on the paper are not found, so each answer is printed beside its label,
  and a badly lit or crooked photo gives wrong or missing questions. The review screen and
  the read-back are there for this.
- **Uploads need the Docker application.** The serverless deployment refuses
  them with a clear message.
- **The "carry these documents" list** for the savings account is the usual
  KYC list, written by us. It is not taken from the bank's own page, and the
  sheet says the branch may ask for more.
- **WhatsApp and email are built but not proven against the real services.**
  The Meta, Evolution and SMTP code is tested against stand-ins only. Nobody
  has yet sent a form through a real WhatsApp number or mail server from this
  repository. `backend/scripts/verify_whatsapp.py` sends one PDF to one number
  you name, to settle it in a minute once you have an account; see
  [docs/whatsapp-setup.md](docs/whatsapp-setup.md).
- **The phone line takes incoming calls; calling back does not.** On 5 December
  2026 a trial Exotel account answered real calls through the Voicebot applet:
  the webhook, the socket, sound both ways, keypad digits and speech all worked.
  Calling back after a missed call (`place_call`) and the status webhook have
  still never run against Exotel. The adapter's docstring says which is which.
- **The phone line needs a server-side speech provider.** A call cannot use the
  browser's speech engine, so with no Sarvam or OpenAI key and no
  `HOSTED_SPEECH_URL`, the phone channel reports itself not ready and stays off.
  The desk and WhatsApp are unaffected.
- **Voice over the WebSocket is off by default.** The server side is tested;
  the browser side (microphone capture, playback) has never run with a real
  microphone. Open the desk with `?voice=ws` to try it; anything that fails
  falls back to the ordinary voice path.
- **An Aadhaar QR is always shown as "not verified".** No signing certificate
  for the Secure QR could be obtained from an official UIDAI address, so the
  signature is not checked unless an operator installs one
  (`AADHAAR_QR_CERT_PATH`). The details are offered and still confirmed aloud.
- **No IFSC lookup file is shipped.** The Reserve Bank's site refuses automated
  downloads. `scripts/build_lookups.py ifsc` builds the file from the bank-wise
  spreadsheets once a person has downloaded them; until then the IFSC check
  knows 20 large banks by name.
- **The PIN code directory is old.** It is India Post's file from data.gov.in
  and predates Telangana and Ladakh. Where the state may have changed, the
  lookup says nothing and the box is asked.
- **The benchmark's 100% is not an accuracy figure.** The rules were corrected
  against the same written answers they are scored on. There are no recordings
  yet, so there is no speech accuracy number at all. See
  [docs/benchmark.md](docs/benchmark.md).
- **The installable app, kiosk mode, accessibility mode, Form Studio and the
  QR scanner have never been opened in a real browser.** They pass their
  automated tests and the build.
- **Photo uploads of a form** are not built.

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
