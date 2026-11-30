# Bolo Seva

**You speak. We fill the bank's form.**

A Gujarati-first voice agent. It picks the bank's own form, tells you what the
account costs, fills only the boxes you need, and hands you a print-ready PDF.
You sign it. You submit it. We never touch your money.

_One command · zero API keys · three real bank forms · works offline_
_github.com/mkaria2013/bolo-seva_

---

## The promise — one place: bank facts, the form, and the PDF

**Understand** what the account pays, what it costs, what the card charges —
each figure with the date it was published. **Fill** the bank's own official
form, only the boxes your service needs, every answer checked in code.
**Download** a print-ready PDF plus a plain-language summary sheet, with the
signature boxes deliberately empty.

Today those three things live in three different places: a bank's website, a
paper counter and a cyber cafe. The person who needs them most can read none of
them.

---

## 1 · Rameshbhai has come to open an account

- He farms two acres outside Ahmedabad. He speaks Gujarati and reads a little.
- He cannot read English block capitals, and he writes Gujarati slowly.
- He is holding a 20-page form with 47 boxes, and a queue behind him.
- He does not know which boxes apply to him, and nobody at the counter has time to explain.

> "I can tell you everything the form asks. I just cannot write it the way it
> wants to be written."

He does not need a portal. He needs a listener.

---

## 2 · The problem — it does not fail at the bank, it fails at the form

A Bank of Baroda account opening form runs 20 pages. Labels in English. Names in
character boxes, one letter to a box, block capitals only.

- They pay an agent 100 to 200 rupees,
- or lose a day's wage queueing,
- or hand their Aadhaar number to a stranger to write for them.

**One wrong box means rejection.** The bank is not the barrier. The paperwork is.

---

## 3 · It is bigger than opening an account

**60% of 244 surveyed households in Jharkhand had at least one frozen bank
account.** A second survey in Latehar found nearly 40% of 72 households.

The RBI has told banks to urgently reduce inoperative and frozen accounts and to
report the numbers every quarter. It named the cause: a large pendency of KYC
updation. The account freezes because a form was not re-submitted.

**The form behind those frozen accounts is the CKYC declaration.** Bolo Seva
already maps it.

---

## 4 · Who has the problem

- **Farmers and daily-wage workers** — a day's wage at stake for every trip
- **Women opening a scheme account** — more than half of Jan Dhan accounts are theirs
- **Elderly pensioners** — asked yearly to prove to a form that they are alive
- **Parents of a minor** — nobody tells them the guardian section exists
- **Bank mitras and CSP operators** — they fill these forms all day, by hand
- **Anyone who has moved** — a changed address means a fresh KYC form

---

## 5 · How many

| Scale | Figure | As of |
|---|---|---|
| Jan Dhan accounts | 59.09 crore | 19 Aug 2026 |
| Rural and semi-urban | 45.95 crore (77.8%) | 19 Aug 2026 |
| Held by women | 32.92 crore (55.7%) | 19 Aug 2026 |
| Deposits in them | Rs 3.17 lakh crore | 19 Aug 2026 |

_Gujarat first. Our estimate, still to verify: about 30 lakh households in these
groups, each touching about three bank forms a year — roughly 90 lakh form-fills
a year, in one state, in one language._

---

## 6 · Why voice

- They already ask the cafe operator, the neighbour, the agent. We replace that helper, not the bank.
- Reading English and writing Gujarati script quickly are the two real barriers. Speaking is not.
- A 47-box form is intimidating. Forty short questions are not.
- It works for someone who cannot read at all. A screen-first product never will.

---

## 7 · How it works

1. **You speak** — in Gujarati. Hindi and English work too.
2. **It picks the form** — the bank and service you asked for.
3. **It explains the account** — interest, minimum balance, card fees, each with its date.
4. **It asks what matters** — only the boxes your service needs.
5. **It checks everything** — in code. Numbers read back digit by digit.
6. **You say yes. PDF out.**

> **The rule that makes it trustworthy:** a deterministic state machine chooses
> the next question. The language model never does.

---

## Steps 1 to 10, in detail

**Choose** — the agent lists the banks it has mapped and confirms the service
before touching a form. **Understand** — interest 2.50% a year, no minimum
balance, debit cards from Rs 125 to Rs 399 a year, each figure with its date.
**Fetch** — the bank's own URL first, hash-verified, falling back to the bundled
copy. **Scope** — 22 of 47 boxes for a minor's savings account; the rest stay
empty on purpose. **Converse** — one question at a time, with correction by
speech. **Check** — Verhoeff for Aadhaar, format for PAN and IFSC, and the name
measured against the real font so it fits its boxes. **Confirm** — every number
read back one digit at a time. **Read back** — section by section, then an
explicit yes, stored with its timestamp, language and transcript. **Output** —
one character to a cell, block capitals, the bank's pixels untouched, signature
empty. **Summary sheet** — every value in plain words, where to sign, what the
account costs, what to carry.

---

## 8 · The case nobody plans for: the customer is under 18

A scholarship account, a school account, a child's savings book. The customer is
a minor, and almost nothing on the form is addressed to them.

- A minor cannot operate the account. A guardian must.
- The guardian section is elsewhere on the form, and unlabelled as optional.
- The relationship, the guardian's own KYC and signature are all required.
- Get it wrong and the form comes back — after the scholarship deadline.

**What Bolo Seva does about it:** the moment a date of birth under 18 is
confirmed, the plan changes mid-conversation. The service switches to the
minor-and-guardian service, the guardian's details become required fields, and
what a minor cannot have — a cheque book, an international debit card — is not
offered. The rule lives in a JSON file, not in a model:
`age(dob) < 18 → switch service, require guardian, block the rest`.

---

## 9 · The rules nobody tells you

- **A nomination may name only one person.** Section 45ZA. Two names is a rejection.
- **A minor nominee needs an appointee.** An adult must be named to receive on their behalf.
- **A nominee cannot be an institution.** Not a trust, society or office-bearer.
- **No PAN means Form 60** — a separate declaration most people do not know exists.
- **CKYC wants the name exactly as the ID spells it.** The commonest reason a record is rejected.
- **A thumb impression needs two witnesses.** A signature does not.

---

## 10 · What we refuse to do

**Never:** log in to a bank · ask for or enter an OTP · submit anything to a bank
system · move or hold money · sign on the citizen's behalf · give financial
advice or rank products · store a password.

**Always:** signature, thumb and photo boxes left empty · an explicit spoken yes
before anything prints · Aadhaar masked everywhere but its own box · document
photos deleted the moment they are read · every figure with its date and source ·
every field map marked unverified until checked · the bank's page left
pixel-perfect.

---

## 11 · What is built

| | |
|---|---|
| **3** | real bank forms — unmodified, each with source URL and SHA-256 |
| **476** | tests passing — 433 backend, 43 browser |
| **Rs 0** | cost per form on the keyless path |
| **1** | command to run it |

_Verified, not assumed: from a fresh clone with no .env, both containers healthy,
the app on port 8080, a full Gujarati conversation to the final yes, and a filled
PDF downloaded. That is the judges' exact path, and it has been run._

---

## 12 · Why it is hard to copy

- **610** positions the scanner proposed on the 20-page form
- **14** curated by hand into a reviewed field map
- **6** placement bugs caught only by looking at the printed result

Positions are anchored to the label text, not to raw coordinates. Adding a bank
is a field map, not new code — the asset is the library of reviewed maps.

---

## 13 · How it stays trustworthy

The **state machine** decides what to ask next, in code. The **validators**
decide whether an answer is acceptable. The **field map** decides where ink goes.
The **language model** only hears a sentence and offers a value — it never
chooses the question, never produces a figure, never prints.

A test runs the same answers with the model on and off and asserts the field
order is identical.

---

## 14 · What it depends on

| Layer | First choice | Then | If everything fails |
|---|---|---|---|
| Speech in | Sarvam | OpenAI | Browser speech · no key |
| Speech out | Sarvam | OpenAI | Browser speech · no key |
| Understanding | OpenAI | Sarvam | Rule-based parsers |
| The form itself | Live from the bank | Hash-checked copy | No dependency |
| Product facts | Dated JSON packs | — | No model, no network |
| Filling the PDF | Local, ReportLab | — | No dependency at all |

**If every AI vendor doubled their price tomorrow,** the product still works and
still costs nothing per form.

---

## 15 · The risks we carry

- **Field maps unverified** against a printed branch copy.
- **Gujarati speech unproven** on our own data. The typed path works regardless.
- **Some forms are scans** and need OCR before they can be mapped.
- **Branch acceptance** at scale is not yet validated.
- **Forms get re-issued** — anchors survive small changes, a hash mismatch warns us.
- **We are not a bank** — we depend on banks publishing their forms publicly.

---

## 16 · Launch plan

1. **First 100 — bank mitras and CSP operators.** They fill these forms all day and are paid per account.
2. **Then the camps.** Jan Dhan drives, scholarship season, re-KYC camps.
3. **Then email.** The filled PDF lands in an inbox and goes to the branch.
4. **Then breadth.** One reviewed field map per new form, more banks, more languages.

**How it pays for itself:** a per-form fee from the operator who already charges
for this work, or from the bank, which pays today in rejected forms, repeat
visits and frozen accounts it must reopen.

---

## 17 · What comes next

**Fill it over a phone call.** No smartphone, no app, no internet. _Already in
the repo: the engine does not care what carries the audio._

**Upload any form. We map it.** Point it at a form we have never seen. _Already
in the repo: scripts/ingest_form.py did exactly this on a 20-page bank PDF._

---

## 18 · Where we are

**Bolo Seva removes the trip, the English, and most of the mistakes. The
signature is still yours.**

Next: verify the maps at a branch, pilot with ten bank mitras, measure time to a
submit-ready form and the first-time rejection rate.
