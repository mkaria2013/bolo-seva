# NEFT / RTGS paying slip (Form 404)

The PDF in this folder is the bank's own published file, byte for byte
as downloaded. We added nothing to it.

## What this form does and does not do

This is a paying slip. Bolo Seva fills the paper. The user signs it
and hands it to the branch. **No money moves through this
application.** We never contact a bank system, never log in and
never authorise a transfer.

## Fields to verify

1. **The counterfoil.** The form carries a second, shorter set of
   labels for the customer's copy. We map the main set only, so the
   counterfoil prints blank. Map the second set as well before use.
2. **The amount boxes.** `Amount`, `Exchange` and `Total amount` are
   three separate boxes. We fill the words line only, because the
   figure boxes need a check against a printed form first.
3. **`beneficiary_account_no`** is an 18-cell comb. Confirm that an
   account number shorter than 18 digits starts in the first cell.
4. **NEFT or RTGS.** The form asks which one. That tick box is not
   mapped yet.
