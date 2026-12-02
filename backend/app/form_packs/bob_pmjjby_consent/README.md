# PMJJBY consent-cum-declaration form (Bank of Baroda)

Pradhan Mantri Jeevan Jyoti Bima Yojana: the form a savings-account holder
signs to join the scheme and to allow the yearly premium to be debited.

The PDF in this folder is Bank of Baroda's own published file, byte for byte
as downloaded. We added nothing to it.

| | |
|---|---|
| Linked from | https://bankofbaroda.bank.in/download-forms |
| File | https://bankofbaroda.bank.in/-/media/project/bob/countrywebsites/india/content/download-forms/personal/you-can-see-below-links-also/pmjjby-consent-merged-form-22-28.pdf |
| Downloaded | 2 December 2026 |
| SHA-256 | `41effe57cd0cb4196d7970f5cf61a0da2bb5883bc0f680930016631b78d9e0e7` |
| Pages | 7 (1 to 4 Hindi, 5 to 7 English; the file's own date is 20 November 2026) |

## What this form does and does not do

Bolo Seva fills the paper. The citizen signs it and hands it to the branch.
**Nobody is enrolled and no premium is debited through this application.** We
never contact a bank or an insurer.

## What is mapped

The English copy only (pages 5 to 7). All the citizen's boxes of the table on
page 6: name, father's or husband's name, address, city, district, state, PIN
code, mobile, account number, IFSC, Aadhaar, PAN, e-mail, date of birth, the
nominee's name, address, date of birth and relationship, the nominee's mobile,
and, when the nominee is under 18, the guardian's name, address and
relationship. The form's "Date" is filled with today's date without a question.

Asked first: the date of birth. Outside the scheme's age range the agent says
so and asks nothing more (see `rules.json`, which cites the rule and its date).

Left empty by design: the citizen's signature, the bank official's signature,
date and stamp, and the whole of page 7 (office use and the bank's
acknowledgement slip).

## What is not mapped, and why

1. **The Hindi copy (pages 1 to 4).** It is the same form again. We print the
   English copy only; the Hindi pages come out blank.
2. **"Rs. ______ (applicable premium)" on page 5.** The amount depends on the
   month of enrolment. The branch writes it. We do not print money on this form.
3. **"Name of the KYC document submitted" and "KYC Id number"**, and the dashes
   in "I hereby enclose a copy of my ------". When the document is an Aadhaar
   card the Id number is an Aadhaar number, and a plain text box would not get
   the masking an Aadhaar box gets (the agent never speaks an Aadhaar number in
   full). So these stay for the pen. The Aadhaar number has its own box, which
   is mapped.
4. **Name of insurer and master policy number** (page 5). Pre-printed or
   written by the bank.
5. **E-mail and mobile of the guardian, e-mail of the nominee.** Rarely needed;
   write them by hand.

## How it was mapped

Not with `scripts/make_pack.py`. The form is a four-column table and each label
runs over two lines. The scanner's proposal named sub-phrases of those labels
("Date", "holder", "name") whose occurrence numbers the filler counts
differently, so several proposed boxes landed on the wrong row. Each box here is
anchored to the first line of its own label and measured from the table's
printed rules. `make_pack.py` lists this pack with no picks, so running it
cannot overwrite this map.

## Fields to verify against a branch copy

1. **Every position.** All fields are `"verified": false`.
2. **Room.** The value columns are narrow (about 108 and 93 points). Values
   print in 7-point capitals on two lines; the nominee's and guardian's names in
   6 point on one line (30 letters). A longer value is refused, never cut.
3. **The lien period.** The English page and the Department of Financial
   Services' rules say 30 days; the Hindi page of this same file says 45. We
   print neither. Ask the branch which applies.
4. **Age limit at the edge.** The rule is "50 years (age nearer birthday)". We
   stop only people who are certainly outside (under 18, or 51 and over).
5. **Not eligible, but a sheet can still be made.** The engine has no way to end
   a conversation. After the "outside the age limits" sentence the questions
   stop, but a person who then says yes twice still gets a PDF with only the
   date of birth and today's date on it.

The dated premium, cover and eligibility figures are in
`app/products/scheme_packs/barb_pmjjby_enrol.json`, with their sources.
