# Work Orders — Bolo Seva

Written in ASD-STE100 Simplified Technical English.
Read [PLAN.md](../PLAN.md) for the design. This document tells each person what to do.

**Scope of this document: development of the agent only.**
The video, the pitch deck and the documents are not in these work orders.
The hackathon rules still ask for a video and a deck. Somebody must do that work outside this plan.
PLAN.md section 14 keeps the shot list and the deck headings for that person.

**Submission date: 30 November, 23:59. Code freeze: 30 November, 20:00.**

**Revised 30 November: section 6 (Person A) only.**
Section 6 now holds a cut bucket of 11 tasks for the final day.
Sections 7, 8 and 10 still show the original two-day schedule. Those blocks are past.
Person B and Person C must cut their own buckets the same way.


---

## 1 Purpose

This document divides the development work between three persons.
Each person works alone on their own files.
No two persons change the same file.
The contracts in section 5 connect the three parts.

**Load: each person has 32 tasks. Each person has 6 work blocks.**

---

## 2 Language rule

Write all internal text in Simplified Technical English.
Internal text includes: commit messages, code comments, task notes and agent instructions.
Use these rules:

1. Write one instruction in one sentence.
2. Use a maximum of 20 words in an instruction sentence.
3. Use the active voice. Write "Person A writes the test". Do not write "The test is written".
4. Use the imperative for instructions. Write "Run the test".
5. Use the simple present tense.
6. Use one word for one meaning. Do not use synonyms.
7. Use "make sure" and not "ensure". Use "about" and not "approximately".
8. Write a maximum of 6 sentences in one paragraph.

User text in the application is different.
The application speaks Gujarati, Hindi and English to the user.
The STE rule does not apply to that text.

---

## 3 Roles

The split uses three areas. Each area has one clear border.

| Person | Area | The rule for the border |
|---|---|---|
| **A** | Server platform, documents and providers | A owns all server code that does not decide what to say. |
| **B** | Conversation engine | B owns all code that decides what to say next. |
| **C** | Browser application | C owns all code that the user sees or hears. |

| Person | Blocks | Tasks |
|---|---|---|
| A | 6 | 32 |
| B | 6 | 32 |
| C | 6 | 32 |

Person A has the highest risk. Person A starts first.
Person B writes the most logic. Person B needs little from the other persons.
Person C owns the integration test. Person C runs the fresh-clone test in Blocks 3, 4 and 6.

### What changed from the first version

The first version gave Person B 34 tasks and Person C 33 tasks. That load was not equal.
These tasks moved:

1. The speech provider router and the Sarvam and OpenAI speech clients moved from C to A.
   These parts are server code. They use the same fallback shape as `forms/source.py`, which A owns.
2. The WebSocket server moved from C to A. It is server plumbing. C keeps the browser client.
3. The product packs and `products/facts.py` moved from B to A.
   A already writes packs with a source and a date. A product pack is a pack.
4. The stage timings log moved from A to C. C already shows the times on the Admin page.
5. The Bank of Baroda pack moved to the backlog in section 13.

---

## 4 Rules for all persons

1. Commit your work every 45 minutes. Use a clear message.
2. Push to your own branch. Open a pull request into `main`.
3. Never commit a key. Never commit a real document of a person.
4. Never put a real Aadhaar number or a real PAN in a file.
5. Put team material in `reference/`. Git ignores this folder.
6. The application must start with no keys. Do not break this rule.
7. If a part needs a key, show the text "key not set". Do not stop the application.
8. Run `pytest` before you push. All tests must pass.
9. If you block another person, tell the team at once. Do not wait for the sync point.
10. Do not change a file that another person owns. Ask that person.
11. Do not change a contract in section 5 after 28 November, 22:00.
12. Do not start a backlog task from section 13 before Block 6.

---

## 5 Contracts — freeze these first

Person A writes these files in Block 1. The team then freezes them.
Person B and Person C write code against these contracts.
This step lets the three persons work at the same time.

### 5.1 The mock form pack

Person A makes a small test form pack first. The real SBI pack comes later.

```
backend/app/form_packs/mock_demo_form/
  form.pdf          # a 1-page PDF that Person A generates, with 6 labelled boxes
  source.json
  fieldmap.json     # 6 fields: full_name, dob, mobile, pan, amount, gender
  services.json     # one service: "demo", which needs 4 of the 6 fields
  rules.json        # one rule: age under 18 needs a guardian name
```

Person B and Person C use this pack until the SBI pack works.
The mock pack makes nobody wait.

### 5.2 Field types

Use these type names only. Do not add a new type without a team decision.

| Type | Canonical value | Example |
|---|---|---|
| `text` | string, as spoken | `"રમેશભાઈ પટેલ"` |
| `name` | string, plus a Latin capital form | `"RAMESHBHAI PATEL"` |
| `date` | ISO 8601 string | `"1991-04-17"` |
| `mobile_in` | 10 digits, string | `"9876543210"` |
| `aadhaar` | 12 digits, string, masked in all logs | `"XXXXXXXX9012"` |
| `pan` | 10 characters, upper case | `"ABCDE1234F"` |
| `ifsc` | 11 characters, upper case | `"SBIN0001234"` |
| `pincode` | 6 digits, string | `"380015"` |
| `inr_amount` | integer, rupees | `150000` |
| `enum` | the option code, not the label | `"farmer"` |
| `bool` | true or false | `true` |

### 5.3 REST endpoints

| Method | Path | Returns | Owner |
|---|---|---|---|
| GET | `/api/health` | `{"ok": true}` | A |
| GET | `/api/status` | each capability, and its source | A |
| GET | `/api/forms` | the list of form packs | A |
| GET | `/api/forms/{form_id}` | the field map and the service list | A |
| GET | `/api/products/{product_id}` | the product facts | A |
| POST | `/api/sessions` | a new session id | B |
| GET | `/api/sessions/{id}` | the session state and all field values | B |
| POST | `/api/sessions/{id}/turn` | one agent turn from typed text | B |
| POST | `/api/sessions/{id}/documents` | the fields that the OCR step found | A |
| POST | `/api/sessions/{id}/render` | the filled PDF | A |

### 5.4 The turn request and the turn response

Person B owns this shape. Person C sends and reads it.

```json
// POST /api/sessions/{id}/turn
{"text": "દોઢ લાખ", "language_hint": "gu-IN", "source": "typed"}
```
```json
// response
{
  "state": "FILLING",
  "language": "gu-IN",
  "agent_text": "આખા કુટુંબની વર્ષની કુલ આવક દોઢ લાખ. બરાબર?",
  "current_field": "annual_income",
  "form_updates": [{"field_id": "annual_income", "value": 150000, "source": "typed"}],
  "progress": {"filled": 5, "required": 22, "skipped": 25},
  "needs_confirm": true,
  "error": null
}
```

### 5.5 WebSocket events

Person A owns the WebSocket server. Person C owns the browser client.
Person B gives the turn result to the server.
The event names must not change.

`partial_transcript`, `final_transcript`, `language_change`, `agent_text`,
`form_update`, `state_change`, `audio_chunk`, `provider_used`, `error`

Each event has this shape: `{"event": "<name>", "data": {...}}`

### 5.6 The field map schema

Person A owns this schema. PLAN.md section 5 shows the full example.
These keys are mandatory: `id`, `page`, `placement`, `render`, `verified`.
The `placement.type` value is one of: `acroform`, `comb`, `line`, `checkbox_group`, `region`.

### 5.7 The orchestrator call — the border between B and A

Person A calls one function. Person B writes it.

```python
# backend/app/agent/orchestrator.py  — owned by B
def run_turn(session_id: str, text: str, language_hint: str | None, source: str) -> TurnResult: ...
```

Person A does not read the state machine. Person A calls `run_turn` and sends the result.
Person B does not touch the audio path. Person B returns text and a field list.

---

## 6 Work order — Person A (Server platform, documents and providers)

**Revised on 30 November. This replaces the first version of this section.**

### 6.1 Status

Block 1 is complete. Person A finished 6 tasks of 32. 26 tasks are open.
Today is 30 November. The submission closes at 23:59 tonight.
Person A cannot finish 26 tasks today. This section cuts the work to 11 tasks.

Done in Block 1:

| ID | Task | Evidence |
|---|---|---|
| A1.1 | The mock form pack | `form_packs/mock_demo_form/`, `scripts/make_mock_form.py` |
| A1.2 | The contract models | `forms/models.py`, 603 lines, 40 models |
| A1.3 | The container files | `docker-compose.yml`, `backend/Dockerfile`, `nginx/` |
| A1.4 | The health and status paths | `main.py`, `api/status.py` |
| A1.5 | `.env.example` | present at the repository root |
| A1.6 | The contract freeze | Person B and Person C both build against section 5 |

### 6.2 The one gap that stops the demo

The application has no PDF output. These files do not exist:
`filler.py`, `preflight.py`, `api/pdf.py`.

Person B gives a complete and confirmed form. Person C shows it on the screen.
Nobody can download it. The product promise is a filled PDF.
Tier 1 below closes this gap. Nothing else in Person A's bucket matters as much.

### 6.3 Tier 1 — must do (5 tasks, about 3 hours)

Do these in this order. Each one builds on the last.

| ID | Task | Done test |
|---|---|---|
| A2.5 | Write `forms/filler.py`. Draw the values on the PDF with ReportLab. Merge with pypdf. | A filled mock PDF opens, and each value sits inside its box. |
| A2.5a | Support the four placement types: `comb`, `line`, `checkbox_group` and `region`. | One character goes in each comb cell. One tick box gets the mark. |
| A3.3 | Skip each field with `render.leave_blank`. | The signature box of the mock form stays empty. |
| A3.1 | Write `forms/preflight.py`. Block the render when a required value is absent. | A missing value gives a clear reason, not a broken PDF. |
| A3.5 | Write `api/pdf.py` for `POST /api/sessions/{id}/render`. Add the router to `main.py`. | The browser downloads the filled PDF. |

Use the two hooks that Person B left for this work:

```python
from app.agent.orchestrator import get_session_values, is_confirmed
```

`is_confirmed` must gate the render. Never render an unconfirmed form.
Never write the result of `get_session_values` to a log. It holds the full Aadhaar.

### 6.4 Tier 2 — do next (5 tasks, about 3 hours)

| ID | Task | Done test | Note |
|---|---|---|---|
| A3.2 | Add the text width check. Use `reportlab.pdfbase.pdfmetrics.stringWidth`. | A long name fails the check before the render step. | Part of preflight. |
| A3.4 | Write the cover sheet page. List each value and each signature place. | The cover sheet opens as page 1 of the download. | See the font problem below. |
| A6.1 | Write the three product packs as JSON. | Each fact has a `source_url` and an `as_of` date. | **Person B waits for this.** |
| A6.2 | Write `products/facts.py`. Add the staleness check. | An old pack gives a warning flag. | **Person B waits for this.** |
| A6.3 | Map each debit card variant to its form field. | A card choice ticks the correct box. | Needs A6.1. |

**A6.1 and A6.2 block Person B.** Person B cannot write the `EXPLAIN_PRODUCT` state
without `products/facts.py`. Ask Person B when they need it. If Person B starts that
state today, move A6.1 and A6.2 into Tier 1.

**The font problem.** The repository holds no font file. The Dockerfile installs no font.
ReportLab cannot draw Gujarati text with a built-in font.
Write a font resolver. Look for Noto Sans Gujarati in the known system paths.
If no font is found, print the English label only and add a note to the cover sheet.
Do not stop the render. Do not add a 20 MB font file to the repository today.

### 6.5 Tier 3 — one real bank form, only if a PDF arrives

The claim "it fills the bank's own official form" needs one real PDF.
The repository has none. `reference/forms/` is empty.

**Decision, due 2 hours after this re-plan:**
Somebody must put one official PDF in `reference/forms/`.
Use Form DA-1, at `https://retail.onlinesbi.sbi/sbi/downloads/da1.pdf`.
DA-1 is short, it has a text layer, and its address is stable.
Do not use the SBI 9-page account opening form today. It is too slow to map.

If the PDF arrives, do these 4 tasks (about 3 hours):

| ID | Task | Done test |
|---|---|---|
| A2.1 | Write `scripts/ingest_form.py`. Find the AcroForm fields of the PDF. | The script prints the field names, or reports that there are none. |
| A2.2 | Add text extraction with pdfplumber. Print each label and its box. | The script prints the labels of DA-1. |
| A2.4 | Write `fieldmap.json` for DA-1. Check each field by hand. | The map covers each box that the nomination needs. |
| A2.6 | **Open the filled DA-1 and look at it.** | No text sits outside a box. No text sits on a label. |

Add `pdfplumber==0.11.5` to `requirements.txt` for A2.2.

**If no PDF arrives by the cutoff, stop Tier 3.** Ship with the specimen form.
Then change the README. Say that the pipeline fills a specimen form today, and that
a real pack needs one reviewed field map. Do not claim a real bank form that is absent.

### 6.6 Dropped today — moved to the backlog in section 13

| ID | Task | Why it is dropped |
|---|---|---|
| A4.1 | The live fetch in `source.py` | It adds no value to the demo. `FormDetail.form_source` already reports "bundled". |
| A4.2 | The SHA-256 report | `pack.py` has `sha256_of` already. The report is cosmetic. |
| A4.3 | The DA-1 pack as a second form | Tier 3 makes DA-1 the first real form, not the second. |
| A4.4 | The Form 15G pack | One real form is enough for tonight. |
| A4.5 | The multi-form bundle | It needs two real forms. |
| A5.1 | The provider router | The judges run with no keys. The browser speech path needs no router. |
| A5.2 | The Sarvam speech client | Same reason. `/api/status` must report "key not set". |
| A5.3 | The OpenAI speech client | Same reason. |
| A5.4 | The provider fallback | It has nothing to fall back between today. |
| A5.5 | `ws/voice.py` | **Ask Person C first.** Person C drives the turn over REST in `lib/api.ts`. If Person C does not read the WebSocket, this file is dead weight. |
| A6.4 | The OCR reader | It needs a vision key for real value. |
| A6.5 | The image delete step | It needs A6.4. |

### 6.7 The order of work today

| Order | Work | Hours | Stop rule |
|---|---|---|---|
| 1 | Tier 1, all five tasks | 3 | Do not start Tier 2 until the mock PDF downloads. |
| 2 | Ask Person B about `facts.py`. Ask Person C about the WebSocket. | 0.2 | Two questions. Do not wait for the sync point. |
| 3 | Tier 2, A6.1 and A6.2 first if Person B waits | 3 | — |
| 4 | Tier 3, only if a real PDF arrived | 3 | Stop at 19:00 whatever the state. |
| 5 | Fix defects. Help Person C with the fresh-clone test. | 1 | — |

**Code freeze: 20:00. After 20:00, change no code.**
Commit every 45 minutes. Push to a branch. Open a pull request into `main`.

## 7 Work order — Person B (Conversation engine) — 32 tasks

You own every decision about what the agent says next.
Start with the validators. They need nothing from Person A.

### Block 1 — 28 November, evening (6 tasks)

| ID | Task | Done test |
|---|---|---|
| B1.1 | Write the validators: `pan`, `aadhaar` (Verhoeff), `mobile_in`, `ifsc`, `pincode`, `date`, `age`. | `pytest` passes for each validator. |
| B1.2 | Write a unit test for each validator. Test a good value and a bad value. | Each test file has a minimum of 4 cases. |
| B1.3 | Write the Gujarati digit map and the Devanagari digit map. | `"૧૫૦૦૦૦"` gives `150000`. |
| B1.4 | Write the amount parsers for `gu`, `hi` and `en`. Use the examples in PLAN.md section 8. | `"દોઢ લાખ"` gives `150000`. `"ढाई लाख"` gives `250000`. |
| B1.5 | Write the mobile number parser. Remove the spaces, the `+91` prefix and the `0` prefix. | A spoken group of digits gives 10 digits. |
| B1.6 | Write the enum matcher. Match a spoken label to its option code in three languages. | "ખેડૂત" and "किसान" both give `farmer`. |

### Block 2 — 29 November, morning (6 tasks)

| ID | Task | Done test |
|---|---|---|
| B2.1 | Write `language/translit.py`. Change a Gujarati name to Latin capitals. | `"રમેશભાઈ પટેલ"` gives `"RAMESHBHAI PATEL"`. |
| B2.2 | Write `language/detect.py`. Use the Unicode block of the text. | Gujarati text gives `gu-IN`. Devanagari text gives `hi-IN`. |
| B2.3 | Write `language/session_language.py`. Use the policy in PLAN.md section 6A. | A full Hindi sentence changes the language on the next turn. |
| B2.4 | Add the short-answer guard. A name, a digit or "ok" is not a language signal. | A Latin name does not change the language. |
| B2.5 | Write `agent/planner.py`. Read `services.json`. Return the required field list. | The demo service returns 4 fields and not 6. |
| B2.6 | Write `agent/state_machine.py`. Use the states in PLAN.md section 6. | The machine asks the next empty required field. |

### Block 3 — 29 November, afternoon (6 tasks)

| ID | Task | Done test |
|---|---|---|
| B3.1 | Write `agent/orchestrator.py`. Write `run_turn` from section 5.7. | A typed answer fills one field. |
| B3.2 | Add the rule-based extraction. Use the field type to choose a parser. | A typed date fills a `date` field with no model call. |
| B3.3 | Add the yes and no reader for Gujarati, Hindi and English. | "હા", "हाँ" and "yes" all give yes. |
| B3.4 | Add the global intents: correction, repeat, help and stop. | "ના, મોબાઇલ નંબર ખોટો છે" moves to the mobile field. |
| B3.5 | Add the language change intent. | "हिंदी में बोलो" changes the language and keeps it. |
| B3.6 | Add the digit-by-digit confirmation for `mobile_in`, `aadhaar` and `pan`. | The agent speaks each digit and waits for a yes. |

### Block 4 — 29 November, evening (5 tasks)

| ID | Task | Done test |
|---|---|---|
| B4.1 | Add the retry limit. After 2 bad answers, offer the text box. | The third failure offers typed input. |
| B4.2 | Write `services.json` for the SBI form. Mark the fields that the service skips. | The service needs 22 fields and skips 25. |
| B4.3 | Write `rules.json`. Add the minor rule. An age under 18 adds the guardian section. | A 2016 date of birth adds the guardian fields. |
| B4.4 | Add the nominee rules. Allow one nominee only. A minor nominee needs an appointee. | A second nominee gets a refusal and the reason. |
| B4.5 | Add the read-back step. Read one section at a time. Ask for a change after each one. | The agent reads each section in the session language. |

### Block 5 — 29 November night or 30 November morning (5 tasks)

| ID | Task | Done test |
|---|---|---|
| B5.1 | Add the confirm step. Store the confirmation, its time, its language and its transcript. | The audit log holds the confirmation text. |
| B5.2 | Add the `EXPLAIN_PRODUCT` state. Read the facts from `products/facts.py`. | The agent speaks three facts, each with its date. |
| B5.3 | Add the `ASK_PRODUCT_FACT` intent. Return to the same field after the answer. | "વ્યાજ કેટલું?" answers, and the same field comes back. |
| B5.4 | Add the refusal to advise. Give the facts of two products side by side. | "કયું સારું?" gives facts and the refusal line. |
| B5.5 | Save the session state after each turn. | A page reload continues the same session. |

### Block 6 — 30 November, afternoon (4 tasks)

| ID | Task | Done test |
|---|---|---|
| B6.1 | Write the LLM path with OpenAI function calling. Use it for intent and extraction. | With a key, the model path works. With no key, the rule path works. |
| B6.2 | **Write a test that proves the field order does not change with the model.** | The same answers give the same field order in both paths. |
| B6.3 | Write the i18n strings for `gu`, `hi` and `en`. | No reply mixes two languages. |
| B6.4 | Fix each defect in your area. | No high defect stays open. |

**B6.2 protects the design. The model must never choose the next field.**

---

## 8 Work order — Person C (Browser application)

**Revised on 30 November. This replaces the first version of this section.**

### 8.1 Status

Person C finished 22 tasks of 32. 4 tasks are partly done. 6 tasks are open.
Today is 30 November. The code freeze is at 20:00.
This section cuts the open work to the tasks that change the demo.

Done:

| ID | Task | Evidence |
|---|---|---|
| C1.1 | The React application | `frontend/`, Vite, TypeScript strict, Tailwind. `npm run build` passes. |
| C1.2 | The fonts | Mukta Vaani, Baloo Bhai 2, Noto Sans Devanagari, IBM Plex Mono. Self-hosted, no network. |
| C1.3 | The home page | One large mic button and the language switch. No sideways scroll at 360 pixels. |
| C1.4 | The setup status panel | Reads `/api/status`. Shows each capability and its source. |
| C1.5 | The consent check box | The desk stays locked until the box is ticked. |
| C2.1 | The session page | `/desk`. The chat fills the screen; the form opens when the customer asks for it. |
| C2.2 | `FormViewer.tsx` | The mock form PDF shows with pdf.js. |
| C2.3 | The value layer | Each value shows inside its box, from the field map positions. |
| C2.4 | The fill animation | A new value inks into its box. The current box has a blue outline. |
| C2.5 | The progress bar | Counts a box only after the customer's "yes". |
| C2.6 | The text input box | Sends the text to `/api/sessions/{id}/turn`. Person B's engine drives the desk. |
| C3.2 | `browserSpeech` | `lib/speech.ts`. Hold the mic: Chrome turns Gujarati speech into text. |
| C3.6 | Fresh-clone test 1 | `docker compose up --build` from a clean copy. Both containers healthy. |
| C4.3 | The language badge | Shows the conversation language. The switch calls `POST /api/sessions/{id}/language`. |
| C4.4 | The form source chip | Says "Official link" or "Bundled copy". |
| C4.5 | Fresh-clone test 2 | 30 November. A full Gujarati conversation through nginx, to `RENDER_PDF`. |
| C5.1 | The product facts card | Each fact shows its date. Demo mode only, until Person B has the product state. |
| C5.2 | The staleness badge | Amber when a copy is older than 30 days. `lib/freshness.ts`, with tests. |
| C5.3 | The card variant chips | The fee and the daily limit. Demo mode only, same reason as C5.1. |
| C5.5 | The Admin page | `/admin`. Each provider, each API call with its time, and a session look-up. |
| C6.1 | The 360 pixel check | Each page passes. Use `?overflow=1` in development to check again. |
| C6.2 | `DocCapture.tsx` | The rear camera with a card outline. The photo stays on the device. Not yet tried on a real telephone. |

Without a server (a static host), the desk falls back to the scripted demo. The form still opens and fills.

### 8.2 Tier 1 — must do (5 tasks)

| ID | Task | Done test | Note |
|---|---|---|---|
| C4.2 | The PDF download | The browser downloads the filled mock PDF. | **The button is ready.** It calls `POST /api/sessions/{id}/render`. It works when Person A merges A3.5. Test it at once. |
| C6.3 | Fresh-clone test on a different computer | The main screen opens with one command. | Do this after A3.5 is in `main`. |
| C6.4 | Walk the full demo two times | The full path works two times without help. | Use Chrome on a laptop. Speak, do not tap. Then do it one time on a telephone. |
| C6.5 | Fix each defect in Person C's area | No high defect stays open. | Before 20:00. |
| C7 | Deploy the last `main` to the public demo link | The link opens the desk and fills the demo form. | `npx vercel deploy --prod` from `frontend/`. The link has no server, so it shows the demo mode. |

### 8.3 Tier 2 — only if Tier 1 is done before 18:00 (2 tasks)

| ID | Task | Done test | Note |
|---|---|---|---|
| C3.3 | The VAD switch | The mic stops by itself when the customer stops. | Push-to-talk works now and stays the default. |
| C4.1 | A separate Review page | A tap opens a field for a change. | The "All boxes" tab and the read-back already show every value. In live mode, the customer corrects by voice ("the mobile number is wrong"), and Person B's engine handles it. |

### 8.4 Dropped today — moved to the backlog in section 13

| ID | Task | Why it is dropped |
|---|---|---|
| C3.1 | `audio/recorder.ts`, 16 kHz PCM16 | It feeds the WebSocket. Person A dropped A5.5. The browser does the speech. |
| C3.4 (part) | Play the server's speech audio | No server speech provider today (A5.2 and A5.3 are dropped). The browser reads each reply aloud, and the mic stops it at once. This part is done. |
| C3.5 | The WebSocket client | Same reason as C3.1. The desk sends each turn over REST. |
| C5.4 | The stage times `stt_ms`, `detect_ms`, `llm_ms`, `tts_ms` | They come from the provider router (A5.1), which is dropped. The Admin page shows the time of each API call instead. |

### 8.5 Answer to Person A (A5.5)

**Person C does not read the WebSocket.** Drop `ws/voice.py`.
The desk sends each turn with `POST /api/sessions/{id}/turn`. The speech is in the browser.

### 8.6 The order of work today

| Order | Work | Stop rule |
|---|---|---|
| 1 | Watch for A3.5. Test the download at once. | — |
| 2 | Walk the demo two times (C6.4). Fix the defects (C6.5). | — |
| 3 | Fresh-clone test on a different computer (C6.3). | After A3.5 is in `main`. |
| 4 | Tier 2, only if there is time. | Stop at 19:00 whatever the state. |
| 5 | Deploy the public demo link (C7). | After the last merge. Before 20:00. |

**Code freeze: 20:00. After 20:00, change no code.**

---

## 9 File ownership

One person owns each path. Do not change a path that another person owns.

| Path | Owner |
|---|---|
| `docker-compose.yml`, `Dockerfile`, `nginx.conf`, `.env.example` | A |
| `backend/app/main.py`, `backend/app/config.py` | A |
| `backend/app/forms/**`, `backend/app/form_packs/**` | A |
| `backend/app/products/**`, `backend/app/product_packs/**` | A |
| `backend/app/providers/**` | A |
| `backend/app/ws/**` | A |
| `backend/app/ocr/**`, `backend/scripts/**` | A |
| `backend/app/api/forms.py`, `status.py`, `products.py`, `documents.py`, `pdf.py` | A |
| `backend/app/agent/**` | B |
| `backend/app/language/**`, `backend/app/validators/**` | B |
| `backend/app/db/**` | B |
| `backend/app/api/sessions.py` | B |
| `frontend/**` | C |
| `backend/tests/**` | the person who writes the code |
| `PLAN.md` | nobody changes it after 28 November |

Three borders need care:

1. **A and B meet at `run_turn`** in section 5.7. A calls it. B writes it. Neither reads the other side.
2. **A and C meet at the WebSocket events** in section 5.5. A sends. C reads. The names do not change.
3. **A and B meet at the product facts.** A writes the packs and `facts.py`. B reads the facts and speaks them.

---

## 10 Schedule and sync points

| Block | Time | End state |
|---|---|---|
| 1 | 28 Nov, evening | The application starts. The contracts are frozen. The mock pack works. |
| 2 | 29 Nov, morning | A real bank PDF fills correctly. The state machine runs. The form shows. |
| 3 | 29 Nov, afternoon | A full application completes by typed text. The audio path works. |
| 4 | 29 Nov, evening | Three forms work. The read-back works. The download works. |
| 5 | 29 Nov night or 30 Nov morning | The speech providers work. The product facts work. |
| 6 | 30 Nov, afternoon | The OCR step works. The Admin page works. The full path works two times. |

### Sync point

Hold a sync point at the end of each block. Use 10 minutes. Answer three questions:

1. What works now?
2. What blocks you?
3. Does the fresh clone still start with one command?

If answer 3 is "no", stop all other work. Fix it first.

### Cut line

The submission is valid after Block 4. Block 5 and Block 6 add quality.
If time runs out, submit the Block 4 state. Do not submit a broken state.

---

## 11 Subagent lanes

The coordinator model is Opus. The worker model is Sonnet.
The coordinator starts a maximum of 8 workers at the same time.
A worker does mechanical work. A worker does not make a design decision.

| Lane | Work | For person |
|---|---|---|
| 1 | Validators and their unit tests | B |
| 2 | Number parsers and the transliteration table | B |
| 3 | `services.json` and `rules.json` authoring from a written specification | B |
| 4 | Pydantic models from the contracts in section 5 | A |
| 5 | React component files from a written specification | C |
| 6 | The i18n string files for `gu`, `hi` and `en` | B, C |
| 7 | Test fixtures and the fresh-clone check script | all |
| 8 | The Admin page tables and the status panel | C |

### Rules for worker use

1. Give a worker one file or one small group of files.
2. Give a worker the contract from section 5 in its instruction.
3. Never give two workers the same file.
4. Do not give a worker the state machine. A person writes it.
5. Do not give a worker the field map. A person checks each field by hand.
6. Do not give a worker a product fact to find. A person reads the bank page.
7. Read the output of a worker before you commit it.

Lanes 1, 2, 4, 6, 7 and 8 are safe for parallel work. The files do not touch.
Lanes 3 and 5 need a specification first. Write the specification, then start the worker.

---

## 12 Risks

| Risk | Who sees it first | What to do |
|---|---|---|
| The SBI PDF has no text layer. The ingester fails. | A | Change the first form to DA-1 or 15G. Decide before 22:00 on 28 November. |
| A value prints outside its box. | A | Fix the cell pitch. Then run A2.6 again. |
| The fresh clone needs a second command. | C | Stop all other work. This rule ends the submission. |
| Gujarati speech does not work in the browser. | C | Use the text input for the demo. |
| A product fact is wrong. | A | Remove the fact. The agent then says it does not know the fact. |
| The model changes the field order. | B | Test B6.2 catches this. Keep the state machine in control. |
| Two persons change one file. | all | Use the table in section 9. Ask the owner first. |
| Block 6 does not finish. | all | The cut line is Block 4. Submit that state. |

---

## 13 Backlog — do this work only after Block 6

Do not start this work early. It is not needed for the submission.

| ID | Task | Owner |
|---|---|---|
| X1 | Make the Bank of Baroda form pack. | A |
| X2 | Make the HDFC Bank form pack. | A |
| X3 | Add the WhatsApp notifier and the email notifier. | A |
| X4 | Add the machine translation for a fourth language, with a cache. | B |
| X5 | Add the "fields to verify" list to each pack README. | A |
| X6 | Add the barge-in for the server speech path. | C |
