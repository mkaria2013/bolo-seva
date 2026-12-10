# Bank of Baroda — Customer Request Form, Gujarati

The bank's own Gujarati file, byte for byte. Its Gujarati text is typed in an
old font, so the file's words are wrong, but the positions of its dotted lines
and tick boxes are exact; every position here was measured from them.

## Services

Each service is one request of the form, with its tick box marked and "1" in
the count of requests on page 3. The header (branch, name, account number,
mobile) is asked every time; the bank's name and today's date are printed.

- `address_change` — item 2: which address (permanent, for letters, both), the
  new address on the left-hand lines, its city, state and PIN code on line 3,
  and the address proof that will be attached.
- `aadhaar_seeding` — item 4: link the Aadhaar number for DBT.
- `pan_update` — item 6. `email_update` — item 7.

## To check with a branch

1. The address block has two columns of three lines. We read them as one
   address written on the left; the ticks say which address it replaces.
2. The PAN box is offered as an address proof by the form; we leave it out of
   the address-proof choices, as PAN carries no address.
3. The second applicant and every other request on pages 1 to 3 are not mapped.
