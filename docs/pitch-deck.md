# Bolo Seva

**You speak. We fill the bank's form.**

A Gujarati-first voice agent that fills real bank forms and hands back a print-ready PDF. You sign it. You submit it. We never touch your money.

_Working prototype · one command, no API keys_
_github.com/mkaria2013/bolo-seva_

---

## 1 · The problem — It does not fail at the bank. It fails at the form.

**A Bank of Baroda account opening form runs 20 pages.**

- Labels in English. Names in character boxes, one letter to a box, block capitals only.
- Someone who cannot read English capitals cannot fill it alone. Nor can someone who can speak Gujarati but not write it quickly.
- So they pay an agent 100 to 200 rupees, or lose a day's wage queueing, or hand their Aadhaar number to a stranger to write for them.
- One wrong box means rejection. Rejection means another trip, another day, another wage lost.

_The bank is not the barrier. The paperwork is. Nobody has built for the person holding the pen._

---

## 2 · The problem is bigger than opening — Accounts are being frozen over a form.

- The RBI has told banks to urgently reduce inoperative and frozen accounts, and to report the numbers every quarter.
- It flagged a large pendency of KYC updation as the cause: the account freezes because a form was not re-submitted.
- A survey of 244 households in Jharkhand found 60% had at least one frozen account. A second survey in Latehar found nearly 40% of 72 households.
- A national survey reported 59% of families found their bank bureaucratic and inefficient when trying to restore access.

> **The form behind those frozen accounts is the CKYC declaration.**
>
> Bolo Seva already maps it. It is one of the three real bank forms in the prototype today.
> The RBI has asked banks to run special re-KYC camps. That is a queue of people with exactly the problem we solve, standing in one place.

_Figures as reported in press coverage of RBI directives and independent surveys, 2024-2026._

---

## 3 · Who it is for — The people the forms were not written for.

- Farmers and daily-wage workers opening or re-verifying an account.
- Women opening an account for a scheme payment.
- Elderly pensioners who must prove they are alive to a form.
- Parents opening a minor's account for a scholarship.
- Bank mitras and CSP operators who fill these forms all day, by hand, for other people.

| Scale | Figure | As of |
|---|---|---|
| Jan Dhan accounts | 59.09 crore | 19 Aug 2026 |
| Of those, rural and semi-urban | 45.95 crore  (77.8%) | 19 Aug 2026 |
| Of those, held by women | 32.92 crore  (55.7%) | 19 Aug 2026 |
| Deposits in those accounts | Rs 3.17 lakh crore | 19 Aug 2026 |

_PMJDY figures as reported from PIB data. Gujarat first, then the Gujarati-speaking diaspora, then Hindi. Our own estimate, still to verify: about 30 lakh households in these groups in Gujarat, touching about 3 bank forms a year each._

---

## 4 · The solution — Talk. The form fills itself. You sign it.

- 1.  You say what you need, in Gujarati. Hindi and English work too.
- 2.  Bolo Seva fetches the bank's own official PDF, and says whether it came from the bank just now or from its verified bundled copy.
- 3.  It tells you what you are opening: the interest, the minimum balance, what each debit card costs a year, each with the date it was published.
- 4.  It asks one question at a time and fills only the boxes your service needs. A minor's savings account needs 22 of the form's 47 boxes. The other 25 stay empty.
- 5.  Every answer is checked in code. Every number is read back digit by digit.
- 6.  It reads the whole form back. Only after an explicit spoken yes does it produce the PDF, with a summary sheet showing every value and every place you must sign.

> **What the user is left holding**
>
> A printed form, filled in block capitals, with the signature boxes deliberately empty, and a plain-language sheet saying what was written, what it costs, and what to carry to the branch.

---

## 5 · Why voice — People already ask for help out loud.

- They ask the cafe operator, the neighbour, the agent. We replace that helper, not the bank.
- Reading English and writing Gujarati script quickly are the two real barriers. Speaking is not.
- A 30-field form is intimidating. Thirty short questions are not.
- It works for someone who cannot read at all. A screen-first product never will.
- Without voice this is one more portal with a Gujarati label on it.

> મારે કિરણભાઈને દોઢ લાખ મોકલવા છે.
>
> — One sentence. The agent then fills a NEFT slip: name, bank, branch, IFSC, account number, and the amount in both figures and words.

---

## 6 · What is built — A working prototype, not a mock-up.

- Four form packs. Three are real Bank of Baroda PDFs, unmodified, each recorded with its source URL and SHA-256: the individual account opening form, the CKYC declaration, and the NEFT / RTGS paying slip.
- One command from a clean clone: docker compose up --build, then open localhost:8080.
- It runs end to end with zero API keys. Speech falls back to the browser's own engine, understanding falls back to rule-based parsers, and the PDF is produced locally.
- 433 backend tests and 43 frontend tests pass.

> **Verified, not assumed**
>
> From a fresh clone with no .env file: both containers healthy, the app served on port 8080, a full Gujarati conversation from greeting to the final yes, and a downloadable filled PDF with the signature boxes empty.

---

## 7 · Why it is hard — Bank forms are character boxes, not web forms.

- A bank PDF has no form fields. It is lines and boxes. To fill one you must find the label, measure the cell pitch, and write one character per cell.
- We built the scanner: it reads label anchors and measures runs of vertical rules to find character combs. It proposed 610 positions on the 20-page form; we curated the ones one service needs.
- Positions are anchored to the label text, not to raw coordinates, so a re-issued PDF does not silently break the map.
- Rendering the filled form and looking at it caught six placement bugs that no test would have caught.

> **Why this compounds**
>
> Adding a bank is one reviewed field map, not new code. The engine, the validators, the language work and the PDF pipeline are already there. The asset we are building is the library of verified maps, and it gets harder to copy with every form.

---

## 8 · Why it is trustworthy — The model never decides anything that matters.

- A deterministic state machine chooses the next question. The language model never does. A test proves the field order does not change when the model is switched on.
- Validation is code, not judgement: the Verhoeff checksum for Aadhaar, PAN and IFSC formats, mobile numbers, dates, and whether a name physically fits its boxes.
- Interest rates and card fees come from dated JSON packs with a source URL. The model may rephrase them. It may never produce a number. A fact we do not have makes the agent say so.
- A preflight check refuses to produce a form that a clerk would reject: a missing value, a value too long for its box, or a tick in the wrong place.

_This is the difference between a demo and something a person can hand to a bank._

---

## 9 · What we refuse to do — The limits are the product.

- We never log in to a bank. We never ask for or enter an OTP. We never submit anything to any bank system. No money moves through Bolo Seva.
- Signature, thumb impression and photo boxes are always left empty. The citizen signs the printed form themselves.
- Nothing is produced without an explicit spoken yes, stored with its timestamp, its language and the original transcript.
- Aadhaar is masked everywhere except the one box on the form that legitimately needs it. Document photos are deleted the moment they are read.
- No financial advice. We state published terms with their date and show two products side by side. We refuse to say which is better.

---

## 10 · What it depends on — Every dependency has a fallback. The core has none.

| Layer | First choice | Then | If everything fails |
|---|---|---|---|
| Speech in | Sarvam | OpenAI | Browser speech. Free, no key. |
| Speech out | Sarvam | OpenAI | Browser speech. |
| Understanding | OpenAI | Sarvam | Rule-based parsers. |
| The form itself | Live from the bank | Bundled, hash-checked | No dependency. |
| Product facts | Dated JSON packs | — | No model. No network. |
| Filling the PDF | Local, ReportLab | — | No dependency at all. |

> **If every AI vendor doubled their price tomorrow**
>
> The product still works. The keyless path costs nothing per form, because the state machine already knows each field's type, so a rule-based parser is genuinely enough. Keys buy better speech, not the product.

---

## 10 · continued — The risks we actually carry.

- Our field maps are not yet checked against a printed branch copy. Every field is marked unverified and the user is shown a warning on the summary sheet.
- Gujarati speech recognition with local accents, code-mixing and background noise is unproven on our own data. The typed path works regardless.
- Some bank forms are image-only scans with no text layer. Those need OCR before we can map them. We found one in testing and said so rather than faking it.
- Whether a branch accepts a printed pre-fill at scale is not yet validated. That is the first thing the pilot measures.
- A bank re-issues a form: anchors survive small changes, and a SHA-256 mismatch warns us that the map needs review.

_We would rather name these than be asked about them._

---

## 11 · Launch plan — Start with the people who fill these forms for a living.

- First 100 users: bank mitras, business correspondents and CSP operators. They fill these forms all day and are paid per account opened. We make them faster, so they are our distribution, not our competition.
- Then the camps: Jan Dhan drives, scholarship season, and the re-KYC camps the RBI has asked banks to run. A queue of people with our exact problem, in one room.
- Then WhatsApp. A filled PDF is a shareable object. The person who receives one asks where it came from.
- Then breadth: one reviewed field map per new bank form, more languages, and back to civic forms when those portals publish documents instead of logged-in web flows.

> **How it pays for itself**
>
> A per-form fee paid by the operator who already charges for this work, or by the bank, which pays today in rejected forms, repeat visits and frozen accounts it must reopen. The keyless path costs us nothing to run, so the unit economics start positive.

---

## 12 · Where we are — What is true today.

- Works today: Gujarati voice and typing, three real bank forms, service-aware filling, validation in code, digit-by-digit confirmation, read-back, spoken confirmation, and a downloadable filled PDF with a plain-language summary sheet.
- Runs today: one command, no keys, verified from a clean clone.
- Next: verify the field maps against printed forms at a branch, pilot with ten bank mitras, measure time to a submit-ready form and the first-time rejection rate.

> **The one line we want remembered**
>
> Bolo Seva removes the trip, the English, and most of the mistakes. The signature is still yours.

---
