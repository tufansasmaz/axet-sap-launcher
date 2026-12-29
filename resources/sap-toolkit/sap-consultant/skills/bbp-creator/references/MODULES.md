# Module detection and per-module substance

Read this before detecting the module(s) (the Module scope & detection section of SKILL.md), and again only when a chapter's
module is not one you have already looked up here.

## Signals in the source documents

Match the meeting notes / Fast Scan Q&A / WS plan titles and content against process vocabulary
— never the user's phrasing:

| Signals in the source documents | Module |
|---|---|
| purchase requisition/order, vendor/supplier, goods receipt, invoice verification, sourcing, contracts | **MM** (Materials Management) |
| sales order, delivery, billing, pricing, customer, returns | **SD** (Sales and Distribution) |
| GL posting, AP/AR, cost center, profit center, closing, asset accounting | **FI/CO** (Finance / Controlling) |
| production order, BOM, routing, work center, MRP, capacity planning | **PP** (Production Planning) |
| inspection lot, quality notification, sampling, certificate of analysis | **QM** (Quality Management) |
| maintenance order, equipment, functional location, breakdown | **PM** (Plant Maintenance) |
| recruiting, employee master, payroll, time management | **HR** |
| WBS, project, network activity, milestone | **PS** (Project System) |
| warehouse task, storage bin, wave, EWM-specific movements | **EWM** |

Several modules can be in scope at once (an MM document may still reference SD or PP where
processes cross module boundaries) — normal; keep each chapter scoped to its own module/topic
and note a cross-module dependency inline only where the source material says so.

## Module-specific content guidance

The document structure is identical for every module; only the substance under each heading
changes. A checklist of what `2.1 Current Situation` and `4. Functional Design` typically cover
— always driven by what the sources say, never invented, and in 2.1 never as SAP (rule 1):

| Module | Typical As-Is / Functional Design substance |
|---|---|
| MM | requisition/PO approval flow, vendor master governance, source lists/contracts, goods receipt & invoice verification, inventory/warehouse movements, returns, subcontracting, scrap |
| SD | quotation/order entry, pricing & condition records, availability check, delivery & shipping, billing, credit management, returns/complaints |
| FI/CO | chart of accounts, document types & posting keys, AP/AR processes, cost center/profit center assignment, period-end close, asset accounting |
| PP | material requirements planning, BOM/routing maintenance, production order execution & confirmation, capacity leveling, backflushing |
| QM | inspection plan/type setup, sampling procedures, inspection lot processing, usage decision, quality notifications, certificates |
| PM | maintenance order types, equipment/functional location hierarchy, preventive maintenance plans, breakdown handling, spare-parts linkage |
| HR | organizational structure, employee master data, time/payroll integration, approval workflows; the HR sub-headings of chapter 4 are in `HR_SECTIONS.md` |
| PS | WBS structure, project types, budgeting, network activities, milestone billing |
| EWM | warehouse structure (storage types/bins), inbound/outbound process, wave management, physical inventory |
