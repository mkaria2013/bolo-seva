# Work done by B

What Person B has built so far, so that A and C know what they can use and
what changed in shared files. Branch: `parth-work-b` (not merged yet).

Covers work-order Blocks 1–3, plus simple first versions of B4.1, B4.5, B5.1
and B5.5 so a conversation runs from greeting to `RENDER_PDF`.

Status: 263 tests pass (the original 41 plus 222 new). `docker compose up
--build` and gitleaks have not been run yet.

---

## 1. What is built

All paths are under `backend/app/`.

### Validators: `validators/`

| File | What it does |
|---|---|
| `pan.py` | Format check and the 4th-letter holder type (P, C, H, F, A, T, B, L, J, G). If the 5th letter differs from the surname's first letter it gives a warning (`pan_surname_mismatch`), not an error. |
| `aadhaar.py` | 12 digits, not starting 0 or 1, Verhoeff checksum. `mask_aadhaar` → `XXXXXXXX9012`. |
| `mobile_in.py` | 10 digits starting 6–9. |
| `ifsc.py` | `AAAA0XXXXXX`. |
| `pincode.py` | 6 digits, not starting 0. |
| `date.py` | Real calendar date, no future DOB, no DOB before 1900. |
| `age.py` | `age_on(dob, today)` and `is_minor`. Handles 29 February. |

Each validator returns `ValidationResult(ok, value, error, warning)`. The
error codes are stable strings such as `aadhaar_checksum` and
`mobile_length`; the agent turns them into a spoken hint.

### Language: `language/`

| File | What it does |
|---|---|
| `digits.py` | ૧૨૩ / १२३ ↔ 123. |
| `normalize.py` | Text folding used for all matching (Unicode NFC, digits, case, nukta, chandrabindu). |
| `numbers.py` | Spoken amounts: "દોઢ લાખ" → 150000, "साढ़े तीन हज़ार" → 3500, "પાંચસો" → 500. |
| `mobile.py` | Spoken phone numbers: "double nine", "+91", word digits, pairs like "અઠ્ઠાણું". |
| `dates.py` | "17 એપ્રિલ 1991", "17/04/91", "૧૭-૦૪-૧૯૯૧", ISO, in gu/hi/en. |
| `enum_match.py` | Matches an answer to an option ("ખેડૂત" / "किसान" → `farmer`). It never guesses between two options. |
| `translit.py` | Gujarati and Devanagari names → Latin capitals for the PDF ("રમેશભાઈ પટેલ" → `RAMESHBHAI PATEL`). |
| `detect.py` | Which language a piece of text is in, with a confidence. |
| `session_language.py` | The rule for when the conversation language changes (section 3). |

### Agent: `agent/`

| File | What it does |
|---|---|
| `conditions.py` | A safe evaluator for rule conditions (no `eval`). |
| `planner.py` | Works out which fields to ask for, from `services.json` and `rules.json` and the answers so far. |
| `state_machine.py` | Picks the next state and field. The LLM never chooses the next field. |
| `yesno.py` | Reads yes / no / unclear in gu, hi and en. |
| `intents.py` | Corrections ("મોબાઇલ નંબર ખોટો છે"), repeat, help, stop, change language. |
| `extract.py` | Turns an answer into a field value, using the right parser for the field type. No model call is needed for the mock form. |
| `confirm.py` | Confirmation text (mobile, Aadhaar and PAN are read digit by digit) and masking. |
| `strings.py` | Everything the agent says, in gu, hi and en. |
| `orchestrator.py` | `run_turn`: ties it all together and saves the session after every turn. |

### Storage: `db/`

`store.py` keeps sessions in SQLite using Python's built-in `sqlite3` (no new
dependency). Path: `SESSION_DB_PATH` if set, otherwise `backend/data/sessions.db`
(`/srv/data/sessions.db` in Docker). Tests use `:memory:`.

### API: `api/sessions.py`

| Method and path | Returns |
|---|---|
| `POST /api/sessions` | 201, `SessionCreated`: id, state, language and the greeting text |
| `GET /api/sessions/{id}` | `SessionView`: state, language, masked values, progress, current field |
| `POST /api/sessions/{id}/turn` | `TurnResponse`, exactly as in contract §5.7 |
| `POST /api/sessions/{id}/language` | **New.** For C's language badge. Sets and locks the language. |

An unknown session gives 404 in the usual error envelope.

---

## 2. Changes to shared files

All of them are additive. No existing field or behaviour changed.

- **`forms/models.py`**: new `CreateSessionRequest`, `SessionView` and
  `SetLanguageRequest`. `SessionCreated` gained three optional fields:
  `state`, `language` and `agent_text`.
- **`main.py`**: starts the session store and the conversation engine at
  startup, closes the store at shutdown, and includes the sessions router.
  `create_app` takes an optional `session_db` argument.
- **`tests/conftest.py`**: sets `SESSION_DB_PATH=:memory:` before the app is
  imported, so tests never write a file.

---

## 3. Decisions the team should know about

### For A (PDF and form packs)

1. **Use these three functions** from `app.agent.orchestrator`:
   - `run_turn(session_id, text, language_hint, source)` → `TurnResponse`
   - `get_session_values(session_id)` → the full, **unmasked** values, only
     for fields in the current plan. A guardian name left over from a wrong
     DOB is not included.
   - `is_confirmed(session_id)` → `True` only after the final "yes".
   An unknown session raises `SessionNotFound`.
2. **The renderer must refuse to render unless `is_confirmed` is true.**
3. **After the final "yes" the state is `RENDER_PDF`.** A's `/render` call is
   what produces the PDF.
4. **Rule syntax for `rules.json` and `services.json`:**
   - Conditions use plain field ids: `age(dob) < 18`, not
     `age(applicant.dob) < 18`. `and`, `or`, `==`, `!=`, `<`, `<=`, `>`, `>=`,
     `true`, `false`, numbers and quoted strings work.
   - If a field in the condition has no value yet, the condition is false.
   - Effects: `require:<field>`, `require_section:<name>` (adds every field
     whose id starts with `<name>_`), `block:[a, b]`, `say:<string key>` and
     `switch_service:<service id>`.
   - Services: `require`, `ask_only_if` (field → condition) and `force`
     (field → fixed value, never asked).
   Please write the SBI pack in this style. Fields are asked in field-map
   order.
5. **The documented fake PAN `ABCDE1234F` fails validation.** Its 4th letter
   `D` is not a holder type. The tests build a valid fake at run time
   (`"ABC" + "PE1234F"`). Pick a new documented fake with `P` as the 4th letter
   and add it to the gitleaks allowlist.

### For C (UI)

6. **The greeting comes back from `POST /api/sessions`** in `agent_text`, so
   the UI can show it without a first turn.
7. **Every value is confirmed with a "yes" before it is saved.** It appears in
   `form_updates` as soon as it is heard, with `needs_confirm: true`. If the
   user says "no", another update comes with `value: null`. Progress counts a
   field only after the "yes".
8. **Language badge:** call `POST /api/sessions/{id}/language`. The
   `language_hint` on each turn is only logged; it never changes the
   language. Otherwise a chip set to Gujarati would undo a spoken
   "हिंदी में बोलो".
9. **Masking:** Aadhaar and PAN are read digit by digit in `agent_text` only
   at the confirmation step. Everywhere else (`form_updates`, `GET` view,
   read-back, audit log) they are masked: `XXXXXXXX9012`, `XXXXXX234F`.
10. **After 2 failed answers to the same question the agent offers typing.**
    The UI could open the keyboard at that point.

### Behaviour, for everyone

11. **Language policy (my proposal; master prompt §6A was never found):**
    - Switch on an explicit request ("English mein bolo") and lock the language.
    - Switch on a full sentence in another script: 3 or more words, 4 or more
      for English, confidence at least 0.8.
    - Never switch on a name, a yes/no answer or a reply of 2 words or fewer.
    - The switch applies to the reply in the same turn.
12. **Names in Latin capitals are rule-based.** Long vowels become one letter
    (દીપ → DIP, not DEEP), and some spellings will be wrong
    (કરમદીપસિંહ → KARAMDIPSINH). The user sees the spelling at the
    confirmation step and can correct it. The name must match the person's
    PAN and Aadhaar, so the agent shows it instead of guessing silently.
13. **If there is only one form or one service, it is picked automatically**
    (true for the mock form today).
14. **Read-back is one list of all fields with one "yes".** The section-by-
    section version (B4.5) is still to do.
15. **Sessions are not on a Docker volume,** so they disappear when the
    container is removed. That matches the purge rule in PLAN §9.

### Needs a native speaker

16. The Gujarati and Hindi number words (1–99) and all agent text in
    `agent/strings.py` are first drafts. Please check them.
17. In Hindi the agent speaks as a woman ("करूँगी", "पूछ रही हूँ"), because
    Hindi has no neutral "I will". Change this if the team picks a male voice.

---

## 4. Still to do for B

- SBI `services.json` and `rules.json` (needs A's SBI field map).
- Product-facts states (needs `facts.py`).
- Section-by-section read-back (B4.5, full version).
- The OpenAI path for free-text answers (B6.1).

---

## 5. How to try it

From `backend/`, with the pinned packages:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

Use the venv, not your global Python: ReportLab 4.5 breaks one existing PDF
test, and the project pins 4.4.0.

To talk to it by hand:

```powershell
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

Then open http://localhost:8000/docs, call `POST /api/sessions`, and send
turns to `POST /api/sessions/{id}/turn`, for example:
`"હા"` → `"રમેશભાઈ પટેલ"` → `"હા"` → `"17/04/1991"` → `"હા"` → `"પુરુષ"` →
`"હા"` → `"9876543210"` → `"હા"` → `"હા"` → `"હા, ફોર્મ બનાવો"`.
The last reply has state `RENDER_PDF`.
