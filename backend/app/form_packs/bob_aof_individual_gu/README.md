# Bank of Baroda — Account Opening Form for Individuals, Gujarati (F-401)

The PDF in this folder is the bank's own Gujarati file, byte for byte as
downloaded from its regional-language forms page. We added nothing to it.
`source.json` records where it came from and its SHA-256, so an upload of the
same file is recognised as this form.

The file has no text layer: each of its 9 pages is a picture. Every position in
`fieldmap.json` is therefore absolute, in PDF points with y up. They were
measured from the page pictures at 288 dpi: each comb cell and tick box was
found as an enclosed white square, and the name rows were split at the faint
guide letters printed in them (FIRST NAME from cell 1, MIDDLE NAME from cell 12,
LAST NAME from cell 24 of 34).

## What this pack fills

One service, an adult's savings account, with the same questions as the
English form (`bob_aof_individual`), except the permanent address (see below).
Page 1: name, father's name (the "પિતા" tick is marked), date of birth, gender,
marital status, occupation, yearly income, PAN (optional), mobile with +91,
email (optional). Page 2: the current address in section 4 ("વર્તમાન" ticked),
city, district, state, PIN code and country code; the address for letters in
section 5 ("પત્રવ્યવહાર" ticked).

## Decisions to check with a branch

1. **Two addresses, not three.** This form has section 4 (the address, with
   ticks for current / permanent / overseas) and section 5 (the address for
   letters). The English form's three addresses do not fit. We print the current
   address in section 4 and tick "વર્તમાન" only; the permanent address is not
   asked. If the branch reads section 4 as the permanent address, change the tick.
2. **Occupation.** The form has 26 occupation boxes; our six answers go to:
   salaried → પ્રા. ક્ષેત્ર (private sector), self-employed → અન્ય સ્વરોજગાર,
   professional → અન્ય વ્યાવસાયિક, housewife → ગૃહિણી, student → વિદ્યાર્થી,
   others → વર્ગીકૃત નથી. A government employee is ticked as private sector.
3. **City and district.** The postal directory gives the district. It is printed
   in both the city / village box and the district box, as the customer
   confirmed it as "city and state".
4. **Email.** The row has 23 cells. Most addresses are longer, so the email is
   written small along the row instead of one letter per cell.
5. **Marital status.** Only married and unmarried are offered, as in the English
   form; the other boxes (separated, single, divorced, de facto) stay empty.

## What is not mapped

A child's account (the guardian rows): the rules refuse it and send the
customer to the English form. Joint holders, nominee, the KYC document
section, FATCA, services (page 3 and after), and every signature, photo and
office-use area. Nobody has checked this map against a printed branch copy:
every field is `verified: false`.
