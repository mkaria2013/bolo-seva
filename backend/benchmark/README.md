# Accuracy benchmark

Measures **field accuracy after extraction**: after the engine read an answer,
does the box hold the right value? Per speech provider and per field type, with
the share that needs a correction and the latency (p50, p95). The report is
`docs/benchmark.md`.

There are two modes. They answer two different questions, and the report never
mixes them.

| Mode | Needs | What the number means |
|---|---|---|
| `--text` | nothing (no audio, no key) | Extraction accuracy on written transcripts. **Not speech accuracy.** |
| `--audio DIR` | recordings and a speech key | Speech accuracy: recording, provider, extraction. |

With no recordings the report says "Speech accuracy: not measured yet
(0 recordings)". Do not write a speech number anywhere (deck, README) until an
audio run produced it, and always give it with n (speakers, recordings) and the date.

## Files

- `prompts.json` — the prompt set: 164 prompts, 15 or more per field type
  (name, date, mobile, aadhaar, pan, pincode, ifsc, inr_amount, enum, address),
  in Gujarati, Hindi and English. Each prompt has:
  - `say`: the line the speaker reads aloud;
  - `expected`: the canonical value the form must hold;
  - `variants`: three or more transcripts a recogniser plausibly returns for
    that same utterance (Gujarati numerals, fillers, code-mixing, spaced digits).
    Text mode uses them; audio mode does not;
  - `field_ref`: the real field (`pack_id` + `field_id`) the answer is extracted against.
- `fields.json` — the field definition for Aadhaar. No bundled form prints an
  Aadhaar number, so no pack has that box; prompts name it with `pack_id: "benchmark"`.
- `run.py` — the harness.

Every value in `prompts.json` is synthetic: made-up Aadhaar patterns that pass
the Verhoeff check, made-up PAN and IFSC codes in the right format, pattern
mobile numbers. **Never put a real person's Aadhaar, PAN or phone number in this
file or in a recording.**

## How to run

From `backend/`, with the project environment:

```
.venv/Scripts/python -m benchmark.run --text
.venv/Scripts/python -m benchmark.run --audio D:/bolo-seva-recordings --env-file ../.env
.venv/Scripts/python -m benchmark.run --text --json
```

- `--text`: text mode only.
- `--audio DIR`: also measure the recordings in `DIR`. The text table is always
  written too, so a speech number never stands without the extraction number.
- `--out PATH`: the report (default `docs/benchmark.md`).
- `--json`: print the result as JSON instead of the summary.
- `--env-file PATH`: read `SARVAM_API_KEY` / `OPENAI_API_KEY` from a `.env` file.
  Without it, the keys come from the environment. The values are never printed.
- `--providers sarvam,openai`: which providers to measure. Each one is called
  alone, with no fall-through to the next, so a row is that provider's own
  result. `hosted` (the team's server) runs only when named. The browser's
  speech engine runs on the customer's device and cannot be scripted.

Audio mode stops with a plain message, and calls nothing, when the directory is
missing or empty, or when no provider has a key.

An audio run sends each recording to the chosen cloud providers. It costs
provider credit: recordings x providers calls.

## How to record

1. **Speakers.** 10 to 20 people who speak Gujarati at home. Mix ages, men and
   women, town and village, and at least a few people over 55. Adults only.
2. **Consent.** Read this to each speaker before recording, in their language,
   and record only after a clear yes. Keep a note of who agreed and when,
   outside the repository.

   > "We are testing a computer program that fills bank forms by voice. I will
   > ask you to read some lines aloud: names, dates and numbers that are all
   > made up. They are not yours and not any real person's. Your voice will be
   > sent to speech-recognition services (Sarvam, OpenAI) so we can count how
   > often they hear the line correctly. We keep only the counts. The recordings
   > stay on the team's own disk, are not published, and are deleted when the
   > test is over or the day you ask. You can stop at any time. Do you agree?"

   Gujarati:

   > "અમે એક કમ્પ્યુટર પ્રોગ્રામ ચકાસી રહ્યા છીએ જે બોલીને બેંકના ફોર્મ ભરે છે. હું તમને
   > થોડી લીટીઓ મોટેથી વાંચવા કહીશ: નામ, તારીખ અને નંબર, જે બધા બનાવટી છે. તે તમારા
   > નથી અને કોઈ સાચી વ્યક્તિના નથી. તમારો અવાજ સ્પીચ ઓળખતી સેવાઓ (Sarvam, OpenAI)
   > ને મોકલાશે, જેથી અમે ગણી શકીએ કે તે કેટલી વાર સાચું સાંભળે છે. અમે ફક્ત ગણતરી
   > રાખીએ છીએ. રેકોર્ડિંગ ટીમની પોતાની ડિસ્ક પર રહેશે, જાહેર નહીં થાય, અને ટેસ્ટ પૂરો
   > થાય ત્યારે અથવા તમે કહો તે દિવસે કાઢી નખાશે. તમે ગમે ત્યારે અટકી શકો છો. તમે સંમત છો?"

3. **What to read.** The `say` line of each prompt, in the prompt's language, in
   the speaker's normal voice and speed. One prompt per file. Do not coach the
   pronunciation. A speaker who does not read Hindi or English skips those
   prompts; a partial set is fine. The speaker must read only the line: no own
   name, no own number, nothing personal.
4. **Format.** WAV, 16 kHz, mono, 16-bit. This is what the desk sends. Other
   files are skipped and counted as "not 16 kHz mono WAV". To convert:
   `ffmpeg -i in.m4a -ar 16000 -ac 1 -c:a pcm_s16le name_01.wav`.
   Record where the product is used: a phone or laptop microphone in a normal
   room, not a studio.
5. **File names.** `DIR/<speaker>/<prompt_id>.wav`, for example
   `D:/bolo-seva-recordings/s01/mobile_03.wav`. Name the speaker folders
   `s01`, `s02`, ... and not after the person. The report counts speakers; it
   never prints a folder name.
6. **Where to store.** Outside the repository, on a disk only the team reads.
   Never copy a recording into the repository, a commit, a chat or a shared
   drive. The harness reads the files in place and writes nothing next to them.
7. **After the test.** Delete the recordings, or the recordings of any speaker
   who asks.

## Privacy of a run

A speaker's voice and words are personal data. An audio run keeps counts,
rates, latencies and prompt ids. A transcript or an extracted value from a
recording is never printed, logged, stored or written to the report or the
JSON. Text mode works on the synthetic lines of `prompts.json` only, and it also
prints only prompt ids.

## How to read the table

Each answer ends in one of three ways:

- **Correct**: the engine accepted exactly the expected value. Names and
  addresses are compared without case, spacing and punctuation (nobody says a
  comma aloud); numbers, codes, dates and choices are exact.
- **Wrong value accepted / needs a correction**: the engine accepted a value,
  but not the expected one. This is the dangerous kind: only the read-back
  stands between it and the printed form, and the customer has to notice and
  correct it.
- **Refused / asked again**: the engine did not accept the answer and asks the
  question again. Slower, but nothing wrong reaches the form.

Text mode: "Transcripts" is the `say` line plus the variants of every prompt of
that type. The percentage depends on which variants were written, so read it as
"which kinds of answer do the rules miss", and as a guard against a regression.
It is not an estimate of how often a real customer is understood.

Audio mode, per provider and field type:

- **Recordings**: files sent. **Transcribed**: the provider returned text.
  **No transcript**: the call failed or timed out.
- **Field accuracy**, **needs a correction** and **asked again** are shares of
  the transcribed recordings.
- **Latency p50 / p95**: the provider call only (upload, recognition, answer),
  nearest-rank percentile, so each figure is a latency that really happened.
  With fewer than 20 recordings in a row, p95 is simply the slowest call.

The lists under each table name the prompts that failed and how many times.
To see why a synthetic prompt fails in text mode, run its `say` line through
`app.agent.extract.extract` yourself.

What the benchmark does not cover: the model rewrite that the application may
try after the rules refuse an answer, spelling mode for names, and the
read-back and correction turns. It measures the first reading of one answer.

## Tests

`.venv/Scripts/python -m pytest -q tests/test_benchmark.py` checks the prompt
file (unique ids, real fields, 15 or more per type, 3 or more variants, Aadhaar
passes Verhoeff, no stray 12-digit number), the comparison, both modes with a
fake router and generated WAV files, and that no report holds a value from an
audio run.
