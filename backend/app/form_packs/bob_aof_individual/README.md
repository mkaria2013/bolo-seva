# Bank of Baroda — Account Opening Form for Individuals

The PDF in this folder is the bank's own published file, byte for byte as
downloaded. We added nothing to it. `source.json` records where it came from
and its SHA-256.

## Fields to verify against a branch copy

Nobody has checked this map against a printed form. Every field is marked
`verified: false`. Check these before anyone signs a printed output:

1. **Every comb pitch.** The scanner measured the cell width from the page
   rules. A pitch that is off by a point drifts across 25 cells.
2. **`mobile`.** The label says "with country code" and the comb has 13 cells.
   We write 10 digits from the first cell. If the first cells are for the
   country code, the digits sit in the wrong boxes.
3. **`gender` is not mapped.** The form uses M / F / T tick boxes and the
   scanner proposed a line, which printed the word on top of the label. Map
   the three boxes as a `checkbox_group` and add the field back.
4. **`dob`.** Confirm the box wants DDMMYYYY and not DD/MM/YYYY.
5. **PAN.** The scanner found a 7-cell comb next to the PAN label. A PAN is 10
   characters, so that reading is wrong. PAN is left out of this pack until
   somebody looks at the page.
6. **The joint-holder and nominee sections.** Pages 4 and after repeat the name
   fields for a second holder. They are not mapped.
7. **Which page a signature belongs to.** We kept the regions the scanner found
   on pages 1 to 4 and left them empty, which is always safe.

## What is not mapped

The form has 20 pages and the scanner proposed 610 positions. This pack maps 13
value fields for one service. Everything else is out of scope for now.
