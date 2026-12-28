# HR scenario library

`scan_doc_types.py --module PA|PT|PY|TV` lists what the system uses; this file turns each kind into
scenarios the HR consultant role can **run on DEV with the kit** and whose expected result the kit
can **read back** -- not a scenario someone executes by hand and describes. The commands are
`hr-test-data`'s (`hr_data.py`); every write there runs in SAP's own check mode first and needs the
consultant's yes. Results go to the same CSV as any other module (`module` = PA, PT, PY or TV,
`doc_kind` = the name the scan printed), so `coverage.py` reports them unchanged.

TC-IDs: `TC-HR-<module>-<nn>`, e.g. `TC-HR-PT-03`. A scenario that verifies two kinds (an absence
that also deducts a quota) gets **one results row per kind**, same TC-ID: coverage counts rows by
kind and type, so a second kind proven but not written down stays "not tested".

Measured on NS4 (01.12.2026), TC-HR-PT-01: employee 29, one day of absence `0100` on 26.05.2020,
time evaluation TM00. Before: errors 01 and 44 on the day, no absence. After: ZES `0020` Absence
7.20 h, no error on the day, quota `10` used 3 -> 4 days. Two rows (absence `0100`, quota `10`),
`coverage.py`: 2 of 7 PT types covered. The record was deleted afterwards.

**Before writing one:** a code the scan shows with two texts means different things in different
groupings (on NS4 `0100` is "Leave workers/employees" in one absence grouping and "Evlilik" in
another, `10` a quota in two). Check which grouping the employees who use it belong to
(`T001P`: `MOABW` for absences, `MOZKO` for quotas, `MOLGA` for wage types) and write the scenario
for that one, or one per grouping in use.

## PA -- personnel actions and payroll areas

| Kind | Scenario | Steps (kit) | Expected result, read back |
|---|---|---|---|
| Personnel action `01` (hiring) | Hire one test employee with the project's infogroup | `hr_data.py hire --plan <plan>` (check), then `--yes` | `[VERIFIED]` per employee; IT0000, IT0001, IT0002 read back with the plan's values; the first missing field otherwise, with SAP's message |
| Personnel action that changes IT0001 (`02` reassignment) | Move a test employee to another org unit / subarea from a date | `hr_data.py ins --infty 0001 --begda <date> --field ...` | the new IT0001 record from that date; a payroll simulation shows two WPBP splits |
| Payroll area in use | Simulate payroll for one employee of the area | `hr_data.py simulate --pernr <n>` | not rejected; the RT the test case names (net, a wage type); for Turkey `tr_payroll.py result` explains it |

A payroll area without payroll (`99` on NS4) gets no payroll scenario; write the time or travel
scenario that area is used for instead, and say so.

## PT -- time

| Kind | Scenario | Steps (kit) | Expected result, read back |
|---|---|---|---|
| Absence type in use | Record the absence and evaluate the day | `hr_data.py ins --infty 2001 --subty <type> --begda <day> --endda <day>`, `time-eval --to <period end> --day <day>` | the day's time types (ZES) show the absence; the quota it deducts shows `used` + n in the quota line |
| Attendance type in use | Record the attendance and evaluate the day | `ins --infty 2002 --subty <type> --field BEGUZ=... --field ENDUZ=...`, `time-eval --day <day>` | ZES shows the attendance hours (on NS4 0800 gave 7.50 productive hours, flextime -0.50); errors 01/44 gone for that day |
| Absence quota in use | Generate or deduct the quota | `time-eval --to <period end>` after an absence that deducts it | the quota line (entitlement, used) of the summary; `hr-diagnose` explains a quota that does not move |

A time evaluation that stops on the first day is not a failed scenario but a blocked one: run
`hr_errors.py explain --log <log>` and record it `BLOCKED` with the cause (on NS4 the missing periods
of modifier 03 stopped every employee until they were generated).

## PY -- wage types in IT0014 / IT0015

| Kind | Scenario | Steps (kit) | Expected result, read back |
|---|---|---|---|
| Recurring payment/deduction (IT0014) | Give a test employee the wage type and simulate | `ins --infty 0014 --subty <lgart> --begda <date> --field BETRG=<amount>`, `simulate` | the wage type in RT with the amount; for Turkey `tr_payroll.py result` places it (gross, tax base, SGK base) |
| Additional payment (IT0015) | One-off payment in a period and simulate | `ins --infty 0015 --subty <lgart> --begda <date> --field BETRG=<amount>`, `simulate` | the wage type in RT of that period only |

## TV -- travel expenses

| Kind | Scenario | Steps (kit) | Expected result, read back |
|---|---|---|---|
| Expense type in use | A trip with a receipt of the type | `hr_data.py trip --receipt "<type>;<amount>;<cur>"` (check), `--yes` | SAP's check passes; amounts (receipts, reimbursed, to be posted) |
| Per diems of the trip provision variant | A multi-day trip with meals / accommodation per diems | `trip ... --meals-per-diem --accommodation-per-diem` | per diem amounts equal to the variant's rates (`T706V`) for the days |
| Settlement | Settle the test trip | `trip-settle --trip <n>` (test), `--yes` | ABREC 2; ROT lines per wage type (`trips --trip <n>`) |
| Posting (simulation) | Simulated posting run of the settled trip | `trip-post --trip <n>`, then `trip-post-delete --run <r> --yes` | "Trip was successfully included in posting run"; posting lines (vendor line with the employee's vendor, expense lines with account, cost center, tax code). On NS4 it needed an employee vendor, IT0017 without a company code and number range `HRTR_PDOC` first (hr-test-data `references/TRIPS.md`); until then `BLOCKED` with the run's message |

A scan with no expense type in use (NS4 had none) still gets these scenarios if the project will use
travel: the floor is the scan's types, not a ceiling.

## Cleaning up

Every scenario's test data carries the plan's marker (`Kit-` by default) and is removed with the kit:
`delete-employee` / `teardown` for employees, `del` for infotype records, `trip-delete` for trips,
`trip-post-delete` for simulated posting runs. Customizing a scenario needed (`hr-config`) stays on the
consultant's request; list it in the test report.
