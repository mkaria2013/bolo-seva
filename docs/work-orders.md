# Work Orders — Bolo Seva

Written in ASD-STE100 Simplified Technical English.
Read [PLAN.md](../PLAN.md) for the design. This document tells each person what to do.

**Scope of this document: development of the agent only.**
The video, the pitch deck and the documents are not in these work orders.
The hackathon rules still ask for a video and a deck. Somebody must do that work outside this plan.
PLAN.md section 14 keeps the shot list and the deck headings for that person.

**Submission date: 30 November, 23:59. Code freeze: 30 November, 20:00.**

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

## 6 Work order — Person A (Server platform, documents and providers) — 32 tasks

Your part decides if the project works. Start now.

### Block 1 — 28 November, evening (6 tasks)

| ID | Task | Done test |
|---|---|---|
| A1.1 | Make the mock form pack in section 5.1. Generate the 1-page PDF with ReportLab. | Person B and Person C can read the pack. |
| A1.2 | Write the contracts of section 5 as Pydantic models in `backend/app/forms/models.py`. | `pytest` imports the models with no error. |
| A1.3 | Write `docker-compose.yml`, the backend `Dockerfile` and `nginx.conf`. Use port 8080. | A fresh clone starts with one command. |
| A1.4 | Write `backend/app/main.py` with `/api/health` and `/api/status`. | The browser shows JSON at both paths. |
| A1.5 | Write `.env.example`. Make every variable optional. | The application starts with no `.env` file. |
| A1.6 | Tell the team that the contracts are ready. | The team freezes section 5. |

**A1.1 is urgent. Person B and Person C wait for it. Do it first.**

### Block 2 — 29 November, morning (6 tasks)

| ID | Task | Done test |
|---|---|---|
| A2.1 | Write `scripts/ingest_form.py`. Read a PDF. Find the AcroForm fields. | The script prints the field names of a form with AcroForm fields. |
| A2.2 | Add text extraction with pdfplumber. Find each label and its position. | The script prints each label and its box. |
| A2.3 | Add comb-cell detection. Find groups of vertical lines with an equal pitch. | The script prints the cell count and the cell width. |
| A2.4 | Write `fieldmap.json` for the real SBI form. Check each field by hand. | The map has a field for each box that the service needs. |
| A2.5 | Write `backend/app/forms/filler.py`. Put values on the PDF with ReportLab. Merge with pypdf. | A filled PDF opens, and each value sits inside its box. |
| A2.6 | **Open the filled PDF and look at it.** | You see no text outside a box. You see no text on top of a label. |

**A2.6 is the most important test in the project. Do not skip it.**

### Block 3 — 29 November, afternoon (5 tasks)

| ID | Task | Done test |
|---|---|---|
| A3.1 | Write `backend/app/forms/preflight.py`. Use the check list in PLAN.md section 7. | A missing value blocks the download. |
| A3.2 | Add a text width check. Use the real font metrics. | A long name fails the check before the render step. |
| A3.3 | Leave each signature box and each photo box empty. Add a reason for each one. | The filled PDF has no mark in a signature box. |
| A3.4 | Write the cover sheet page. Show each value in Gujarati and English. | The cover sheet lists each value and each signature place. |
| A3.5 | Write `POST /api/sessions/{id}/render`. Return the PDF bytes. | The browser downloads the file. |

### Block 4 — 29 November, evening (5 tasks)

| ID | Task | Done test |
|---|---|---|
| A4.1 | Write `backend/app/forms/source.py`. Try the live URL for 2 seconds. Then use the local file. | The application starts with no network. |
| A4.2 | Add the SHA-256 check. Report the source name in `/api/forms/{form_id}`. | The response names "live" or "bundled". |
| A4.3 | Make the DA-1 form pack. This form is short. | A filled DA-1 PDF opens. |
| A4.4 | Make the Form 15G pack. | A filled 15G PDF opens. |
| A4.5 | Join the PDFs of one session into one file. Put the cover sheet first. | One download gives all the forms. |

### Block 5 — 29 November night or 30 November morning (5 tasks)

| ID | Task | Done test |
|---|---|---|
| A5.1 | Write `providers/router.py`. Read each chain from the environment. Skip a provider with no key. | `/api/status` shows the active provider of each capability. |
| A5.2 | Write the Sarvam client for STT and TTS. | With a key, the Sarvam path works. |
| A5.3 | Write the OpenAI client for STT and TTS. | With a key, the OpenAI path works. |
| A5.4 | Add the fallback. Move to the next provider after an error or a timeout. | A forced Sarvam failure moves to OpenAI with no crash. |
| A5.5 | Write `ws/voice.py`. Send the events of section 5.5. Call `run_turn` from section 5.7. | The browser client gets a transcript and a reply. |

### Block 6 — 30 November, afternoon (5 tasks)

| ID | Task | Done test |
|---|---|---|
| A6.1 | Write the three product packs. Read the bank pages. Put a date in each fact. | Each fact has a `source_url` and an `as_of` date. |
| A6.2 | Write `products/facts.py`. Add the staleness check at 30 days and 90 days. | An old pack gives a warning flag. |
| A6.3 | Map each card variant to its form field. | A card choice ticks the correct box. |
| A6.4 | Write `ocr/document_reader.py`. Use the vision model when a key exists. Add the sample fixture. | The pre-fill step works with a key and with no key. |
| A6.5 | Delete each uploaded image after the OCR step. Mask the Aadhaar number first. | No image file stays on the disk. |

---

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
