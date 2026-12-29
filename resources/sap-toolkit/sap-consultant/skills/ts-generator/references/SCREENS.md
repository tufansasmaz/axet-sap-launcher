# §2.6: every screen as a picture

Read before writing §2.6. SKILL.md keeps the four cases as one line each; this is the
full text, moved on 2026-11-20, unchanged.

## §2.6 User interface: every screen as a picture (from SKILL.md)

#### §2.6 User interface: every screen as a picture

A development with a screen — a selection screen, an ALV list, a Dynpro, a popup, a
Fiori app — shows each one in §2.6 **as a picture**, not only as a field list. Until
2026-09-29 the FS carried the mock-up pictures (fs-generator §7) and the TS did not,
so the developer read the screen in one document and its logic in another.

1. **The FS has pictures → the same pictures.** Take the image lines from the FS's
   section 7 (or the `ekran-maketi-<konu>-*.png` beside the FS or in the project's
   mock-up folder when the FS came as a PDF) and reuse them, one per screen, with the
   same order and names. Do not redraw a screen the customer already approved.
2. **No pictures, but a screen → draw it.** Build the mock-up with `screen-mockup` (a
   Dynpro) or `fiori-mockup` (a Fiori app) from the FS's field and column lists (its
   skeleton, its house style) and run
   `mockup.py <src.html> --fs-dir <TS output folder>`: it writes one PNG per screen
   and popup and prints the image lines relative to the TS. Say in §2.6 that the
   picture was drawn for the TS and has not been through the customer.
   The pictures are **embedded in the TS**, never replaced by "see the FS's screens":
   not everyone who reads the TS has the FS. They are not FS text copied into the TS,
   and the page budget is met elsewhere.
3. **Under each picture, the TS's own detail** — what the FS does not say:
   - selection screen: each parameter / select-option → data element, obligatory,
     default, F4 source, `AT SELECTION-SCREEN` checks with their messages (§2.7);
   - ALV: the field catalogue (column → field, data element, key / hotspot / sum /
     edit), layout variant, toolbar buttons with their function codes and handlers;
   - Dynpro / popup: screen number (§3.2 of the naming standard), PBO / PAI modules,
     GUI status and function codes, the fields and their checks.
4. **No screen at all** (an interface, a background job, a BAdI): §2.6 is not
   written and goes on the out-of-scope line.

If `screen-mockup` is not installed for this role, write §2.6 as text, say that the
screens are not pictured, and name the skill that would draw them — do not leave the
section looking complete.
