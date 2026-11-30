# mock_demo_form: specimen pack for development

A fictional 1-page form ("Bolo Seva Demo Bank"). It is **not** a bank form. the conversation engine and the browser app use it
until the real SBI pack works (docs/design-rules.md).

| File | Content |
|---|---|
| `form.pdf` | Generated from `fieldmap.json` by `backend/scripts/make_mock_form.py` |
| `source.json` | Provenance. `specimen: true`. `sha256` is the hash of `form.pdf` |
| `fieldmap.json` | 8 positions: the 6 contract fields, `guardian_name` and `applicant_signature` |
| `services.json` | One service, `demo`: requires 4 fields, skips `pan` and `amount` |
| `rules.json` | `minor`: an applicant under 18 adds `guardian_name` |

Fields:

| id | type | placement | note |
|---|---|---|---|
| `full_name` | `name` | comb, 24 cells | upper case |
| `dob` | `date` | comb, 8 cells | printed `DDMMYYYY` |
| `gender` | `enum` M / F / T | checkbox_group | |
| `mobile` | `mobile_in` | comb, 10 cells | |
| `pan` | `pan` | comb, 10 cells | skipped by `demo` |
| `amount` | `inr_amount` | line | skipped by `demo` |
| `guardian_name` | `name` | comb, 24 cells | added by the `minor` rule only |
| `applicant_signature` | none | region | `leave_blank`, never printed |

## Change the form

1. Edit `fieldmap.json`.
2. From `backend/`: `python scripts/make_mock_form.py`. This rewrites `form.pdf` and the `sha256` in `source.json`.
3. Run `pytest`. A test fails if `form.pdf` is out of date.

Sample answers: `backend/tests/fixtures/mock_demo_record.json`.

## Fields to verify

None. The PDF is drawn from this field map, so each position is exact by construction.
