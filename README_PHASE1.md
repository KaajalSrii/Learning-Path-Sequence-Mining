# Phase 1 - OULAD feasibility audit (revision 3)

## Run
1. Download OULAD (CC-BY 4.0): https://analyse.kmi.open.ac.uk/open_dataset
2. Unzip into `data/raw/oulad/` (never edited). Needed: studentInfo.csv,
   studentRegistration.csv, courses.csv
3. `pip install -r requirements.txt`
4. `python research_engine/audit/oulad_audit.py --data-dir data/raw/oulad --out-dir outputs/audit --min-support-count 10`
   Optional: `--two-step-days 335 --one-step-days 90` (defaults).
5. Read `outputs/audit/audit_report.md`; share it with `audit_summary.json`.

Tests (hand-made fixtures, NOT research data): `python -m pytest tests -q`  -> 23 tests.

## What OULAD documents (official)
B = presentation starting in February, J = October. date_registration and
date_unregistration are days relative to that presentation's own start. Exact calendar
start dates are not published. Pass/Fail/Distinction carry no completion date.

## Formulas
```
key           = year*2 + (0 if B else 1)          # order only, not a date
key_gap       = key(later) - key(earlier)
min_gap_days  = 335*(key_gap//2) + 90*(key_gap%2) # lower bound on start-to-start gap
L_A           = module_presentation_length of the EARLIER module-presentation (courses.csv)
end_A         = date_unregistration_A  if A Withdrawn and the date exists
                else L_A                          # scheduled end; see end_basis
lead_B        = max(0, -date_registration_B)

L0: key_gap == 0                                   concurrent
L1: key_gap >= 1 and NOT (min_gap_days > L_A)      ordered, overlap possible / length missing
L2: key_gap >= 1 and min_gap_days > L_A            scheduled to end before B starts
L3: L2 and (min_gap_days - lead_B) > end_A         B registration after A's end/exit
```
Derivation of L3: B registered at calendar day start_B - lead_B; A ended at start_A + end_A.
Registered after the end  <=>  (start_B - start_A) - lead_B > end_A. The true start gap is
unknown but >= min_gap_days, so the test with min_gap_days is sufficient (conservative).
Missing length, end or registration date never upgrades a pair.

## Why 335 and 90 (month-level worst cases, no calendar dates claimed)
| Case | Worst case inside the named months | Days | Constant |
|---|---|---|---|
| same letter, one year later | Oct 31 -> Oct 1 next year | 335 | 335 per two steps |
| J -> B (single step) | Oct 31 -> Feb 1 | 93 | 90 (rounded down) |
| B -> J (single step) | Feb 28 -> Oct 1 | 215 | 90 is still used (conservative) |

## Worked examples (L_A = 269 is ILLUSTRATIVE; real values come from courses.csv)
| Transition | Example | key_gap | min_gap | L2 test | Result |
|---|---|---|---|---|---|
| B -> J | 2013B -> 2013J | 1 | 90 | 90 > 269 ? no | L1 |
| J -> B | 2013J -> 2014B | 1 | 90 | 90 > 269 ? no | L1 |
| B -> B | 2013B -> 2014B | 2 | 335 | 335 > 269 yes | L2; L3 if lead 10 (325 > 269), only L2 if lead 80 (255 < 269) |
| J -> J | 2013J -> 2014J | 2 | 335 | yes | A withdrew day 120, lead 200: 135 > 120 -> L3 (formal withdrawal date); same learner with Pass: 135 > 269 no -> L2 |

## Three different "ends" (never merged silently; column `end_basis`)
* formal_withdrawal_date - Withdrawn with date_unregistration present (formal exit, not last activity)
* scheduled_end - Pass/Distinction/Fail: module_presentation_length (NOT an actual completion date)
* scheduled_end_withdrawal_date_missing - Withdrawn without a date: later scheduled end (conservative)
Actual completion / result-release dates are not in OULAD and are never used.

## Structural limit
With 4 start periods (2013B, 2013J, 2014B, 2014J) the longest chain in which every step is L2+
has length 2 (only 2013B->2014B, 2013B->2014J, 2013J->2014J). The audit computes this.

## Rules
* Step = learner x module (first observed presentation); repeats add no steps.
* Step outcome = FIRST-attempt outcome; last-attempt / ever-completed stored and compared.
* Duplicate keys analysed before dropping; outcome/registration conflicts quarantine the learner.
* Outcomes: Pass/Distinction completed, Withdrawn withdrawn, Fail failed, missing unknown.
* The verdict is a heuristic indicator, never an automatic rejection.
