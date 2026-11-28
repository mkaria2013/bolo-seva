# Work Orders — Bolo Seva

Written in ASD-STE100 Simplified Technical English.
Read [PLAN.md](../PLAN.md) for the design. This document tells each person what to do.

**Submission date: 30 November, 23:59. Feature freeze: 30 November, 18:00.**

---

## 1 Purpose

This document divides the work between three persons.
Each person works alone on their own files.
No two persons change the same file.
The contracts in section 5 connect the three parts.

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

| Person | Area | Why this person |
|---|---|---|
| **A** | Forms and PDF | This area has the highest risk. It blocks Person B. |
| **B** | Agent logic and data | This area has the most files. It has no user interface work. |
| **C** | Interface, voice and delivery | This area is visible. It includes the video and the deck. |

Person A is the strongest coder. Person A starts first.
Person C owns the submission. Person C stops all code work at 18:00 on 30 November.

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

| Method | Path | Returns |
|---|---|---|
| GET | `/api/health` | `{"ok": true}` |
| GET | `/api/status` | each capability, and its source |
| GET | `/api/forms` | the list of form packs |
| GET | `/api/forms/{form_id}` | the field map and the service list |
| GET | `/api/products/{product_id}` | the product facts |
| POST | `/api/sessions` | a new session id |
| GET | `/api/sessions/{id}` | the session state and all field values |
| POST | `/api/sessions/{id}/turn` | one agent turn from typed text |
| POST | `/api/sessions/{id}/documents` | the fields that the OCR step found |
| POST | `/api/sessions/{id}/render` | the filled PDF |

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

Person C reads these events. Person B sends them.
The event names must not change.

`partial_transcript`, `final_transcript`, `language_change`, `agent_text`,
`form_update`, `state_change`, `audio_chunk`, `provider_used`, `error`

Each event has this shape: `{"event": "<name>", "data": {...}}`

### 5.6 The field map schema

Person A owns this schema. PLAN.md section 5 shows the full example.
These keys are mandatory: `id`, `page`, `placement`, `render`, `verified`.
The `placement.type` value is one of: `acroform`, `comb`, `line`, `checkbox_group`, `region`.

---

## 6 Work order — Person A (Forms and PDF)

Your part decides if the project works. Start now.

### Block 1 — 28 November, evening (3 hours)

| ID | Task | Done test |
|---|---|---|
| A1.1 | Write `docker-compose.yml`, the backend `Dockerfile` and `nginx.conf`. Use port 8080. | A fresh clone starts with one command. |
| A1.2 | Write `backend/app/main.py` with `/api/health` and `/api/status`. | The browser shows JSON at both paths. |
| A1.3 | Write `.env.example`. Make every variable optional. | The application starts with no `.env` file. |
| A1.4 | Write the contracts in section 5 as Pydantic models in `backend/app/forms/models.py`. | `pytest` imports the models with no error. |
| A1.5 | Make the mock form pack in section 5.1. Generate the 1-page PDF with ReportLab. | Person B and Person C can read the pack. |
| A1.6 | Tell the team that the contracts are ready. | The team freezes section 5. |

**A1.5 is urgent. Person B and Person C wait for it. Do it before A1.4.**

### Block 2 — 29 November, morning (4 hours)

| ID | Task | Done test |
|---|---|---|
| A2.1 | Write `scripts/ingest_form.py`. Read a PDF. Find the AcroForm fields. | The script prints the field names of a form with AcroForm fields. |
| A2.2 | Add text extraction with pdfplumber. Find each label and its position. | The script prints each label and its box. |
| A2.3 | Add comb-cell detection. Find groups of vertical lines with an equal pitch. | The script prints the cell count and the cell width. |
| A2.4 | Write `fieldmap.json` for the real SBI form. Check each field by hand. | The map has a field for each box that the service needs. |
| A2.5 | Write `backend/app/forms/filler.py`. Put values on the PDF with ReportLab. Merge with pypdf. | A filled PDF opens, and each value sits inside its box. |
| A2.6 | **Open the filled PDF and look at it.** | You see no text outside a box. You see no text on top of a label. |

**A2.6 is the most important test in the project. Do not skip it.**

### Block 3 — 29 November, afternoon (4 hours)

| ID | Task | Done test |
|---|---|---|
| A3.1 | Write `backend/app/forms/preflight.py`. Use the check list in PLAN.md section 7. | A missing value blocks the download. |
| A3.2 | Add a text width check. Use the real font metrics. | A long name fails the check before the render step. |
| A3.3 | Leave each signature box and each photo box empty. Add a reason. | The filled PDF has no mark in a signature box. |
| A3.4 | Write the cover sheet page. Show each value in Gujarati and English. | The cover sheet lists each value and each signature place. |
| A3.5 | Write `backend/app/forms/source.py`. Try the live URL for 2 seconds. Then use the local file. | The application starts with no network. |

### Block 4 — 29 November, evening (3 hours)

| ID | Task | Done test |
|---|---|---|
| A4.1 | Make the DA-1 form pack. This form is short. | A filled DA-1 PDF opens. |
| A4.2 | Make the Form 15G pack. | A filled 15G PDF opens. |
| A4.3 | Join the PDFs of one session into one file. | One download gives all three forms. |

### Block 5 — 30 November, morning (4 hours)

| ID | Task | Done test |
|---|---|---|
| A5.1 | Add the OCR reader. Use the vision model when a key exists. | A document photo gives field values. |
| A5.2 | Add the sample document fixture for the keyless path. | The pre-fill step works with no key. |
| A5.3 | Delete each uploaded image after the OCR step. | No image file stays on the disk. |
| A5.4 | Help Person B and Person C with defects. | No high defect stays open. |

---

## 7 Work order — Person B (Agent logic and data)

You write the most files. Most of your work needs no other person.
Start with the validators. They need nothing from Person A.

### Block 1 — 28 November, evening (3 hours)

| ID | Task | Done test |
|---|---|---|
| B1.1 | Write the validators: `pan`, `aadhaar` (Verhoeff), `mobile_in`, `ifsc`, `pincode`, `date`, `age`. | `pytest` passes for each validator. |
| B1.2 | Write a unit test for each validator. Test a good value and a bad value. | Each test file has a minimum of 4 cases. |
| B1.3 | Write the Gujarati digit map and the Devanagari digit map. | `"૧૫૦૦૦૦"` gives `150000`. |
| B1.4 | Write the amount parsers for `gu`, `hi` and `en`. Use the examples in PLAN.md section 8. | `"દોઢ લાખ"` gives `150000`. `"ढाई लाख"` gives `250000`. |

### Block 2 — 29 November, morning (4 hours)

| ID | Task | Done test |
|---|---|---|
| B2.1 | Write `language/translit.py`. Change a Gujarati name to Latin capitals. | `"રમેશભાઈ પટેલ"` gives `"RAMESHBHAI PATEL"`. |
| B2.2 | Write `language/detect.py`. Use the Unicode block of the text. | Gujarati text gives `gu-IN`. Devanagari text gives `hi-IN`. |
| B2.3 | Write `language/session_language.py`. Use the policy in PLAN.md section 6A. | A number alone does not change the language. |
| B2.4 | Write `agent/planner.py`. Read `services.json`. Return the required field list. | The demo service returns 4 fields and not 6. |
| B2.5 | Write `agent/state_machine.py`. Use the states in PLAN.md section 6. | The machine asks the next empty required field. |

### Block 3 — 29 November, afternoon (4 hours)

| ID | Task | Done test |
|---|---|---|
| B3.1 | Write `agent/orchestrator.py`. Do one turn. Return the shape in section 5.4. | A typed answer fills one field. |
| B3.2 | Add the rule-based extraction. Use the field type to choose a parser. | A typed date fills a `date` field with no model call. |
| B3.3 | Add the global intents: correction, repeat, help, stop and language change. | "ના, મોબાઇલ નંબર ખોટો છે" moves to the mobile field. |
| B3.4 | Add the digit-by-digit confirmation for `mobile_in`, `aadhaar` and `pan`. | The agent speaks each digit and waits for a yes. |
| B3.5 | Write `services.json` and `rules.json` for the SBI form. | The minor rule adds the guardian section. |

### Block 4 — 29 November, evening (3 hours)

| ID | Task | Done test |
|---|---|---|
| B4.1 | Write the three product packs. Read the bank pages. Put the date in each fact. | Each fact has a `source_url` and an `as_of` date. |
| B4.2 | Write `products/facts.py`. Add the staleness check. | A pack older than 30 days gives a warning flag. |
| B4.3 | Add the `EXPLAIN_PRODUCT` state. Speak the interest, the balance rule and the card fee. | The agent speaks three facts, each with its date. |
| B4.4 | Add the `ASK_PRODUCT_FACT` global intent. Return to the same field after the answer. | "વ્યાજ કેટલું?" answers, and the same field comes back. |
| B4.5 | Map each card variant to its form field. | A card choice ticks the correct box. |

### Block 5 — 30 November, morning (4 hours)

| ID | Task | Done test |
|---|---|---|
| B5.1 | Write the provider router. Read the chain from the environment. Skip a provider with no key. | `/api/status` shows the active provider of each capability. |
| B5.2 | Add the Sarvam client and the OpenAI client for STT and TTS. | With a key, the audio path works. With no key, the application still runs. |
| B5.3 | Write the i18n strings for `gu`, `hi` and `en`. | No reply mixes two languages. |
| B5.4 | Add the audit log. Store each confirmation with its time and its transcript. | The log shows the confirmation text. |

---

## 8 Work order — Person C (Interface, voice and delivery)

You own the submission. Your last block is not code.
Start with the interface shell. Use the mock form pack from Person A.

### Block 1 — 28 November, evening (3 hours)

| ID | Task | Done test |
|---|---|---|
| C1.1 | Make the React application with Vite, TypeScript and Tailwind. | `npm run build` gives no error. |
| C1.2 | Add the Noto Sans Gujarati font and the Noto Sans Devanagari font. | All three scripts show correctly. |
| C1.3 | Write the Home page. Add one large mic button and the language chips. | The page looks correct at 360 pixels wide. |
| C1.4 | Write the Setup status panel. Read `/api/status`. | The panel lists each capability and its source. |
| C1.5 | Add the consent text and the consent check box. | The user cannot start without consent. |

### Block 2 — 29 November, morning (4 hours)

| ID | Task | Done test |
|---|---|---|
| C2.1 | Write the Session page. Put the chat on the left and the form on the right. | The two parts stack on a narrow screen. |
| C2.2 | Write `FormViewer.tsx`. Show the PDF page with pdf.js. | The mock form PDF shows in the browser. |
| C2.3 | Put a value layer on top of the PDF. Use the field map positions. | A value shows inside its box on the screen. |
| C2.4 | Add the fill animation. Move the highlight to the current field. | A new value animates into its box. |
| C2.5 | Add the progress bar. Show "filled of required". | The bar shows 5 of 22. |

### Block 3 — 29 November, afternoon (4 hours)

| ID | Task | Done test |
|---|---|---|
| C3.1 | Add the text input box. Send the text to `/api/sessions/{id}/turn`. | A typed answer fills a field on the screen. |
| C3.2 | Write `audio/browserSpeech.ts`. Use the browser speech engine. | Gujarati speech gives text in Chrome. |
| C3.3 | Add the push-to-talk button. Make it the default. | The button records while the user holds it. |
| C3.4 | Add the speech output with the browser engine. Stop the sound when the user speaks. | The sound stops at once. |
| C3.5 | Write the Review page and the Success page. Add the PDF download button. | The user downloads the filled PDF. |

### Block 4 — 29 November, evening (3 hours)

| ID | Task | Done test |
|---|---|---|
| C4.1 | Add the product facts card. Show the as-of date and the source link. | Each fact shows its date. |
| C4.2 | Add the staleness badge. Use an amber colour. | An old pack shows the badge. |
| C4.3 | Add the card variant chips. Show the fee and the daily limit. | A chip click sets the field. |
| C4.4 | Write the Admin page. Show the provider log and the times. | The page lists each call and its provider. |

### Block 5 — 30 November, morning (4 hours)

| ID | Task | Done test |
|---|---|---|
| C5.1 | **Test a fresh clone on a different computer.** Use one command. | The main screen opens at `http://localhost:8080`. |
| C5.2 | Fix each defect that the test finds. Ask Person A or Person B for help. | The test passes two times. |
| C5.3 | Make the screenshots for the README. | The README shows the main screen and the filled PDF. |

### Block 6 — 30 November, 13:00 to 18:00

| ID | Task | Done test |
|---|---|---|
| C6.1 | Record the demo video. Use the shot list in PLAN.md section 14. | The video is 3 minutes or less. |
| C6.2 | Write `docs/pitch-deck.md`. Use the four headings of the rules. | The deck answers each of the four points. |
| C6.3 | Export the deck to PDF. | The PDF opens. |
| C6.4 | Upload the video to YouTube. Set it to unlisted. | The link works in a private browser window. |

**Feature freeze is 18:00. After 18:00, change no code. Submit before 22:00.**

---

## 9 File ownership

One person owns each path. Do not change a path that another person owns.

| Path | Owner |
|---|---|
| `docker-compose.yml`, `Dockerfile`, `nginx.conf`, `.env.example` | A |
| `backend/app/main.py`, `backend/app/config.py` | A |
| `backend/app/forms/**`, `backend/app/form_packs/**` | A |
| `backend/scripts/**` | A |
| `backend/app/agent/**` | B |
| `backend/app/language/**`, `backend/app/validators/**` | B |
| `backend/app/products/**`, `backend/app/product_packs/**` | B |
| `backend/app/providers/**`, `backend/app/db/**` | B |
| `backend/app/api/**` | B, but A owns `status.py` and `forms.py` |
| `backend/tests/**` | the person who writes the code |
| `frontend/**` | C |
| `README.md`, `docs/**` | C |
| `PLAN.md` | nobody changes it after 28 November |

---

## 10 Schedule and sync points

| Block | Time | End state |
|---|---|---|
| 1 | 28 Nov, evening | The application starts. The contracts are frozen. The mock pack works. |
| 2 | 29 Nov, morning | A real bank PDF fills correctly. The state machine runs. The form shows. |
| 3 | 29 Nov, afternoon | A full application completes by typed text. The PDF downloads. |
| 4 | 29 Nov, evening | Three forms work. The product facts work. Voice works. |
| 5 | 30 Nov, morning | The fresh-clone test passes. The defects are closed. |
| 6 | 30 Nov, 13:00–18:00 | The video, the deck and the README are ready. |

### Sync point

Hold a sync point at the end of each block. Use 10 minutes. Answer three questions:

1. What works now?
2. What blocks you?
3. Does the fresh clone still start with one command?

If answer 3 is "no", stop all other work. Fix it first.

### Cut line

The submission is valid after Block 3. Blocks 4, 5 and 6 add quality.
If time runs out, submit the Block 3 state. Do not submit a broken state.

---

## 11 Subagent lanes

The coordinator model is Opus. The worker model is Sonnet.
The coordinator starts a maximum of 8 workers at the same time.
A worker does mechanical work. A worker does not make a design decision.

| Lane | Work | For person |
|---|---|---|
| 1 | Validators and their unit tests | B |
| 2 | Number parsers and the transliteration table | B |
| 3 | `services.json` and `rules.json` authoring | A, B |
| 4 | Product pack authoring from the bank pages | B |
| 5 | React component files from a written specification | C |
| 6 | The i18n string files for `gu`, `hi` and `en` | C |
| 7 | README, deck text and video shot list | C |
| 8 | Test fixtures and the fresh-clone check script | all |

### Rules for worker use

1. Give a worker one file or one small group of files.
2. Give a worker the contract from section 5 in its instruction.
3. Never give two workers the same file.
4. Do not give a worker the state machine. A person writes it.
5. Do not give a worker the field map. A person checks each field by hand.
6. Read the output of a worker before you commit it.

Lanes 1, 2, 6 and 7 are safe for parallel work. The files do not touch.
Lanes 3, 4 and 5 need a specification first. Write the specification, then start the worker.

---

## 12 Risks

| Risk | Who sees it first | What to do |
|---|---|---|
| The SBI PDF has no text layer. The ingester fails. | A | Change the first form to DA-1 or 15G. Decide before 22:00 on 28 November. |
| A value prints outside its box. | A | Fix the cell pitch. Then run A2.6 again. |
| The fresh clone needs a second command. | C | Stop all other work. This rule ends the submission. |
| Gujarati speech does not work in the browser. | C | Use the text input for the demo. Say this in the video. |
| A product fact is wrong. | B | Remove the fact. The agent then says it does not know the fact. |
| Two persons change one file. | all | Use the table in section 9. Ask the owner first. |
| The video is longer than 3 minutes. | C | Cut the Admin page shot. Cut the second form shot. |
