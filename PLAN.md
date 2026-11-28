# Bolo Seva — Bank Forms Edition

**Round 2 working-prototype build plan.** Gujarati-first voice agent that fills official Indian bank forms
by conversation and outputs a print-ready, branch-acceptable PDF.

Deadline: **30 Nov, 23:59** (today is 28 Nov) — one submission, no second chance.
Working directory: `M:\Hackathon Project` (empty — brand-new repo).

---

## 0. What changes from your submitted Idea / Prompt / Impact

Your three submissions are already approved and quality-checked. Do **not** rewrite the story — reframe the
same story onto a domain where the source documents actually exist as downloadable PDFs.

| Submitted | Bank edition |
|---|---|
| Gujarati voice agent | **unchanged** |
| Replaces the village helper / cyber-café operator, not the website | **unchanged** — now it replaces the bank peon / agent who fills your AOF for ₹100–200 |
| Users: farmers, daily-wage workers, women, elderly pensioners, parents | **unchanged** — same people, now opening Jan Dhan / savings / minor accounts |
| One question at a time, read-back, spoken yes, no login/OTP/submit by bot | **unchanged** — these are your strongest guardrails, keep every one |
| Output = a filled civic application on a portal | **Output = a filled official bank PDF the user prints, signs and hands over at the branch** |
| Blocked by: portals' forms not machine-accessible | **Solved:** bank forms are public, static, downloadable PDFs. No portal login, no scraping, no CAPTCHA |

The pivot is honest and defensible in one line for the judges:

> "Government portals don't publish their forms as documents — they publish them as logged-in web flows we
> are not allowed to automate. Bank forms are published as public PDFs. Same agent, same users, a surface we
> can actually fill today. Civic services return in Round 3 the moment a form is a document."

**Impact numbers stay honest and get bigger:** ~1 crore Gujarat households; PMJDY alone runs in the tens of
crores of accounts nationally; every account opening, nominee addition (DA-1), KYC re-verification and
15G/15H submission is one of these forms. Mark the figures "to verify" exactly as you did before.

---

## 1. The hackathon rules, and what each one forces on the build

| Rule | Consequence for this build |
|---|---|
| Public GitHub repo | Public from commit 1. Commit often — history is evidence of own work |
| `docker-compose.yml`, one command | `docker compose up --build` from a fresh clone, nothing else |
| One port shows the app | **nginx on `8080`**, proxying `/api` and `/ws` to FastAPI. Judges open `http://localhost:8080` |
| Must start and work with **no keys** | Non-negotiable design driver — see §8. The entire core demo (form pack → conversation → filled PDF) runs **100% offline, zero keys** |
| `.env.example` with placeholders, app starts without `.env` | Every var optional, `${VAR:-}` defaults in compose, never `env_file:` |
| ≥300 lines of own code | You'll write ~4–6k. Not a concern |
| Video ≤3 min, deck as text | Scripted in §14 |
| Live link optional bonus | Single-container `Dockerfile` on `$PORT` → Render/Koyeb free tier. Do this **only if** Nov 30 has spare hours |

**The single most important rule:** *"Your app must start and show its main screen without any secret keys."*
Judges will run it keyless. So the demo they see must be the **good** demo, not a degraded one. Everything in
§8 exists to make the keyless path the full path.

---

## 2. Your flow, and the one change I'm making to it

Your flow:

1. User: "I want to fill SBI's account opening form"
2. **Agent downloads the form from the official website, then scans it for what's needed**
3. User: "let's fill it"
4. Agent fills only the fields the requested service needs — not every field blindly
5. Agent handles minor / nominee / joint-holder logic
6. Agent produces a downloadable filled PDF

Steps 1, 3, 4, 5, 6 are exactly right and I'm building them as written.

**Step 2 is the one thing that will kill your demo if built literally.** Live-downloading at demo time means:
bank sites rate-limit and block non-browser user agents; direct PDF URLs move (I just verified this — SBI's
individual AOF sits at a `documents/16012/1557541/...` path with a 2020 filename, and Bank of Baroda's
individual form isn't reachable by a stable direct link at all, only via a download-forms page that has
itself moved to a `.bank.in` domain); judges may run with no internet; and a 9-page scan needs a
one-time human-reviewed field map anyway, which cannot be produced in the 30 seconds of a demo.

**The fix — "ingest offline, fetch live as a bonus":**

- `scripts/ingest_form.py` is the real implementation of your step 2. It downloads the official PDF, scans it,
  auto-proposes a field map, and you review the map once. **This is a build-time tool, run by us, not a
  demo-time action.**
- Its output — the official PDF + the reviewed field map + provenance (source URL, download date, SHA-256) —
  is committed to the repo as the **Form Pack**. That's what the keyless demo uses.
- At runtime, `FormSource` tries, in order: **live fetch from the official URL (2 s timeout, verify SHA-256)
  → bundled cached copy.** The UI says which one it used: *"Fetched from sbi.co.in just now"* or
  *"Using bundled copy downloaded 28 Nov 2026 — official source unreachable."*

You keep your story ("the agent gets the form from the official source"), you keep it *true*, and the demo
cannot break. This same pattern is what makes the keyless rule survivable.

---

## 3. Scope for Round 2 — in, out, and the cut line

### In scope (build these)

**Forms (6 total, 3 banks):**

| # | Bank | Form | Why it's in |
|---|---|---|---|
| 1 | SBI | Account Opening Form for Individuals (resident) | The hero. Longest, most fields, most "blind filling" to avoid |
| 2 | SBI | Nomination Form **DA-1** (s.45ZA, Banking Companies (Nomination) Rules 1985) | Statutory, same text at *every* bank, proves the nominee logic. Official SBI PDF is at a stable `retail.onlinesbi.sbi/sbi/downloads/da1.pdf` |
| 3 | Bank of Baroda | Account Opening Form for Individuals | Proves "any bank", not "we hard-coded SBI" |
| 4 | HDFC Bank | Savings account opening form | Private-sector bank, different layout |
| 5 | any | **Form 15G** (no TDS on interest, <60 yrs) | Short, pure-numeric, demos fast. Statutory & identical everywhere |
| 6 | SBI | Minor-account variant / guardian path of form 1 | Your step 5. May be a section of form 1 rather than a separate PDF |

> Final list is yours to confirm — §16 lists what I need from you. If time runs out, **forms 1, 2 and 5 are
> enough** for a winning demo: one long real form, one statutory form, one short one.

**Services per form** (this is what makes §4's "don't blindly fill" work): `savings_regular`,
`savings_minor_guardian`, `savings_joint`, `basic_savings_bsbda_jan_dhan`, `nomination_add`,
`tds_exemption_15g`.

**Product facts (new — §5A):** before filling anything, the agent explains what the user is actually
opening — interest rate, minimum balance and its penalty, debit card variant with its annual fee and daily
limits, cheque book, passbook, net/mobile banking, nomination, and the branch-location tier. Spoken in
Gujarati, always with an as-of date, always sourced from the bank's own page.

**Languages:** Gujarati (primary), Hindi, English — pre-written strings, as in your original prompt.
Conversation is Gujarati. **The form is filled in English block capitals**, because that is what banks
require and what gets accepted. Transliteration gu→Latin is a core feature, not an afterthought.

### Out of scope (say so out loud in the deck — judges respect a drawn line)

No bank login, no net-banking, no OTP, no electronic submission, no API to any bank. No signature or thumb
impression — those boxes stay blank by design. No photo paste. No financial advice, no product
recommendation ("which account should I open?" → "I can't advise; I can fill any of these"). No cheque or
payment instruction forms. No loan applications.

### Cut line

Milestones 1–5 ship it. 6–8 are polish. **Freeze features at 18:00 on 30 Nov** and spend the rest on the
fresh-clone test, video and deck.

---

## 4. Architecture

```
Browser (8080, nginx)
  ├─ React + Vite + TS + Tailwind, mobile-first, Noto Sans Gujarati
  ├─ Mic (push-to-talk) ──┐
  └─ Text input ──────────┤
                          │  WS /ws/voice   (audio in, events + TTS out)
                          │  HTTP /api/*    (forms, sessions, documents, pdf)
                          ▼
FastAPI (Python 3.11, Pydantic v2, SQLModel/SQLite)
  │
  ├─ ws/voice.py ............ audio frames → STT → one agent turn → TTS → stream back
  ├─ agent/
  │    orchestrator.py ...... one turn: language → global intents → extract → validate → store → reply
  │    state_machine.py ..... DETERMINISTIC. Decides which question is next. The LLM never does
  │    planner.py ........... computes the REQUIRED FIELD SET for (form × service × answers so far)
  ├─ forms/
  │    pack.py .............. load + validate form packs at startup (Pydantic)
  │    source.py ............ live fetch (2s, SHA-256 verify) → bundled cache; reports which
  │    ingest.py ............ the scanner: AcroForm / anchor / comb-cell detection  (also scripts/)
  │    filler.py ............ values → PDF overlay → merge → flatten
  │    preflight.py ......... the "will a bank accept this?" checks
  ├─ language/ .............. detect.py, session_language.py, translit.py, numbers/{gu,hi,en}.py
  ├─ validators/ ............ pan, aadhaar(Verhoeff), ifsc, mobile_in, pincode, date, age/minor, name_caps
  ├─ providers/router.py .... ordered chains per capability, key-aware, health, fallback, call log
  │    stt/{sarvam,openai,browser,mock}  tts/{sarvam,openai,browser,mock}
  │    llm/{openai,sarvam,rules}         ocr/{openai,fixture}
  ├─ notify/ ................ WhatsApp + email (optional, "key not set" when absent)
  └─ db/models.py ........... Session, FormRun, FieldValue, ConsentLog, AuditEvent, ProviderCallLog
```

Four rules that keep it demo-proof:

1. **The state machine is code.** The LLM only classifies intent, extracts one value from one utterance,
   and phrases a reply. Every "what next" decision is deterministic → the demo is reproducible.
2. **Validation is code.** Never "the model said the PAN looks fine."
3. **Every capability has a chain ending in a keyless implementation.** No key, no network, still works.
4. **Field values are canonical** (ISO dates, integers, enum codes, UPPERCASE Latin names + original
   Gujarati). Rendering to a PDF cell is a separate, dumb step.

---

## 5. The Form Pack — the heart of the system

One directory per form. This is the artifact your whole product is built on, and the thing a competitor
can't copy in a weekend.

```
backend/form_packs/sbi_aof_individual_v2020_11/
  form.pdf              # the official PDF, byte-for-byte as downloaded
  source.json           # provenance
  fieldmap.json          # the scan result: every fillable position on the page
  services.json          # which fields each service actually needs
  rules.json             # cross-field logic (minor, joint, nominee, conditional sections)
  README.md             # "fields to verify against a branch copy"
```

### `source.json`
```json
{
  "form_id": "sbi_aof_individual",
  "version": "2020-11",
  "bank": {"code": "SBIN", "name": {"gu": "સ્ટેટ બેંક ઓફ ઈન્ડિયા", "en": "State Bank of India"}},
  "title": {"gu": "ખાતું ખોલવાનું ફોર્મ (વ્યક્તિગત)", "hi": "खाता खोलने का फॉर्म", "en": "Account Opening Form for Individuals"},
  "official_page": "https://sbi.co.in/web/personal-banking/...",
  "pdf_url": "https://sbi.co.in/documents/16012/1557541/121120-Account+Opening+Form+for+Individuals.pdf",
  "sha256": "<of the committed copy>",
  "downloaded_at": "2026-11-28",
  "pages": 9,
  "verified": false,
  "verification_note": "Field map auto-scanned and human-reviewed. NOT confirmed against a branch copy."
}
```

### `fieldmap.json` — three placement strategies, in order of preference

Most Indian bank AOFs are **flat scans with character-cell (comb) boxes**, not AcroForm PDFs. The ingester
tries three things:

**(a) AcroForm** — if `pypdf` finds real widget fields, just set the values and `NeedAppearances`. Easiest.
Some private-bank forms have them; most PSU forms don't.

**(b) Anchor-relative** — find the label's text on the page with `pdfplumber`, place the value at an offset
from that word's bounding box. **Prefer this over raw coordinates**: it survives minor PDF re-issues, which
is exactly how these forms change.

**(c) Absolute** — raw `x, y` on a page. Last resort, for scans with no text layer (then the anchor comes
from OCR of the label instead).

```json
{
  "strategy_notes": "mixed; page 1-3 anchored, page 7 absolute (image-only)",
  "fields": [
    {
      "id": "first_name",
      "page": 1,
      "placement": {"type": "comb", "anchor": {"text": "First Name", "occurrence": 1},
                    "dx": 0, "dy": -18, "cells": 20, "cell_width": 14.2, "height": 16},
      "render": {"case": "upper", "font": "mono", "size": 10, "align": "left"},
      "max_chars": 20,
      "label": {"gu": "નામ", "en": "First Name"},
      "verified": false
    },
    {
      "id": "dob",
      "page": 1,
      "placement": {"type": "comb", "anchor": {"text": "Date of Birth"}, "dx": 95, "dy": 2,
                    "cells": 8, "cell_width": 11.0, "height": 14},
      "render": {"format": "DDMMYYYY"},
      "verified": false
    },
    {
      "id": "gender",
      "page": 1,
      "placement": {"type": "checkbox_group", "options": {
          "M": {"anchor": {"text": "Male"},   "dx": -11, "dy": 1},
          "F": {"anchor": {"text": "Female"}, "dx": -11, "dy": 1},
          "T": {"anchor": {"text": "Third Gender"}, "dx": -11, "dy": 1}}},
      "render": {"mark": "X"},
      "verified": false
    },
    {
      "id": "address_line_1",
      "page": 2,
      "placement": {"type": "line", "anchor": {"text": "Address"}, "dx": 60, "dy": -2, "width": 380},
      "render": {"case": "upper", "size": 9, "wrap_to": ["address_line_2", "address_line_3"]},
      "verified": false
    },
    {
      "id": "applicant_signature",
      "page": 3,
      "placement": {"type": "region", "anchor": {"text": "Signature of Applicant"}, "w": 150, "h": 40},
      "render": {"leave_blank": true, "reason": "signature_required_in_person"},
      "verified": false
    }
  ]
}
```

**Comb-cell detection** is the detail that makes output look professionally filled instead of obviously
machine-stamped: `pdfplumber` gives you `rects` and `lines`; evenly-spaced vertical rules of equal height
next to a label = a character comb. Measure the pitch once at ingest, write one character per cell at
render, and the result is indistinguishable from a careful hand-fill. **Do this properly — it is the
difference between "a bank clerk accepts it" and "a bank clerk rejects it."**

Every field ships `"verified": false` with a visible "to verify" badge, exactly as in your original prompt.

### `services.json` — your step 4, "don't blindly fill"
```json
{
  "savings_regular": {
    "label": {"gu": "સામાન્ય બચત ખાતું", "en": "Regular savings account"},
    "require": ["first_name","last_name","dob","gender","father_name","mobile","address_*","pincode",
                "pan_or_form60","aadhaar","occupation","annual_income","account_type","nominee_*"],
    "skip":    ["company_name","employee_id","nre_nro_*","guardian_*","second_holder_*","existing_customer_id"],
    "ask_only_if": {"pan": "has_pan == true", "form60_declaration": "has_pan == false"}
  },
  "savings_minor_guardian": {
    "require": ["minor_name","minor_dob","guardian_*","guardian_relationship","guardian_pan","nominee_*"],
    "skip":    ["cheque_book","internet_banking","debit_card_international","nominee_is_minor_guardian"],
    "force":   {"mode_of_operation": "guardian", "account_type": "minor_savings"}
  }
}
```

The planner resolves `require ∪ (ask_only_if where true) − skip`, then walks it in page order. A field not in
the resolved set is **never asked and never printed**. This is also the honest answer to "did you just dump
the LLM's guesses into a PDF?" — no, there's a declared, reviewable field set per service.

### `rules.json` — your step 5
```json
{
  "minor": {
    "trigger": "age(applicant.dob) < 18",
    "effects": ["switch_service:savings_minor_guardian", "require_section:guardian",
                "block:[debit_card_international, cheque_book, internet_banking_transaction_rights]",
                "say:minor_account_explain"]
  },
  "nominee": {
    "required": true,
    "one_only": true,
    "note": "s.45ZA / DA-1: nomination may be made in favour of only one individual; a nominee cannot be a trust, society, association or an office-bearer in official capacity",
    "if_nominee_is_minor": ["require:nominee_guardian_name", "require:nominee_guardian_address",
                            "say:nominee_minor_appointee_explain"],
    "if_declined": ["require:nomination_waiver_acknowledged", "say:nomination_waiver_warning"]
  },
  "joint": {
    "trigger": "holders > 1",
    "effects": ["require_section:second_holder", "require:mode_of_operation",
                "note:each holder signs separately"]
  },
  "pan": {
    "if_absent": ["require:form60", "say:form60_explain"]
  },
  "thumb_impression": {
    "if_used": ["require:two_witness_signature_blocks_left_blank",
                "note:RBI clarification — thumb impressions must be attested by two witnesses; signatures need not be"]
  }
}
```

That nominee rule, encoded in JSON and read back aloud in Gujarati, is one of the strongest 20 seconds in
your demo video: *"a nominee can only be one person, and if she's under 18 you must also name an appointee."*
Nobody fills that right by hand.

---

## 5A. Product Facts pack — interest, balance, debit card, features

Your users don't know what they're signing up for, and the person who normally fills the form for them has
every incentive not to explain it. So this belongs in the product, and it's the part that turns Bolo Seva
from a typist into a guide.

**But it is the most dangerous data in the app, and it must be built differently from the form pack.** I
checked what's actually published, and the problem is clear:

- SBI's savings interest rate is reported at **2.50% p.a. (eff. 15 Jun 2025)** by third-party sites, and I
  could **not** confirm it against an sbi.co.in page in search results.
- SBI **waived** the minimum average balance requirement and its penalty (2020). Before that it was tiered:
  metro/urban ₹3,000, semi-urban ₹2,000, rural ₹1,000. Many other banks **still tier it by branch location**
  — which matters, because the AOF captures the branch.
- Debit card terms differ sharply per variant, from SBI's own pages: **Global** — issuance nil, AMC ₹125+GST;
  **Gold** — AMC ₹250+GST, ATM max ₹40,000/day; **Nari Shakti Platinum** — issuance ₹499+GST, AMC ₹399+GST,
  ATM max ₹1,00,000/day; **Mastercard World** — AMC ₹800+GST, ATM max ₹2,00,000/day; **My Card** —
  ₹175+GST from year two.
- Third-party aggregators **contradict** SBI's own pages on these fees. Every SBI page says charges are
  subject to revision.

So: **the form pack is stable and hash-verified; the product facts pack is volatile and must be dated.**
Different storage, different trust level, different UI treatment.

```
backend/product_packs/sbin_savings_regular.json
```
```json
{
  "product_id": "sbin_savings_regular",
  "bank_code": "SBIN",
  "name": {"gu": "સામાન્ય બચત ખાતું", "hi": "नियमित बचत खाता", "en": "Regular Savings Account"},
  "as_of": "2026-11-28",
  "official_pages": ["https://sbi.co.in/web/interest-rates/deposit-rates",
                     "https://sbi.co.in/web/personal-banking/accounts/saving-account"],
  "verified": false,
  "facts": [
    {"key": "interest_rate", "value": {"rate_pa": 2.50, "basis": "daily balance, paid quarterly"},
     "say": {"gu": "વ્યાજ વર્ષે ૨.૫૦ ટકા, રોજની બાકી રકમ પર, દર ત્રણ મહિને જમા થાય.",
             "en": "2.50% per year on the daily balance, credited quarterly."},
     "source_url": "https://sbi.co.in/web/interest-rates/deposit-rates",
     "as_of": "2026-11-28", "confidence": "unconfirmed_official_page", "verified": false},

    {"key": "minimum_balance",
     "value": {"required": false, "penalty": null,
               "historic_note": "tiered ₹3,000 metro / ₹2,000 semi-urban / ₹1,000 rural before the 2020 waiver"},
     "say": {"gu": "આ ખાતામાં ઓછામાં ઓછી રકમ રાખવાની જરૂર નથી, અને દંડ પણ નથી.",
             "en": "No minimum balance to maintain, and no penalty."},
     "tiered_by": null, "as_of": "2026-11-28", "verified": false},

    {"key": "debit_card", "variants": [
        {"code": "GLOBAL",   "label": {"gu": "ગ્લોબલ (રૂપે/વિઝા)", "en": "Global"},
         "issuance_inr": 0,   "amc_inr": 125, "gst_extra": true, "atm_daily_max_inr": 40000,
         "form_field": "debit_card_variant", "form_value": "GLOBAL"},
        {"code": "GOLD",     "label": {"en": "Gold International"},
         "issuance_inr": 250, "amc_inr": 250, "gst_extra": true, "atm_daily_max_inr": 40000,
         "form_value": "GOLD"},
        {"code": "PLATINUM", "label": {"en": "Platinum / Nari Shakti Platinum"},
         "issuance_inr": 499, "amc_inr": 399, "gst_extra": true, "atm_daily_max_inr": 100000,
         "form_value": "PLATINUM"}],
     "say_template": {"gu": "{label} કાર્ડ: વર્ષે ₹{amc} + GST, ATM માંથી રોજ વધુમાં વધુ ₹{atm_daily_max}.",
                      "en": "{label} card: ₹{amc} + GST a year, up to ₹{atm_daily_max} a day from an ATM."},
     "as_of": "2026-11-28", "verified": false},

    {"key": "cheque_book",   "value": {"free_leaves_per_year": 10, "then_inr_per_leaf": 3}, "verified": false},
    {"key": "passbook",      "value": {"included": true, "duplicate_inr": 100}, "verified": false},
    {"key": "digital",       "value": {"net_banking": true, "mobile_banking": "YONO", "upi": true}},
    {"key": "nomination",    "value": {"free": true, "one_nominee_only": true}},
    {"key": "eligibility",   "value": {"min_age": 18, "minor_route": "guardian-operated (see minor product)"}},
    {"key": "closure",       "value": {"within_14_days_inr": 0, "after_14_days_to_1_year_inr": 500}, "verified": false}
  ],
  "alternatives": ["sbin_bsbda_jan_dhan", "sbin_savings_minor"],
  "disclaimer": {"gu": "આ માહિતી {as_of} ની છે અને બેંક બદલી શકે છે. બેંકમાં ખાતરી કરી લેવી.",
                 "en": "These terms are as of {as_of} and the bank may change them. Confirm at the branch."}
}
```

### Rules that make this safe (and are themselves a demo moment)

1. **Every fact is read from the pack, never generated.** The LLM may rephrase the `say` string into the
   session language; it may **never** produce a number. If a fact is missing, the agent says so:
   *"આ માહિતી મારી પાસે નથી, બેંકમાં પૂછી લેવું"* — exactly the line you already wrote into your submitted
   Prompt for unknown fees. That line now does real work.
2. **Always spoken with its date.** "વ્યાજ ૨.૫૦ ટકા — ૨૮ નવેમ્બર ૨૦૨૬ મુજબ." Never a bare number.
3. **Staleness is visible.** `as_of` older than `PRODUCT_FACTS_MAX_AGE_DAYS` (default 30) → an amber
   "terms may have changed" badge in the UI and an extra spoken caution. Over 90 days → the agent gives the
   fact but refuses to let it drive a choice.
4. **`confidence` per fact.** `official_page` / `unconfirmed_official_page` / `third_party`. Anything not
   confirmed on the bank's own page is spoken with a hedge and badged in Admin. The interest rate above is
   `unconfirmed_official_page` today — fix that by pulling it from `sbi.co.in/web/interest-rates/deposit-rates`
   during M3b, or ship it hedged.
5. **"+ GST" is never dropped.** Fees are stored pre-GST with `gst_extra: true` and always spoken as
   "₹399 plus GST", because that's how the bank states it.
6. **Disclosure, not advice.** See the revised guardrail in §9.

### How it wires into the form (this is why it isn't a bolt-on)

The product choice **is** form data. `form_value` on each debit-card variant maps straight to the card
tick-box on the AOF; the product id maps to the account-type box; cheque-book and net-banking opt-ins map to
their tick-boxes. So the conversation goes:

> **Agent:** "ગ્લોબલ કાર્ડ ફ્રી મળે, વર્ષે ₹૧૨૫ + GST. પ્લેટિનમ માં રોજ ₹૧ લાખ કાઢી શકાય, પણ વર્ષે ₹૩૯૯ + GST. કયું જોઈએ?"
> **User:** "ગ્લોબલ."
> → `debit_card_variant = GLOBAL` → the GLOBAL box is ticked on page 2.

Hearing the fee and the limit **before** the box gets ticked is the whole point. That one exchange is worth
20 seconds of your video.

### Layered disclosure (keep turns short)

Your submitted Prompt caps a turn at ~2 sentences / 15 seconds, and a full fact sheet would blow that. So:

- **Headline, unprompted** (one turn): interest, minimum balance, card — the three things that matter.
- **"બીજું શું?" / on demand:** cheque book, passbook, digital, closure charges, nomination.
- **Global intent, answerable at any point in the conversation** (add to your existing global-intent set
  alongside correction/repeat/help): "વ્યાજ કેટલું?", "કાર્ડનો ચાર્જ?", "કેટલા પૈસા રાખવા પડે?" →
  answer from the pack, then **return to the exact field being filled**. State machine unaffected.
- **Comparison on request** — a neutral facts table for the alternatives in `alternatives`, side by side,
  **with no recommendation** and a spoken "કયું સારું એ હું ન કહી શકું, માહિતી આપી શકું" ("I can't say which
  is better; I can give you the facts").

**Packs to write:** `sbin_savings_regular`, `sbin_bsbda_jan_dhan` (zero balance — the honest answer for
most of your users), `sbin_savings_minor`, then one per other bank in M5/M7. Each is ~30 lines of JSON and
20 minutes of reading the bank's own page.

---

## 6. Conversation flow

```
GREETING → CONSENT → BANK_PICK → SERVICE_PICK → EXPLAIN_PRODUCT → FORM_FETCH → EXPLAIN_REQUIREMENTS
        → DOCUMENTS(optional OCR) → FILLING → SECTION_READ_BACK → FINAL_CONFIRM
        → RENDER_PDF → DELIVER
   (+ CORRECTION, HELP, PAUSE, SWITCH_LANGUAGE, ASK_PRODUCT_FACT at any point)
```

Turn-by-turn in Gujarati (this is also your video script):

| State | Agent says (gu) | Screen |
|---|---|---|
| GREETING | "બોલો, હું બોલો સેવા. કઈ બેંકનું કામ છે?" | big mic |
| BANK_PICK | "SBI. બરાબર?" | bank card + "to verify" badge |
| SERVICE_PICK | "નવું ખાતું ખોલવું છે? કોના નામે — તમારા કે બાળકના?" | service chips |
| **EXPLAIN_PRODUCT** | "આમાં વ્યાજ વર્ષે ૨.૫૦ ટકા. ઓછામાં ઓછી રકમ રાખવાની જરૂર નથી. ડેબિટ કાર્ડ ગ્લોબલ ફ્રી, વર્ષે ₹૧૨૫ + GST." then "બીજું જાણવું છે?" | **product facts card: interest / min balance / card, each with its as-of date + source link + "to verify" badge**; "compare" button for the alternatives |
| **EXPLAIN_PRODUCT** (card choice) | "ગ્લોબલ કાર્ડ વર્ષે ₹૧૨૫ + GST, ATM માંથી રોજ ₹૪૦,૦૦૦. પ્લેટિનમ ₹૩૯૯ + GST, રોજ ₹૧ લાખ. કયું જોઈએ?" | variant chips with fee + daily limit → **ticks the card box on page 2** |
| FORM_FETCH | "ફોર્મ લઈ લીધું — SBI ની સત્તાવાર સાઇટ પરથી. ૯ પાનાં, ૪૭ ખાના." | **PDF preview + "fetched live / bundled copy" chip + field count** |
| EXPLAIN | "આ સેવા માટે તમારે ૨૨ ખાના ભરવાના છે, બીજા ૨૫ તમારા માટે લાગુ નથી. સાથે આધાર, પાન અને ૨ ફોટો લઈ જવાના." | required-vs-skipped split, document checklist |
| FILLING | one field per turn, digit-by-digit confirm on mobile/Aadhaar/PAN/account no. | **the live PDF fills in, cell by cell — this is the moment judges remember** |
| READ_BACK | section by section, ~20 s each, "આમાં કંઈ બદલવું છે?" | highlighted section |
| FINAL_CONFIRM | "બધું સાચું છે? 'હા, ફોર્મ બનાવો' કહો." | — |
| DELIVER | "ફોર્મ તૈયાર. પ્રિન્ટ કાઢી, સહી કરી, બેંકમાં આપો. સહીની જગ્યા ખાલી રાખી છે." | **Download filled PDF** + checklist sheet |

**The money shot for the video:** the real SBI PDF on the right-hand side, and Gujarati speech filling its
character boxes one at a time. Build that view early (Milestone 3) — everything else is plumbing around it.

Language policy, validators, number parsing, yes/no, correction handling, digit-by-digit confirmation and
the "short answers don't switch the language" guard: **take all of it verbatim from your original master
prompt §6A and §8.** It was correct and it is domain-independent. Add to the validator set: **PAN**
(`[A-Z]{5}[0-9]{4}[A-Z]`, 4th char = holder type, 5th = surname initial — cross-check against the name you
captured and flag a mismatch), **IFSC** (`[A-Z]{4}0[A-Z0-9]{6}`), **age/minor**, and **name-fits-the-comb**
(a 20-cell box cannot hold "RAMESHBHAI KANTIBHAI PATEL" — the agent must split across
first/middle/last or ask for a short form, *before* printing off the edge of the box).

---

## 7. Output: a PDF a bank actually accepts

This is your acceptance criterion, so make it a code-enforced checklist (`forms/preflight.py`) that runs
before the download button unlocks:

- [ ] every field in the resolved required set has a value, or an explicit "left blank on purpose" reason
- [ ] no text overflows its cell/line box (measure with the real font metrics; if it overflows, re-ask)
- [ ] names, address and place names in **UPPERCASE Latin**; dates `DD/MM/YYYY` or `DDMMYYYY` per the box
- [ ] amounts in figures, and in words where the form has a "in words" line
- [ ] exactly one nominee; appointee present if the nominee is a minor
- [ ] every signature / thumb-impression / photo region **blank**, and listed on the cover sheet
- [ ] mandatory declarations/tick-boxes marked only where the user actually said yes
- [ ] the official form's own pixels are **unmodified** — we add a text layer, we never restyle, re-flow,
      re-brand or watermark the bank's page. A watermark is the fastest way to get a form rejected.
- [ ] output flattened, black text, embedded font, A4, 100% scale, print-ready

Plus a generated **cover/checklist sheet** (page 0, clearly ours and clearly separate from the bank's form):

- "Bolo Seva — pre-fill summary. **Not a bank document. Check every value before you sign.**"
- every value, in Gujarati and English, so the user can verify what was printed
- **"what you're opening"**: interest rate, minimum balance, chosen debit card with its annual fee and daily
  limit, cheque-book and digital-banking opt-ins — each with its `as_of` date and source URL, under the line
  *"terms as of <date>; the bank may have changed them — confirm at the branch"*. The user walks into the
  branch knowing what they agreed to, which is the single most useful piece of paper in the packet
- "Sign here" map: page 3 applicant signature, page 5 nominee witness, …
- documents to attach, in Gujarati
- "Bolo Seva is not affiliated with any bank. Submission and KYC happen at the branch, by you."

**Validation step you should actually do on 29 or 30 Nov:** print one filled SBI form and show it to a
branch clerk or anyone who has filled one. Ask one question: "would you accept this?" Their answer, quoted
in the deck, is worth more than any claim you can make yourself. If you can't, say in the deck that it is
unverified — the judges' "what it depends on" section rewards that honesty.

---

## 8. Keyless mode = the full demo (the rule that decides the winner)

| Capability | With keys | **With zero keys (what judges see)** |
|---|---|---|
| Form source | live fetch from official URL | **bundled form pack, SHA-256 verified** — complete |
| Product facts (interest, balance, card) | optional live re-check of the bank's page | **bundled product pack with `as_of` dates** — complete, and spoken with its date either way. Facts are data, never model output, so keys change nothing here |
| Speech in | Sarvam Saarika → OpenAI | **browser `webkitSpeechRecognition` at `gu-IN`** — works in Chrome, no key, no network cost. Language chips (ગુજરાતી/हिन्दी/English) because the browser can't auto-detect |
| Speech out | Sarvam Bulbul → OpenAI TTS | **browser `speechSynthesis`** |
| Understanding | OpenAI function-calling | **rule-based extraction** — and here it's genuinely strong: the state machine already knows the field type, so a date/amount/PAN/mobile/enum parser per field beats a generic LLM. Add the Gujarati/Hindi number words from your original §8 |
| Transliteration gu→Latin | LLM | **table-driven transliterator** (ISO 15919-ish, tuned for Gujarati names: ભ→BH, ઋ→RU…) — deterministic, no key |
| Your own documents (OCR) | OpenAI vision | **bundled fake SAMPLE Aadhaar/PAN fixture** so the pre-fill animation still demos. Clearly fake, marked "નમૂનો / SAMPLE" |
| Filled PDF | identical | **identical — pypdf + reportlab, pure local** |
| WhatsApp / email | Meta / SMTP | per-channel "key not set" chip on the success screen; PDF still downloads |

**The whole hero path — Gujarati voice → real SBI form → required-fields-only → nominee & minor rules →
read-back → downloadable filled PDF — has zero key dependencies.** Keys only make the voice nicer. Say that
sentence in the video and in the deck; it is a direct answer to the rule the judges care most about.

A **Setup status** panel (home footer + `/api/status`) lists each capability and its active source:
`Local key` / `Offline` / `key not set`.

---

## 9. Safety and legal guardrails (keep these loud — a bank domain raises the bar)

1. **Never** log in, never request or enter an OTP, never submit to any bank system, never store a password.
2. We are not a bank and must not look like one. No bank logo or colours in **our** UI chrome. The bank's
   own PDF is shown as *the user's document being filled*, with the bank name as plain text plus
   "official form, fetched from <source>, not affiliated".
3. Nothing is rendered without an explicit spoken/typed confirmation, stored with timestamp, language and
   the original transcript (`ConsentLog`, `AuditEvent`).
4. **Aadhaar:** the form legitimately needs the full number, so it is printed — but it is masked
   (`XXXX XXXX 1234`) in the UI, transcript, logs, DB dumps and the cover sheet; stored only for the live
   session; purged with the session. Verhoeff-validated. Never a third-party call with a key absent.
5. **PAN / account numbers:** same masking policy. Digit-by-digit spoken confirmation mandatory.
6. Uploaded document images deleted immediately after extraction; only the extracted fields survive.
7. **Disclosure yes, advice no.** The agent states published terms — interest rate, minimum balance,
   debit-card fees and limits, charges — from the product pack, each with its source and `as_of` date, and
   will show two products side by side on request. It will **not** say which to pick, will not rank them,
   will not project returns, will not discuss any investment, insurance or loan product, and will not answer
   "કયું સારું?" with anything but the facts plus "કયું સારું એ હું ન કહી શકું". Every number comes from the
   pack; the model is never allowed to produce one. Nothing is spoken without its date.
8. Session consent at start: spoken + checkbox, in the session language.
9. `.env` in `.gitignore` from commit 1; gitleaks pre-commit hook; keys never in `/api/status` or logs.

---

## 10. Repo layout

```
bolo-seva/
  docker-compose.yml            # judges' entry point: one command, port 8080
  Dockerfile                    # single-container (build React → serve from FastAPI on $PORT) for the live link
  .env.example                  # every var optional, placeholders only
  .gitignore / .gitleaks.toml
  README.md                     # one-command start, screenshots, mermaid architecture, demo script, "fields to verify"
  docs/pitch-deck.md            # text-first deck content → export to PDF
  docs/demo-video-script.md     # shot list, ≤3 min
  docs/form-pack-spec.md        # how to add a new bank in <1 hour  ← the scalability story
  backend/
    requirements.txt            # all versions pinned
    app/
      main.py config.py
      api/{forms,sessions,documents,pdf,status,admin}.py
      ws/voice.py
      agent/{orchestrator,state_machine,planner,prompts,tools}.py
      forms/{pack,source,ingest,filler,preflight,models}.py
      form_packs/<form_id>/{form.pdf,source.json,fieldmap.json,services.json,rules.json,README.md}
      product_packs/<product_id>.json   # interest, min balance, debit card variants, features, as_of
      products/{pack.py,facts.py}       # load/validate, staleness, fact lookup, neutral comparison
      language/{detect,session_language,translit,i18n}.py  language/numbers/{gu,hi,en}.py
      validators/{pan,aadhaar,ifsc,mobile_in,pincode,date,age,name_fit}.py
      providers/router.py + stt/ tts/ llm/ ocr/ whatsapp/ email/
      ocr/document_reader.py    # + fixtures/sample_aadhaar.json
      notify/notifier.py
      db/models.py
    scripts/ingest_form.py      # the form scanner (your step 2), run at build time
    tests/                      # validators, number parsers, translit, planner, rules, state machine,
                                #   preflight, product-pack schema + staleness + no-advice guard
  frontend/
    src/pages/{Home,Session,Review,Success,Admin}.tsx
    src/components/{MicButton,Transcript,FormViewer,FieldList,DocCapture,ReadBack,LanguageBadge,SetupStatus}.tsx
    src/audio/{recorder,player,browserSpeech}.ts
    src/i18n/{gu,hi,en}.json
    nginx.conf                  # :8080, proxy /api + /ws
```

`FormViewer.tsx` renders the real PDF page (pdf.js) with an absolutely-positioned overlay of the values as
they're captured — that's the live-fill animation. Don't try to re-draw the form in HTML.

---

## 11. Milestones — 28 Nov (now) → 30 Nov 23:59

Hard rule: **`docker compose up --build` from a fresh clone in a clean folder must pass at the end of every
milestone.** Not at the end — at the end of *each one*. That single discipline is what gets you past the
gate the rules describe.

### M1 — Skeleton + Docker (today, ~2 h) 🔴 blocking
FastAPI + React + nginx on `8080`, `/api/health`, `/api/status`, Setup-status panel, SQLite auto-create,
`.env.example`, pinned deps, `.gitignore`, gitleaks, public repo, first commits. **Verify the fresh-clone
start now** — not later.

### M2 — Form pack #1, ingested end-to-end (today, ~4 h) 🔴 the real risk, do it before anything else
`scripts/ingest_form.py` on the real SBI individual AOF → AcroForm probe → `pdfplumber` text + rects →
comb-cell detection → proposed `fieldmap.json` → **you review it by hand** → `filler.py` stamps a hardcoded
dummy record → open the output PDF and look at it. **Nothing else matters until a real official bank PDF
comes out correctly filled.** If the SBI 9-pager fights back, switch the hero form to **DA-1** or **15G**
(short, text-layer, stable URL) and keep SBI as form #2 — decide this by **22:00 tonight**, not on the 30th.

### M3 — Planner + state machine + typed end-to-end (29 Nov morning, ~4 h) 🔴
`services.json` + `rules.json` for form 1, planner, validators + unit tests, state machine, FormViewer with
live overlay, read-back, confirm, preflight, download. **A complete form fillable by typing in Gujarati,
keyless.** Demo-able and submittable right here if everything after this fails.

### M3b — Product facts (29 Nov midday, ~2 h) 🟠
Three packs — `sbin_savings_regular`, `sbin_bsbda_jan_dhan`, `sbin_savings_minor` — written by reading SBI's
own pages (deposit-rates page for interest, the savings-account page for balance, the debit-card pages for
each variant's AMC and daily limit). `products/facts.py`, the `EXPLAIN_PRODUCT` state, the
`ASK_PRODUCT_FACT` global intent, the facts card in the UI, the staleness badge, and the card-variant →
form-field mapping. Tests: schema, staleness, no-number-from-the-model, neutral comparison.

**Where the 2 hours come from:** drop **form #4 (HDFC)** from §3. Three banks' worth of *forms* is a weaker
demo than three products explained properly on two banks — the judges' rubric asks what your product does
for the user, and "it told her the card costs ₹399 a year before she ticked the box" lands harder than a
fourth layout. If M3b runs long, ship `sbin_savings_regular` alone and leave the other two packs as TODO
files; the loader already handles a missing pack by saying "આ માહિતી મારી પાસે નથી".

### M4 — Voice (29 Nov afternoon, ~4 h) 🔴
Browser speech first (keyless path = judges' path), then provider router + Sarvam/OpenAI behind it.
Push-to-talk default, VAD a toggle, barge-in, per-stage timings in Admin. Gujarati number words + digit-by-digit.

### M5 — Forms 2 and 3 + minor/nominee (29 Nov evening → 30 Nov morning, ~5 h) 🟠
DA-1 and 15G packs (fast — short forms). Minor path with the guardian section. Nominee-is-a-minor appointee
rule. Multi-form bundle: one conversation → AOF + DA-1 + 15G in a single ZIP/merged PDF.
**This is the "scales to any bank" proof**; the ingester plus a reviewed map is the whole cost per bank.

### — cut line: ship even if only M1–M5 are done —

### M6 — OCR of the user's own documents (30 Nov, ~2 h) 🟡
Vision with a key; bundled SAMPLE fixture without. Pre-fill animation.

### M7 — Admin, notifications, polish (30 Nov, ~2 h) 🟡
Provider log, timings, translation cache, audit log, WhatsApp/email with per-channel "key not set".

### M8 — Submission package (30 Nov 18:00–22:00) 🔴 reserve this time, don't let it be squeezed
**Feature freeze 18:00.** Fresh clone in a clean folder on a *different* machine if possible → `docker
compose up --build` → record the 3-minute video → `docs/pitch-deck.md` → export deck to PDF → README
screenshots → upload video (unlisted) → submit by **22:00**. Two hours of buffer, used.

Live link (optional bonus): only if 30 Nov has a spare hour. Single-container Dockerfile → Render free tier
→ friendly "waking up" state on cold start.

---

## 12. Acceptance criteria (test these, don't assume them)

**Gate (the judges' exact path):** fresh clone, no `.env`, `docker compose up --build`,
`http://localhost:8080` → main screen → complete an SBI savings application by typing in Gujarati →
download a filled PDF of the **real official form** → every unused field blank → signature boxes blank →
voice-related keys show "key not set" and nothing crashes.

**Product:**
- Gujarati voice → filled SBI AOF in under 8 minutes
- the resolved field set for `savings_regular` is strictly smaller than the form's full field set, and the
  UI shows the count ("22 of 47 apply to you")
- declaring a date of birth under 18 switches to the guardian path mid-conversation and the guardian section
  appears
- nominee: a second nominee is refused with the one-nominee reason; a minor nominee triggers the appointee
- an invalid PAN / mobile / Aadhaar is caught by code, re-asked with a specific Gujarati hint, max 2 retries
- **product facts:** the agent states interest, minimum balance and the card's annual fee + daily ATM limit
  in Gujarati before the first field is asked, each with its as-of date; picking a card variant by voice
  ticks the matching box on the PDF; asking "વ્યાજ કેટલું?" mid-form answers and returns to the same field;
  a fact absent from the pack produces "આ માહિતી મારી પાસે નથી" and never an invented number; "કયું સારું?"
  returns a side-by-side table plus the refusal-to-advise line; a pack dated >30 days old shows the amber badge
- a spoken mid-flow correction ("ના, મોબાઇલ નંબર ખોટો છે") jumps to that field and only that field
- "हिंदी में बोलो" switches and stays switched; saying only a number or a name does **not** switch
- nothing renders without the confirmation; the confirmation is in the audit log with its transcript
- no text overflows any box in the output PDF (preflight proves it)
- `pytest` green: validators, number parsers, transliteration, planner, rules, preflight, state machine

---

## 13. Env vars (`.env.example`) — all optional

```
# Speech (optional — browser speech is the keyless default)
SARVAM_API_KEY=
SARVAM_STT_MODEL=
SARVAM_TTS_MODEL=
SARVAM_TTS_SPEAKERS=
OPENAI_API_KEY=
OPENAI_STT_MODEL=
OPENAI_TTS_MODEL=
OPENAI_TTS_VOICE=
OPENAI_LLM_MODEL=
OPENAI_VISION_MODEL=
# Chains (router skips providers with no key)
PRIMARY_LANGUAGE=gu-IN
ALLOWED_LANGUAGES=gu-IN,hi-IN,en-IN
STT_CHAIN=sarvam,openai,browser
TTS_CHAIN=sarvam,openai,browser
LLM_CHAIN=openai,sarvam,rules
OCR_CHAIN=openai,fixture
# Form sourcing
FORM_LIVE_FETCH=true          # try the official URL first; falls back to the bundled pack
FORM_FETCH_TIMEOUT_MS=2000
# Product facts
PRODUCT_FACTS_MAX_AGE_DAYS=30 # older than this → amber "terms may have changed" badge + spoken caution
PRODUCT_FACTS_HARD_AGE_DAYS=90 # older than this → fact still stated, but not allowed to drive a choice
# Notifications (optional)
WHATSAPP_PROVIDER=mock
META_WA_TOKEN=
META_WA_PHONE_NUMBER_ID=
EMAIL_PROVIDER=mock
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASS=
EMAIL_FROM=
# App
PUBLIC_BASE_URL=http://localhost:8080
PORT=8080
```

Model names get filled from `docs.sarvam.ai` / `platform.openai.com/docs` when we wire M4 — not guessed.

---

## 14. The two documents the judges actually read

### `docs/demo-video-script.md` (≤3:00)

| time | shot | spoken (English VO over Gujarati UI) |
|---|---|---|
| 0:00–0:20 | a 9-page SBI AOF on a table, then a phone | "47 boxes. English labels. One mistake and you come back tomorrow. In Gujarat most people pay someone ₹150 to fill this." |
| 0:20–0:35 | `docker compose up` → `localhost:8080` | "One command, no API keys. This is what you'll run." |
| 0:35–1:00 | speak Gujarati: "મારે SBI માં દીકરીનું ખાતું ખોલાવવું છે" | "It hears Gujarati, picks the bank, and fetches SBI's own official form." |
| 1:00–1:20 | PDF appears, "22 of 47 apply to you" | "It scans the form, then decides which boxes a minor's savings account actually needs — and leaves the other 25 alone." |
| 1:00–1:20 | **product facts card**, then the card-variant turn | "First it tells her what she's opening — 2.5% interest, no minimum balance, and that the Platinum card costs ₹399 a year while Global is ₹125. She picks Global. That tick-box gets filled for her." |
| 1:20–2:05 | **the fill animation**, Gujarati answers landing in character boxes; one wrong mobile, corrected by voice | "One question at a time. Validated in code. Every number read back digit by digit." |
| 2:05–2:25 | nominee turn, one-nominee + minor-appointee rule | "A nominee can only be one person. If she's under 18, the law needs an appointee too. Nobody gets that right by hand." |
| 2:25–2:45 | read-back, "હા, ફોર્મ બનાવો" → download → **the printed form, signature box empty** | "The signature stays yours. So does the branch visit." |
| 2:45–3:00 | three bank logos → form-pack folder in the editor | "Adding a bank is one reviewed field map. Six forms today." |

### `docs/pitch-deck.md` → export to PDF, text-first, in the judges' four headings

1. **Problem & solution** — reuse your submitted Idea text, retargeted: the form is the barrier, not the
   bank. ~₹150 and a lost day's wage per form; one wrong box = one more trip. **And nobody explains the
   product:** the account gets opened with a card the customer didn't know carried a ₹399 annual fee, or a
   minimum-balance rule they'll be penalised for. Bolo Seva states the terms aloud, in Gujarati, with the
   date they were published, *before* the box is ticked. That's a second barrier removed, not a feature.
2. **Who it's for & how many** — your existing user list and the ~30 lakh household estimate, plus
   accounts/nominations/KYC-updates per year. Keep your "to verify" honesty.
3. **What it depends on, and what if it breaks** — the strongest slide you have, and it's *true* here:
   voice = Sarvam ↔ OpenAI ↔ **browser speech (free, no key)**; understanding = OpenAI ↔ Sarvam ↔
   **rule-based (the state machine makes this genuinely sufficient)**; forms = live official URL ↔
   **bundled SHA-256-verified pack**; PDF generation = **fully local, no dependency at all**. Then the real
   risks, named: a bank re-issues a form and its map needs review (mitigation: anchor-relative placement +
   SHA-256 drift alert); **published terms go stale faster than forms do — rates and card fees change, and
   third-party aggregators already contradict SBI's own pages** (mitigation: every fact dated, sourced and
   confidence-tagged, staleness badged at 30 days, and never generated by a model); Gujarati ASR on accents
   and noise is unproven on our data; branch acceptance of a printed pre-fill is not yet validated at scale.
4. **Launch plan** — bank mitras / BC agents and CSP operators (they fill these all day and are paid per
   account — Bolo Seva makes them faster, so they're your distribution, not your enemy); Jan Dhan and
   scholarship-season camps; WhatsApp forwards; then more banks, then back to civic forms when portals
   expose documents.

---

## 15. What I'd change in your plan, in one list

1. **Don't live-download at demo time.** Ingest offline, commit the form pack, try live with a 2 s timeout
   and show which source was used. (§2 — this is the big one.)
2. **Converse in Gujarati, fill in English CAPITALS.** Banks require it; it's also why transliteration is a
   feature. Your original submission already half-says this ("show it in both Latin and Gujarati script").
3. **Build the ingester + one correctly filled real PDF before any UI.** If that doesn't work, nothing else
   matters; if it does, the rest is plumbing you've already specified.
4. **Anchor-relative placement, not raw coordinates.** Forms get re-issued; anchors survive.
5. **Comb-cell detection is not a nicety.** One-char-per-box is the difference between accepted and rejected.
6. **Pick DA-1 and Form 15G as forms 2 and 3**, not two more long AOFs. Statutory, short, stable URLs,
   identical at every bank, and they demo the nominee logic that makes you look like you understand banking.
7. **Reserve 18:00–22:00 on 30 Nov for submission.** Feature freeze. This is the most common way good
   hackathon builds fail.
8. **Keep every guardrail from your submitted Prompt** — no login, no OTP, no submit, read-back, spoken yes.
   In a bank domain they stop being nice-to-have and become the reason you're allowed to exist.
9. **Print one form and ask one bank clerk if they'd accept it.** One sentence of real feedback beats a page
   of claims, and it's the only part of this you can't build.
10. **Product facts are data, not model output** (§5A). Interest, minimum balance and card fees are exactly
    the numbers an LLM will hallucinate confidently and the numbers a wrong answer does real harm with. Pack
    file, source URL, as-of date, staleness badge, and a hard rule that the model may rephrase but never
    produce a figure. Drop form #4 to pay for the 2 hours.
11. **Disclose, don't advise.** Say the terms, show two products side by side if asked, refuse to rank them.
    This keeps you clearly outside financial-advice territory while still being the most useful thing in the
    product — and "I can't tell you which is better, I can tell you the facts" is a *good* line in the video.

---

## 16. What I need from you before I start coding

Give me whatever you have; I'll fetch the rest myself.

**Essential**
1. **The official form PDFs** you want supported — download them yourself from the bank sites (your browser
   gets through where a script won't) and drop them in `M:\Hackathon Project\reference\forms\`. Along with
   each: the page you got it from. Priority: SBI individual AOF, SBI DA-1, Form 15G.
2. **One filled sample** (real or hand-made, any bank) — a photo or scan of a correctly filled AOF. This is
   the single most useful file you can give me: it shows how a clerk expects each box to look, which boxes
   are actually left blank in practice, and where people write in CAPITALS vs normal case.
3. **Confirm the bank + form list** in §3, or tell me your three.

**Helpful**
4. **Rate card / charges material for the banks you picked** — a screenshot or saved page of the deposit
   interest-rate table, the savings-account page showing minimum balance, the debit-card pages (annual fee +
   daily ATM limit per variant), and the schedule-of-charges PDF if the bank publishes one. These change
   often and third-party sites get them wrong, so a page *you* saved today is more trustworthy than anything
   I can find. If you'd rather, just send me the official page URLs and I'll read them.
5. Any list/screenshot of a bank's "download forms" page, so `source.json` gets a real `official_page`.
6. Your existing repo or code from Round 1, if any (this folder is empty).
7. Sarvam / OpenAI keys **only if you want the voice quality in the video** — put them in `.env` locally.
   Never commit them; the judges' run uses none.
8. Whether you want the optional live link (changes how much of 30 Nov goes to deployment).

**Not needed:** anything from a government portal, any real person's Aadhaar/PAN (I'll generate clearly-fake
SAMPLE fixtures), any bank login.
