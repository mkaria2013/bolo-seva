# Bank of Baroda — Re-KYC form for individuals, Gujarati

The bank's own one-page Gujarati file, byte for byte. Its boxes are very small
(5.8 points high), so everything is printed at 6 points. Every position was
measured from the page.

## Services

- `rekyc_no_change` — the self-declaration: ticks "no change in my address or
  contact" and fills the person's details.
- `rekyc_address_change` — ticks "changed, as below", writes the new permanent
  address, and marks the proof as one for the permanent address.

## Decisions to check with a branch

1. The name row has three parts split by double lines. We read them as a title
   (left blank), the name with any middle name (25 boxes), and the surname
   (9 boxes). A surname longer than 9 letters is refused with a clear message.
2. The date of birth has three boxes, then four. We print the day in the first
   box, the month in the second and the year in the four; the third box stays
   empty.
3. The income row prints "૭.૫-૧૦ લાખ" and has no 5-7.5 lakh box. We read that
   box as 5 to 10 lakh, so every income has a box.
4. The address grid's cells are uneven and run past the page edge, so the
   address lines are written along their rows, not one letter per cell. The
   mobile number and the PIN code are one digit per cell.
5. The customer ID, the CKYC number, the second (postal) address, the
   telephone row and the details of the documents are left for the branch.
