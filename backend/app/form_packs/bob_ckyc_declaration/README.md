# CKYC supplementary declaration for individuals

The PDF in this folder is the bank's own published file, byte for byte
as downloaded. We added nothing to it.

## What is mapped

Four character-cell fields on the English page: the full name as it reads
on the ID, the mother's name, the maiden name and the place of birth. One
signature area stays empty by design.

## What is not mapped, and why

1. **The tick-box groups.** Gender, marital status, citizenship,
   residential status and occupation type are tick boxes. The scanner read
   each option caption as a separate text line. Printing a word on a
   caption is worse than leaving the box empty, so they are out. Map them
   as `checkbox_group` placements before adding them back.
2. **The split dates.** Page 6 writes a date as three combs, of 2, 2 and 4
   cells, for DD, MM and YYYY. Our `date` type renders into one box, so a
   split date needs three fields or a new placement type.
3. **The Aadhaar row.** The scanner found a 2-cell comb beside the Aadhaar
   label. That is the document type code, not the number.
4. **The address block and the document rows.** Not mapped.
5. **The Hindi pages.** Pages 1 to 4 repeat this form in Hindi. Only the
   English page is mapped.
