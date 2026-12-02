# Accuracy benchmark

Run on 2026-12-02 with `python -m benchmark.run` (see `backend/benchmark/README.md`). This file is generated; do not edit a number by hand.

What is measured: **field accuracy after extraction**. An answer counts as correct only when the engine ends up with exactly the canonical value for the box (names and addresses compared without case, spacing and punctuation; numbers and dates exact).

## Extraction accuracy on written transcripts (text mode)

**100.0% of 657 written transcripts (164 prompts) gave the expected value. This is extraction accuracy on written variants; this is not speech accuracy.**

No audio and no speech provider is involved. Each prompt has the line as a speaker reads it and three or more variants a recogniser plausibly returns for it (Gujarati numerals, fillers, code-mixing, spaced digits). The variants were written by the team, not recorded. Each one goes through the rule-based extraction (`app.agent.extract`), with no model rewrite, and the result is compared with the canonical value. The percentage depends on which variants were written: use it to see which kinds of answer the rules miss and to catch a regression, not as an estimate of how often a real customer is understood.

**Read the figure with this in mind.** On its first run, on 2 December 2026, this set scored 84.3% (554 of 657; 31 wrong values accepted, 72 refused). The rules were then corrected against these same prompts. A score near 100% therefore says that nothing has regressed since; it does not say how well unseen answers are understood. That needs new prompts nobody tuned for, or the audio run below.

| Field type | Prompts | Transcripts | Correct | Accuracy | Wrong value accepted | Refused, asked again |
|---|---:|---:|---:|---:|---:|---:|
| name | 16 | 64 | 64 | 100.0% | 0 (0.0%) | 0 (0.0%) |
| date | 16 | 64 | 64 | 100.0% | 0 (0.0%) | 0 (0.0%) |
| mobile | 16 | 64 | 64 | 100.0% | 0 (0.0%) | 0 (0.0%) |
| aadhaar | 16 | 64 | 64 | 100.0% | 0 (0.0%) | 0 (0.0%) |
| pan | 16 | 64 | 64 | 100.0% | 0 (0.0%) | 0 (0.0%) |
| pincode | 16 | 64 | 64 | 100.0% | 0 (0.0%) | 0 (0.0%) |
| ifsc | 16 | 64 | 64 | 100.0% | 0 (0.0%) | 0 (0.0%) |
| inr_amount | 20 | 81 | 81 | 100.0% | 0 (0.0%) | 0 (0.0%) |
| enum | 17 | 68 | 68 | 100.0% | 0 (0.0%) | 0 (0.0%) |
| address | 15 | 60 | 60 | 100.0% | 0 (0.0%) | 0 (0.0%) |
| **all** | **164** | **657** | **657** | **100.0%** | **0 (0.0%)** | **0 (0.0%)** |

How to read it:

- **Wrong value accepted**: the engine took a value that is not the expected one. The read-back is the only guard; the customer must hear it and correct it.
- **Refused, asked again**: the engine did not accept the answer and asks the question again. Slower, but nothing wrong reaches the form.

Prompts with a failing transcript (id, number of failing transcripts):

- name: none
- date: none
- mobile: none
- aadhaar: none
- pan: none
- pincode: none
- ifsc: none
- inr_amount: none
- enum: none
- address: none

## Speech accuracy: not measured yet (0 recordings)

There is no speech accuracy number. None is claimed.

To measure it: record the prompt set with consenting speakers (`backend/benchmark/README.md`), then run `python -m benchmark.run --audio <directory>` from `backend/` with a speech key set.
