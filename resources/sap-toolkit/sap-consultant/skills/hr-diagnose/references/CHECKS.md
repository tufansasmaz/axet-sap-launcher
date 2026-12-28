# The checks (measured on NS4, 27.11.2026, date 15.01.2026, 83 employees; C10-C12 on 30.11.2026)

| id | finds | reads | NS4 |
|---|---|---|---|
| C1 | time constraint 1 infotypes (0000 0001 0002 0007 0008): an overlap, a gap, a last record not ending 31.12.9999, IT0001/0007/0008 starting after the hire (IT0002 starts at birth) | `PA0000`..`PA0008` (unlocked records) | 0 |
| C2 | an active employee (IT0000 STAT2 3) without IT0001 or IT0002 on the date; without IT0007 or IT0008 when in a payroll area that pays | `PA0000`, `PA0001`, `PA0002`, `PA0007`, `PA0008`, `T549A` | 2: employees 17 and 43 are hired and have no IT0001 at all |
| C3 | INFO: IT0001 without a real position while PA-OM integration is on (`T77S0 PLOGI ORGA`) | `PA0001`, `T77S0` | 36 on the default position 99999999 or 00000000 |
| C4 | IT0001's position is not an object S of the active plan version on the date | `HRP1000` | 1: employee 3 points at 50001442, which is a work center (A) |
| C5 | the position has no holder relation S A008 P to the employee on the date | `HRP1001` | 0 |
| C6 | IT0001's org unit is not the position's (S A003 O) | `HRP1001` | 5: employees 47, 48, 50, 51, 52 carry org unit 00000000 on a position that belongs to 50001029 / 50001035 |
| C7 | an employee in a payroll area that pays and has no control record | `T569V`, `T549A` | 0 |
| C8 | INFO: a control record whose period ended two months or more before the date | `T569V`, `T549Q` | 1: area 01 stands at 2020/01 |
| C9 | an active employee in a payroll area that pays without IT0008 on the date | `PA0008` | 0 |
| C10 | IT0007's work schedule rule is not in T508A for the employee's groupings (ZEITY from T503, MOFID/MOSID from T001P) | `PA0007`, `PA0001`, `T503`, `T001P`, `T508A` | 0 (37 employees checked) |
| C11 | two full-day absences (IT2001, ALLDF) of one employee overlap | `PA2001` | 0 |
| C12 | an absence quota (IT2006) still valid on the date with more deducted than granted | `PA2006` | 0 |

## Calibration (what the first run reported, and why it was wrong)

The first run reported 253 findings. Three rules made it 8 real ones and 37 information lines:

- **Area 99 is "no payroll".** Its period modifier is 00; 61 employees in it were reported for
  having no control record and 58 for having no basic pay. Only areas with a period modifier
  other than 00 are payroll areas now (C2, C7, C9).
- **IT0007 and IT0008 are owed only where payroll runs.** C2 reported 76 employees of area 99
  without IT0007.
- **A default position is a state, not an error** (C3), and neither is an old control record (C8).

## What PA30 does not let happen

Moving employee 95 into payroll area T0, which has no control record, was refused by the standard
itself (RP 136, measured). C7 therefore finds what came in another way: a data load, a migration,
a direct table change. The same holds for C1 gaps and overlaps: PA30 keeps time constraint 1;
loads do not.
