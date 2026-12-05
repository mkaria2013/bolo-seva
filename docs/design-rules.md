# Design rules

The rules the code is built to. Source files cite this document where a rule
explains why something is written the way it is.

These are not aspirations. Each one is enforced somewhere, and most have a test.

---

## 1. We are not a bank, and we never pretend to be

- No bank logo, colour or branding in our own interface. The bank's PDF is shown
  as the user's own document being filled, with its source named.
- The bank's own pages are never altered. We add a text layer and nothing else:
  no restyling, no re-flowing, no re-branding, **no watermark**. A watermark is
  the fastest way to get a form rejected at the counter.
- Every form pack records where its PDF came from and its SHA-256.

## 2. We never act as the customer

- Never log in to a bank. Never request or enter an OTP. Never submit anything
  to a bank system. Never store a password.
- No money moves through this application, and no bank system is contacted.
  A paying slip is filled on paper; the user signs it and hands it over.
- Signature, thumb-impression and photo boxes are **always left empty**. The
  citizen signs the printed form.
- **Scam guard.** If the customer mentions an OTP, a card or UPI PIN, a CVV, a
  password or a scam call, the agent stops, says that Bolo Seva never asks for
  these, names the 1930 cyber-crime helpline, and then repeats its question.
  Six bare digits where six digits cannot be the answer are treated as an OTP:
  they are never stored, and that turn's words are kept out of the record.
- On an uploaded form, a box that asks for an OTP, a PIN, a CVV or a password
  is never asked and never filled.

## 3. Nothing is produced without an explicit yes

- The agent reads the whole form back, section by section, in the user's
  language, before it asks for the final confirmation.
- The confirmation is stored with its timestamp, its language and the original
  transcript. A bank form is a legal declaration; there must be a record.
- The render endpoint refuses an unconfirmed session.

## 4. Personal data is handled as if it were ours

- Aadhaar is masked everywhere — interface, transcripts, logs, database dumps
  and our summary sheet — except the one box on the form that legitimately needs
  it. Validated with the Verhoeff checksum.
- **Aadhaar is never spoken in full.** The agent's words go to a speech
  provider and out of a loudspeaker, so it confirms the last four digits only.
  Every outgoing sentence is also checked for the session's own Aadhaar.
- The Branch Verify QR holds the masked Aadhaar and PAN, never the full value.
  The QR is checked in the browser; a code is never sent to a server.
- PAN follows the same masking policy.
- An uploaded document image is deleted immediately after extraction, in a
  `finally` block, on success and on failure alike. Only the extracted fields
  survive.
- No log line ever carries a full Aadhaar, a PAN, a key or an image filename.

## 5. The model never decides anything that matters

- A **deterministic state machine** chooses the next question. The language
  model never does. A test runs the same answers with the model switched on and
  off and asserts the field order is identical.
- **Validation is code**, not judgement: Verhoeff for Aadhaar, format checks for
  PAN and IFSC, digit rules for mobile and PIN code, real font metrics for
  whether a name fits its boxes.
- The model may classify an intent, pull one value out of one sentence, and
  phrase a reply. That is all.

## 6. Figures come from data, never from a model

- Interest rates, minimum balances and card fees live in dated JSON packs with a
  source URL and a confidence tag.
- The model may rephrase a fact. It may **never produce a number**.
- A fact we do not have returns nothing, and the agent says it does not know.
- Staleness is visible: a pack older than 30 days is flagged, and past 90 days it
  may not drive a choice.

## 7. We disclose, we do not advise

- We state published terms with their date and source, and will show two
  products side by side.
- We never rank them, never project returns, and never answer "which is better"
  with anything but the facts plus a refusal to choose.

## 8. Only the fields the service needs

- Each service declares the fields it requires and the fields it skips, in a file
  a human reviewed. A field outside that set is never asked and never printed.
- The interface shows the count, so nobody wonders what was skipped.
- This is also the honest answer to "did a model decide what to print?" — no, a
  reviewed list did.

## 9. A field map is unverified until a human checks it

- Every field ships `"verified": false` until it has been compared with a printed
  branch copy, and the summary sheet warns the user.
- Placements are **anchored to the label text** rather than to raw coordinates,
  because an anchor survives a re-issue of the PDF and a coordinate does not.
- A live-fetched PDF whose hash does not match the bundled copy does **not**
  overwrite it. The reviewed copy is kept and a drift warning is raised.

## 10. A form we hand over must be one a clerk would accept

Preflight refuses to render unless:

- every field the service requires has a value, or an explicit reason to be blank;
- no text overflows its cell or line, measured with the real font;
- names, addresses and place names are in upper-case Latin;
- dates match the format the box wants;
- exactly one nominee, with an appointee if that nominee is a minor;
- every signature, thumb and photo region is empty;
- the output is flattened, black, A4, at 100% scale.

## 11. It must run with no keys at all

- Every capability has an ordered chain ending in something that needs no key.
- Speech falls back to the browser's own engine; understanding falls back to
  rule-based parsers; the form falls back to the bundled copy; the PDF is built
  locally with no network at all.
- A keyless default never sends the customer's voice to a server we run.
  Borrowing the hosted speech server is opt-in (`HOSTED_SPEECH_URL`), and when
  it is on the consent question says so before any audio is sent.
- A missing key is a normal state, never an error. No import-time key check and
  no import-time network call.
