# Product packs

One JSON file per product, for example `sbin_savings_regular.json`. The schema is in docs/design-rules.md.

Rules:

- Every fact has a `source_url` and an `as_of` date, taken from the bank's own page.
- A person reads the bank page and writes the fact. A model never produces a number.
- If a fact is not known, leave it out. The agent then says "આ માહિતી મારી પાસે નથી".

Owner: the forms and PDF side (tasks A6.1–A6.3).
