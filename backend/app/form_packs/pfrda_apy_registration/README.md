# Atal Pension Yojana (APY) subscriber registration form

The form a savings-account holder gives to the branch to open an APY account
and to allow the contribution to be debited.

The PDF in this folder is the official published file, byte for byte as
downloaded. We added nothing to it.

| | |
|---|---|
| Linked from | https://www.npscra.proteantech.in/nsdl-forms.php |
| File | https://www.npscra.proteantech.in/nsdl/forms/APY_Subscriber_Registration_Form.pdf |
| Downloaded | 2 December 2026 |
| SHA-256 | `7673d3db86008658f8d23ebda80a7709d3f62d0f32c84eb452ecb92cd1df51d7` |
| Pages | 4 (page 1 the form, pages 2 to 4 the FATCA/CRS declaration; the file's own date is 4 January 2018) |

## Whose form this is

**Not a bank's.** It is the scheme's form, published by the Central
Recordkeeping Agency for NPS and APY (Protean, appointed by PFRDA) and addressed
to "The Branch Manager, ... Bank / Dept. of Post". Every bank takes it.

`source.json` needs a four-letter bank code. This pack uses `PFRD` with the name
"Atal Pension APY (PFRDA's scheme form, for any bank)". That is the issuer, not
a bank. In the conversation it shows as one more choice in the "which bank?"
question, after the banks, and saying "અટલ પેન્શન" or "APY" picks it. Bank of Baroda's download page had
its own PMJJBY and PMSBY forms but no APY form on 2 December 2026, which is why
this pack is not under Bank of Baroda.

Two other copies were looked at and not used: the copy on jansuraksha.gov.in
(`Files/APY/ENGLISH/ApplicationForm.pdf`) is an image-only scan with no text
layer, and its "Department of Post" copy is the post office's version.

## What this form does and does not do

Bolo Seva fills the paper. The citizen signs it, or gives a thumb impression,
and hands it to the branch. **No account is opened and no money is debited
through this application.** We never contact a bank or PFRDA.

## What is mapped (page 1)

Bank account number, bank name, branch; Shri / Smt. / Kumari; full name; date of
birth; mobile; e-mail; Aadhaar; married yes or no, and the spouse's name when
married; the nominee's name and relationship; when the nominee is a child, the
nominee's date of birth and the guardian's name; the three yes/no boxes (other
statutory social security scheme, income-tax payer, FATCA/CRS); how often to
contribute; the pension amount; the place. The form's "Date" is filled with
today's date without a question.

Asked first: the date of birth, then "do you pay income tax". Outside the age
range, or for an income-tax payer, the agent says so and asks nothing more (see
`rules.json`, which cites each rule and its date).

Left empty by design: the signature / thumb-impression box, "Contribution Amount
(to be filled by the Bank)" and the acknowledgement block.

## What is not mapped, and why

1. **Pages 2 to 4, the FATCA/CRS declaration.** Needed only when the FATCA
   answer is yes. The agent then says these pages must be filled by hand.
2. **The "Age" box.** The engine has no box that works out an age from the date
   of birth. Write it by hand.
3. **The spouse's and the nominee's Aadhaar numbers.** Another person's Aadhaar
   number is not something the applicant should read aloud to a kiosk.
4. **The two blanks in "To The Branch Manager, ____ Branch, ____ Bank".** The
   first is too short for most branch names; a value that does not fit would
   block the whole form.
5. **Contribution amount.** The bank fills it from the scheme's table.

## How it was mapped

Not with `scripts/make_pack.py`. The scanner read the tick boxes as text lines
and counted repeated labels ("Yes", "No", "Date") differently from the filler.
Each box here is measured from the page's own rules and tick-box rectangles and
anchored to a label next to it. `make_pack.py` lists this pack with no picks, so
running it cannot overwrite this map.

## Fields to verify against a branch copy

1. **Every position.** All fields are `"verified": false`.
2. **Is this the current form?** The file is dated January 2018 and is what the
   agency's forms page serves today. A third-party site says a revised form is
   required since October 2025; we found no official page that says so. Ask the
   branch before relying on it.
3. **Mobile number.** The row has 13 cells. We print the 10 digits from the
   first cell. Confirm the branch does not expect "+91" first.
4. **Age limit at the edge.** We stop only people who are certainly outside
   (under 18, or 41 and over).
5. **Not eligible, but a sheet can still be made.** The engine has no way to end
   a conversation. After the "not eligible" sentence the questions stop, but a
   person who then says yes twice still gets a nearly empty PDF.

The dated eligibility and pension figures are in
`app/products/scheme_packs/pfrd_apy_register.json`, with their sources.
