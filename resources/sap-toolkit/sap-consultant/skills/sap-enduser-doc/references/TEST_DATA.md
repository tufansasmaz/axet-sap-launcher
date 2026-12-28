# Test data: creating the document a guide stands on (2026-11-25)

A guide shows the program working, and a program often needs a document that does not exist
yet: a log report needs a mail that was sent, a display transaction needs an order, a worklist
needs an open item. Creating it is allowed, **with the consultant's yes for every document**,
on DEV or QA, never production. The same flow as process-test's Step 1b; both skills follow it.

1. **Look first.** Read the table with `adt_call.py adt_sql` for a record that already fits
   (a date range, a plant, a status). Existing data is used as it is and nothing is created.
   On the read-only surface SQL is open for the project team (`ADT_RO_ALLOW_SQL`); where it
   is closed, ask: "Bu koşulu sağlayan bir belge numaranız var mı?"
2. **None fits: propose making one.** Name the transaction and every key input — document
   type, organizational data, customer / material / plant, quantity. Master data comes from
   the FS, the brief, the system or the person, **never invented**. If the master data itself
   does not exist, stop and say so: creating master data is the customer's business.
3. **Rehearse without saving.** One `capture.js` run, visible, that fills every field and stops
   before Save; the session ends and nothing is written. Show the consultant the last
   screenshot (you look at its `review/` copy) and what it says (values, warnings, popups), then ask in chat, one document per
   question: "VA01'de ZOR türünde, 1000/10/00, müşteri 1000017, malzeme X × 1 bir sipariş
   oluşturacağım. Kaydedeyim mi?"
4. **On a yes only:** run the same walkthrough with `"allowSave": true` and the save step (without
   that key every driver refuses a save), `readMessage` right after
   it, a long `settleMs` (45000) on the save, and read the document number from the message
   bar. **No message after a save is not "nothing happened":** put a unique value in a
   reference field (`KIT-<task>-<time>`) and look for it before any second run — a second run
   is a second document. A no: the guide uses what exists, or stops and says what is missing.
5. **Record it.** `SESSION_HANDOFF.md` ("Cevaplar": who said yes, when) and the guide's test
   data: the document number and how it was made, so whoever comes later can reverse it. In a
   customer form (`guide.json`) the created document is a `test_data` row with its real number.

Then capture the guide's own walkthrough on that data. One yes is not a yes for the next
document; ask again on QA too. Production: never — the declared tier `PRD` is a hard stop.

## A program that changes more than your record

Some programs post, close or send for **every** record that fits, not only the test document: a
batch job without a selection screen, or one whose selection cannot be narrowed to one record.
Running it for a guide or a test can then close other people's open items.

1. **Before the run,** read from the program's source what it selects and what it changes, and list
   with `adt_sql` the records it would take now. Source or list not readable: say so; that is
   not "nothing affected".
2. **Can it be narrowed** to the test document (selection screen, variant)? Do that.
3. **Otherwise show the list** (how many, which, whose) and ask for this run on its own; the yes for
   the test document does not cover it: "Bu program 12 açık bildirimi daha kapatacak (liste
   yukarıda). Yine de çalıştırayım mı?" A test or simulation mode is used first when it has one.
4. A no, or records nobody can speak for: do not run it. The guide says what is missing.

A program that only reads needs none of this. Production: never.

## Taking a test document back

Cancelling or reversing a test document (a delivery's goods issue, an invoice, a goods movement,
an order) is the same kind of step and is allowed the same way: on an SAP screen, DEV or QA, a yes
per document, never production. The read-only line of the project is about ADT, not about this.

1. **Whose document is it?** One this kit made is in `SESSION_HANDOFF.md` or `tests.json`. Any
   other needs the consultant to say, for that number, that it is a test document they may take
   back. Unsure, or somebody else's: do not touch it.
2. **Read its state first** with `adt_sql`: does it exist, is it already reversed, what follows it.
   The last document goes first (invoice, then goods issue, then delivery, then order).
3. **Use SAP's own reversal** for that document type (goods issue VL09, billing document VF11,
   material document MIGO "Cancellation" or MBST, accounting document FB08), never a deleted table row and
   never a lock removed to get past a message. The reversal is itself a posting and stays in the
   system: say so. The reversal reason and the posting date come from the person, not from you.
4. **Rehearse, then ask,** one document per question. The rehearsal stops before the button that
   posts; in VL09 and MBST that button is not called Save. "VL09'da 80001234 teslimatının mal
   çıkışını bugünün tarihiyle ters kaydedeceğim. Ters kayıt belgesi oluşur ve geri alınamaz. Yapayım mı?"
5. **On a yes only,** post once (in WebGUI with `"allowSave": true`: a button that posts is held like Save), `readMessage`, and read the new state from the tables. No message:
   look before any second run. Record the reversal document beside the original.
