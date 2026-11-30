# Bolo Seva

**You speak. We fill the bank's form.**

A Gujarati-first voice agent that fills real bank forms and hands back a
print-ready PDF. You sign it. You submit it. We never touch your money.

_One command · zero API keys · three real bank forms_
_github.com/mkaria2013/bolo-seva_

---

## 1 · The problem — It does not fail at the bank. It fails at the form.

A Bank of Baroda account opening form runs 20 pages. Labels in English. Names in
character boxes, one letter to a box, block capitals only.

- They pay an agent 100 to 200 rupees,
- or lose a day's wage queueing,
- or hand their Aadhaar number to a stranger to write for them.

**One wrong box means rejection.** Rejection means another trip, another day,
another wage lost. The bank is not the barrier. The paperwork is.

---

## 2 · It is bigger than opening an account

**60% of 244 surveyed households in Jharkhand had at least one frozen bank
account.** A second survey in Latehar found nearly 40% of 72 households.

The RBI has told banks to urgently reduce inoperative and frozen accounts, and
to report the numbers every quarter. It named the cause: a large pendency of KYC
updation. The account freezes because a form was not re-submitted.

**The form behind those frozen accounts is the CKYC declaration.** Bolo Seva
already maps it. The RBI has asked banks to run re-KYC camps — a queue of people
with exactly our problem, in one room.

---

## 3 · Who it is for

| Scale | Figure | As of |
|---|---|---|
| Jan Dhan accounts | 59.09 crore | 19 Aug 2026 |
| Rural and semi-urban | 45.95 crore (77.8%) | 19 Aug 2026 |
| Held by women | 32.92 crore (55.7%) | 19 Aug 2026 |

- Farmers and daily-wage workers opening or re-verifying an account
- Women opening an account for a scheme payment
- Elderly pensioners who must prove to a form that they are alive
- Parents opening a minor's account for a scholarship
- Bank mitras and CSP operators who fill these forms all day, by hand

_Gujarat first. Our estimate, still to verify: about 30 lakh households in these
groups in Gujarat, each touching about three bank forms a year — roughly 90 lakh
form-fills a year, in one state, in one language._

---

## 4 · How it works

1. **You speak.** In Gujarati. Hindi and English work too. Or type, if the room is noisy.
2. **It fetches the form.** The bank's own official PDF, live or from a hash-verified copy.
3. **It explains the account.** Interest, minimum balance, what each card costs — each with its date.
4. **It asks, one box at a time.** Only the boxes your service needs. A minor's account needs 22 of 47.
5. **It checks every answer.** In code, not by guesswork. Numbers read back digit by digit.
6. **You say yes. PDF out.** Read-back first. Then a printable form and a plain-language summary.

> **The rule that makes it trustworthy:** a deterministic state machine chooses
> the next question. The language model never does. A test proves the field order
> does not change when the model is switched on.

---

## 5 · What the user is left holding

- **One character to a cell.** The scanner measures the real cell pitch, so print lands inside the boxes.
- **Only the boxes you need.** The other 25 of the form's 47 stay empty, on purpose.
- **A summary sheet on top.** Every value in plain words, where to sign, what it costs, each figure with its date.
- **Signature and photo never touched.** We print data. The citizen signs the paper.

---

## 6 · What is built

| | |
|---|---|
| **3** | real bank forms — account opening, CKYC, NEFT slip, unmodified, each with source URL and SHA-256 |
| **476** | tests passing — 433 backend, 43 browser |
| **Rs 0** | cost per form on the keyless path |
| **1** | command to run it |

_Verified, not assumed: from a fresh clone with no .env, both containers healthy,
the app on port 8080, a full Gujarati conversation to the final yes, and a filled
PDF downloaded._

---

## 7 · Why it is hard to copy

- **610** positions the scanner proposed on the 20-page form
- **14** curated by hand into a reviewed field map
- **6** placement bugs caught only by looking at the printed result

Positions are anchored to the label text, not to raw coordinates, so a re-issued
PDF does not silently break the map. Adding a bank is a field map, not new code —
the asset is the library of verified maps, and it compounds.

---

## 8 · What it depends on

| Layer | First choice | Then | If everything fails |
|---|---|---|---|
| Speech in | Sarvam | OpenAI | Browser speech · no key |
| Speech out | Sarvam | OpenAI | Browser speech · no key |
| Understanding | OpenAI | Sarvam | Rule-based parsers |
| The form itself | Live from the bank | Hash-checked copy | No dependency |
| Product facts | Dated JSON packs | — | No model, no network |
| Filling the PDF | Local, ReportLab | — | No dependency at all |

**If every AI vendor doubled their price tomorrow,** the product still works and
still costs nothing per form. The state machine already knows each field's type,
so rule-based parsing is genuinely enough. Keys buy better speech, not the product.

---

## 9 · The risks we carry

- **Field maps unverified.** No branch has checked our maps against a printed form. Every field is marked unverified and the user is warned.
- **Gujarati speech unproven.** Accents, code-mixing and noise are untested on our own data. The typed path works regardless.
- **Some forms are scans.** One 20-page form we were given is image-only. It needs OCR before it can be mapped. We said so rather than faking it.
- **Branch acceptance.** Whether a clerk accepts a printed pre-fill at scale is the first thing the pilot measures.

---

## 10 · Launch plan

1. **First 100 — bank mitras and CSP operators.** They fill these forms all day and are paid per account. We make them faster, so they are distribution, not competition.
2. **Then the camps.** Jan Dhan drives, scholarship season, and the re-KYC camps the RBI has asked banks to run.
3. **Then email.** The filled PDF lands in an inbox. The operator sends it to the branch, and the applicant keeps a copy they can print anywhere.
4. **Then breadth.** One reviewed field map per new form, more banks, more languages, then back to civic forms.

**How it pays for itself:** a per-form fee from the operator who already charges
for this work, or from the bank, which pays today in rejected forms, repeat
visits and frozen accounts it must reopen. The keyless path costs us nothing to
run, so the unit economics start positive.

---

## 11 · What comes next

**Fill it over a phone call.** No smartphone. No app. No internet. The user
dials a number and talks, and the same agent answers. This is the version that
reaches the person who cannot use an app at all.

_Already in the repo: the engine does not care what carries the audio. A
WebSocket carries it today; a telephony line is one more transport in front of
the same state machine._

**Upload any form. We map it.** Point it at a form we have never seen — another
bank, an insurer, a school. The scanner reads the labels and the character cells
and proposes the field map for review.

_Already in the repo: scripts/ingest_form.py did exactly this on a 20-page bank
PDF — 610 positions proposed, curated into a working map. Today we run it.
Tomorrow the user does._

**And then:** more banks, one reviewed field map at a time. More languages,
because the parsers are per language and the state machine is not. Status
updates by voice. And back to civic forms, the day those portals publish
documents instead of logged-in web flows.

---

## 12 · Where we are

**Bolo Seva removes the trip, the English, and most of the mistakes. The
signature is still yours.**

Works today: Gujarati voice and typing · three real bank forms · validation in
code · digit-by-digit confirmation · read-back and a spoken yes · filled PDF with
a summary sheet · one command, no keys.

Next: verify the maps at a branch, pilot with ten bank mitras, measure time to a
submit-ready form and the first-time rejection rate.
