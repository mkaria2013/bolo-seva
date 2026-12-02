# Scripted conversations

Each `*.json` file here is one whole conversation: what the customer says, turn
by turn, and what must be true after it. `tests/test_conversations.py` replays
every file against the real `ConversationEngine` (all bundled form packs, an
in-memory store, no network, no model) and fails with the file name and the
turn index when the engine says, stores or asks something else.

Why data and not Python: a change to the engine should show up as a diff in a
file a non-programmer can read ("the customer now needs one more turn"), and a
new feature should cost one new file, not a new test function.

JSON, not YAML: the backend has no YAML dependency and must not gain one for tests.

## Run

```
cd backend
.venv/Scripts/python -m pytest -q tests/test_conversations.py
```

To see what the engine answers while you write a scenario (prints every
exchange, the final values, and each unmet expectation without stopping):

```
PYTHONIOENCODING=utf-8 .venv/Scripts/python tests/test_conversations.py tests/conversations/<file>.json
```

## Format

```json
{
  "name": "one line: who this customer is",
  "description": "why this conversation is worth keeping",
  "form_id": "bob_aof_individual",
  "service_id": "savings_regular",
  "language": "gu-IN",
  "confirm_mode": "all_explicit",
  "today": "2026-12-02",
  "answers": {"dob": "17/04/1991", "mobile": "9876543210"},
  "rules": {"confirm": "હા", "area": "મોટું શહેર", "product": "હા", "optional": "ના"},
  "turns": [
    {"say": "હા", "state": "EXPLAIN_PRODUCT"},
    {"answer_until": "FILLING", "field": "dob"},
    {"say": "17/04/1991", "needs_confirm": true, "values": {"dob": null}},
    {"answer_until": "FINAL_CONFIRM"},
    {"say": "હા", "state": "RENDER_PDF"}
  ],
  "expect": {"state": "RENDER_PDF", "confirmed": true, "turns": 40, "values": {}, "pdf": true}
}
```

Top level:

| key | meaning |
| --- | --- |
| `name`, `description` | for people |
| `form_id`, `service_id` | passed to `create_session`. Both `null`: the conversation goes through the bank and the service question. `form_id` alone: a form with one service starts at once |
| `language` | `gu-IN`, `hi-IN` or `en-IN` (default `gu-IN`) |
| `confirm_mode` | `all_explicit` (every box waits for a yes) or `tiered` (low-risk boxes are written at once and echoed) |
| `today` | ISO date injected as the engine's clock. Ages, "today's date" boxes and two-digit years depend on it, so it is never the real day |
| `answers` | box id → the customer's words, used by `answer_until` |
| `rules` | words for the questions that are not boxes, used by `answer_until` (below) |
| `turns` | the conversation |
| `expect` | what must hold at the end |
| `xfail` | a reason. The scenario asserts the correct behaviour and the engine does not have it yet |

### A turn is one of two things

**`say`** – exactly these words, one engine turn. `"source": "voice"` marks it
as spoken (default `typed`).

**`answer_until`** – a cooperative customer answers whatever is asked until the
engine is in the named state. With `"field": "<box id>"` it stops when that
box's question is open (its question, not its read-back). It may take zero
turns. What it says is decided from the session view, never from the wording
of the reply:

| the engine is at | it says |
| --- | --- |
| the account explanation, asking where the branch is | `rules.area` |
| the account explanation, asking "this account?" | `rules.product` (default `હા`) |
| "any other box to fill?" | `rules.optional` (default `ના`) |
| the bank question / the service question | `rules.bank` / `rules.service` |
| anything that waits for a yes (consent, a value read back, a read-back part, the final question) | `rules.confirm` (default `હા`) |
| the question of a box | `answers[<box id>]` |

A value in `answers` or `rules` may be a list: the first ask gets the first
entry, the next ask the next, and the last entry stays. A step may carry its
own `answers` / `rules` to override the scenario's. A box that is asked and has
no words fails the replay at that turn. That is on purpose: leave a box out of
`answers` to assert that it is **never asked** (the NEFT slip's date).
`max_turns` (default 150) stops a loop.

### Expectations on a turn

For `say`: after that turn. For `answer_until`: after its last turn. All optional.

| key | checks |
| --- | --- |
| `state` | `TurnResponse.state`, e.g. `FILLING`, `SECTION_READ_BACK`, `FINAL_CONFIRM`, `RENDER_PDF` |
| `current_field` | the box being asked or read back |
| `needs_confirm` | the reply waits for a yes or a no |
| `language` | the reply's language |
| `service_id` | the service the **plan** uses now (a rule can switch it: a minor's date of birth) |
| `agent_contains` / `agent_not_contains` | substrings of the spoken reply |
| `values` | box id → canonical value in the session after the turn; `null` means "not written" |
| `updates` | the box ids in `form_updates`, exactly (use `[]` for "nothing was touched") |
| `deferred`, `blank_by_choice` | the boxes put off / left empty, exactly |
| `audit_not_contains` | strings that no transcript in the audit trail may hold (an OTP that was read out) |
| `xfail` | a reason; see below |
| `note` | for people; ignored |

### Expectations at the end (`expect`)

| key | checks |
| --- | --- |
| `state`, `confirmed`, `language`, `service_id` | the session at the end |
| `values` | **exactly** the values the plan uses, which is what prints (`engine.session_values`), forced values included |
| `blank_by_choice`, `deferred` | exactly |
| `turns` | the exact number of customer turns. A change here is a change in how long the customer stands at the desk |
| `fewer_turns_than` | the file name (without `.json`) of another scenario that must take more turns |
| `pdf` | `true`: `render.build_filled_pdf` succeeds and returns a PDF. `false`: it must refuse |
| `pdf_cover_contains` | substrings of the text of the summary sheet (the first page) |

An unknown key anywhere fails the test: a typo must not pass as "no expectation".

### A known engine bug: `xfail`

The runner never bends to the engine. When a scenario shows a real bug, the
scenario states the **correct** behaviour and marks the turn (or the whole
file) with `"xfail": "<reason>"`. The test is then reported as an expected
failure. On the day the engine is fixed the turn passes, the test **fails**
with "passes now; remove xfail", and the mark is deleted. Earlier turns of an
xfail file are still strict: only the marked turn may fail.

## The scenarios

Turn counts are customer turns from the greeting to "the form is being made",
on 2 December 2026.

| file | what it holds down | turns |
| --- | --- | --- |
| `01_bob_savings_adult_explicit` | Bank of Baroda savings account, 21 boxes, Gujarati, every box read back; PIN code before the city, city and state offered from the PIN code; permanent and communication address "the same" | **40** |
| `02_bob_savings_adult_tiered` | the same customer, same words, `tiered`; must print the same form in fewer turns | **34** |
| `03_bob_minor_then_adult` | through the bank and service questions; a 14-year-old's date of birth switches to the guardian account, the corrected date switches back; the mother's name does not print | 47 |
| `04_bob_neft_slip` | the date is never asked (today's); an IFSC code of another bank gets the spoken warning; the sender's account as the beneficiary's is emptied and asked again | 26 |
| `05_bob_ckyc_declaration` | CKYC declaration in Hindi, tiered | 10 |
| `06_specimen_correction_restart_repeat_language` | "ફરી બોલો", a correction after the read-back, "हिंदी में बोलो", "change form" at the final question | 28 |
| `07_specimen_stt_noise` | spoken input: filler sentences, Gujarati numerals, spaced digits, a two-digit year, code-mixing, "no" with the right number | 14 |
| `08_specimen_scam_guard` | six bare digits at a name question; "OTP" at a box and during a read-back: warning, same question, nothing stored, nothing in the audit trail | 14 |
| `09_specimen_later_then_dont_have` | "ask me later", then "I don't have it": the box stays empty, the form prints, the summary sheet says so | 11 |
| `10_specimen_tiered_undo` | tiered: "ના" takes the last box back, "ના, <value>" replaces it | 12 |
| `11_xfail_…` – `14_xfail_…` | known engine bugs, each asserting the correct behaviour (read the `description` of each) | – |

`all_explicit` against `tiered` on the 21-box form: 40 turns against 34. The six
turns saved are the yeses of the date of birth, the gender, the marital status,
the address line, the PIN code and the occupation. Names, the mobile number,
the income, the city offered from the PIN code and both "same address" copies
still wait for a yes in both modes.

## Adding one

1. Copy the nearest file, change `name`, the answers and the turns.
2. Run the transcript command above until the conversation goes where you mean.
3. Pin what matters: the values, the sentences that carry a warning, the turn count.
4. People in the data are invented. No real names with real numbers, and no
   number that passes as a real Aadhaar: if a scenario needs one, build a
   synthetic one and check it with `app.validators.aadhaar`.
5. Every pack in `app/form_packs/` should be walked by at least one scenario;
   `test_every_bundled_pack_is_walked_by_a_scenario` prints the ones that are not.
