# Repairs on real exam sessions

Made by `python -m evals.real` on Darwin arm64, one processor core per repair, up to 60 seconds for each option. No AI is involved: this tests the solver and the checker.

The enrolments, rooms and exam times are from the examination track of the
[2007 International Timetabling Competition](https://orca.cardiff.ac.uk/id/eprint/11333/), which its authors describe as real-world instances.
In each session the busiest hall was found closed one morning, for the whole day. That was done for the five worst days, so these are the hardest closures, not typical ones.

**Of 40 closures, 30 were repaired, 9 were proven to have no repair, and 1 ran out of time.** `checker.py`, which shares no scheduling
code with the solver, passed all 86 options. 85 of them were proven to move students as little as possible, given the options before them.

| File | Exams | Students | Exam places | Halls | Times | Linked exams | Repaired | No repair exists | Out of time | Typical | Slowest |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `exam_comp_set1` | 607 | 7,883 | 32,380 | 7 | 54 | 12 | 5 of 5 | 0 | 0 | 17.2 s | 83.8 s |
| `exam_comp_set2` | 870 | 12,484 | 37,379 | 49 | 40 | 12 | 5 of 5 | 0 | 0 | 0.3 s | 0.5 s |
| `exam_comp_set3` | 934 | 16,365 | 61,150 | 48 | 36 | 168 | 5 of 5 | 0 | 0 | 0.3 s | 94.9 s |
| `exam_comp_set4` | 273 | 4,421 | 21,740 | 1 | 21 | 40 | 0 of 5 | 5 | 0 | 0.9 s | 26.9 s |
| `exam_comp_set5` | 1,018 | 8,719 | 34,196 | 3 | 42 | 27 | 5 of 5 | 0 | 0 | 4.8 s | 57.8 s |
| `exam_comp_set6` | 242 | 7,909 | 18,466 | 8 | 16 | 22 | 0 of 5 | 4 | 1 | 0.0 s | 60.3 s |
| `exam_comp_set7` | 1,096 | 13,795 | 45,493 | 15 | 80 | 28 | 5 of 5 | 0 | 0 | 0.5 s | 0.9 s |
| `exam_comp_set8` | 598 | 7,718 | 31,374 | 8 | 80 | 20 | 5 of 5 | 0 | 0 | 0.3 s | 4.5 s |

"No repair exists" is an answer, not a failure: with the hall gone, no timetable keeps every rule. The app then shows which rule could bend and what it would cost.
`exam_comp_set4` has a single hall, so closing it for a day leaves nowhere to go.
A search that needs nearly all of its 60 seconds can end either way from one run to the next.

## What was decided before the first run

The test and the way closures are chosen were committed before the first repair was run. After it, the search was made faster and exactly repeatable, and these are the results of the final version on the same rule.

- Every hard rule in the files is kept: no student in two places at once, seats, exam lengths, exams that must come after, with or apart from another, and exams that need a hall to themselves.
- On top of those, Replan's own rules: at most two exams a day for any student, and a day's notice (three exam times) of a new time.
- The files hold the problem, not the timetable that was used, so `first_timetable` in `evals/real.py` makes a valid one to start from.

## What this does not show

- The files name no invigilators and treat Saturday as a normal exam day, so those two rules are not tested here.
- Some files list the same rooms, so eight sessions does not mean eight universities.
- The website's timetable view and its CSV files still give each exam a hall to itself. Shared halls, exam lengths and linked exams are in the solver and checker only.

`tests/test_shared.py` checks `replan/shared.py`, which solved these, against the exact model on random small universities.

## Every closure

| File | Day | Hall seats | Exams hit | Students hit | Result | Options (proven best) | Moved to a new time | Seconds |
|---|---|---:|---:|---:|---|---:|---:|---:|
| `set1` | 2005-04-22 | 260 | 4 | 516 | Repaired | 3 (3) | 445 students, 0 earlier | 15.8 |
| `set1` | 2005-05-11 | 260 | 4 | 512 | Repaired | 3 (3) | 489 students, 0 earlier | 15.0 |
| `set1` | 2005-04-20 | 260 | 7 | 513 | Repaired | 3 (3) | 293 students, 0 earlier | 23.0 |
| `set1` | 2005-04-29 | 260 | 3 | 496 | Repaired | 1 (1) | 649 students, 0 earlier | 83.8 |
| `set1` | 2005-05-10 | 260 | 5 | 509 | Repaired | 3 (3) | 413 students, 0 earlier | 17.2 |
| `set2` | 2005-05-09 | 400 | 6 | 900 | Repaired | 3 (3) | 0 students, 0 earlier | 0.3 |
| `set2` | 2005-05-18 | 400 | 6 | 846 | Repaired | 3 (3) | 0 students, 0 earlier | 0.1 |
| `set2` | 2005-05-04 | 400 | 7 | 725 | Repaired | 3 (3) | 0 students, 0 earlier | 0.5 |
| `set2` | 2005-05-19 | 400 | 6 | 742 | Repaired | 1 (1) | 0 students, 0 earlier | 0.0 |
| `set2` | 2005-05-03 | 219 | 3 | 537 | Repaired | 3 (3) | 0 students, 0 earlier | 0.4 |
| `set3` | 2007-01-19 | 800 | 8 | 1,739 | Repaired | 3 (3) | 727 students, 0 earlier | 94.9 |
| `set3` | 2007-01-18 | 800 | 10 | 1,432 | Repaired | 3 (3) | 0 students, 0 earlier | 0.6 |
| `set3` | 2007-01-27 | 500 | 8 | 1,145 | Repaired | 3 (3) | 0 students, 0 earlier | 0.1 |
| `set3` | 2007-01-25 | 800 | 7 | 1,123 | Repaired | 3 (3) | 0 students, 0 earlier | 0.1 |
| `set3` | 2007-01-20 | 500 | 7 | 1,075 | Repaired | 3 (3) | 0 students, 0 earlier | 0.3 |
| `set4` | 2005-12-13 | 1,200 | 38 | 2,958 | No repair exists | 0 (0) |  | 2.2 |
| `set4` | 2005-12-14 | 1,200 | 39 | 2,901 | No repair exists | 0 (0) |  | 0.9 |
| `set4` | 2005-12-15 | 1,200 | 29 | 2,884 | No repair exists | 0 (0) |  | 0.4 |
| `set4` | 2005-12-17 | 1,200 | 49 | 2,659 | No repair exists | 0 (0) |  | 0.0 |
| `set4` | 2005-12-12 | 1,200 | 39 | 2,415 | No repair exists | 0 (0) |  | 26.9 |
| `set5` | 2005-06-14 | 896 | 33 | 1,516 | Repaired | 3 (3) | 28 students, 0 earlier | 57.8 |
| `set5` | 2005-06-01 | 999 | 30 | 1,453 | Repaired | 3 (3) | 375 students, 0 earlier | 4.8 |
| `set5` | 2005-06-08 | 999 | 29 | 1,277 | Repaired | 3 (2) | 0 students, 0 earlier | 15.5 |
| `set5` | 2005-06-07 | 896 | 34 | 1,326 | Repaired | 3 (3) | 0 students, 0 earlier | 0.3 |
| `set5` | 2005-06-06 | 999 | 28 | 1,104 | Repaired | 3 (3) | 0 students, 0 earlier | 0.3 |
| `set6` | 2005-01-14 | 1,000 | 10 | 1,738 | No repair exists | 0 (0) |  | 49.5 |
| `set6` | 2005-01-12 | 1,000 | 8 | 1,564 | Out of time | 0 (0) |  | 60.3 |
| `set6` | 2005-01-18 | 1,000 | 7 | 1,393 | No repair exists | 0 (0) |  | 0.0 |
| `set6` | 2005-01-19 | 1,000 | 6 | 1,296 | No repair exists | 0 (0) |  | 0.0 |
| `set6` | 2005-01-20 | 1,000 | 8 | 1,358 | No repair exists | 0 (0) |  | 0.0 |
| `set7` | 2005-05-09 | 1,000 | 8 | 1,201 | Repaired | 3 (3) | 980 students, 0 earlier | 0.3 |
| `set7` | 2005-05-26 | 1,000 | 6 | 927 | Repaired | 3 (3) | 616 students, 0 earlier | 0.9 |
| `set7` | 2005-04-15 | 1,000 | 4 | 705 | Repaired | 3 (3) | 687 students, 0 earlier | 0.5 |
| `set7` | 2005-05-04 | 1,000 | 3 | 660 | Repaired | 3 (3) | 648 students, 0 earlier | 0.3 |
| `set7` | 2005-04-22 | 1,000 | 6 | 644 | Repaired | 3 (3) | 431 students, 0 earlier | 0.6 |
| `set8` | 2007-06-04 | 260 | 4 | 491 | Repaired | 3 (3) | 405 students, 0 earlier | 0.1 |
| `set8` | 2007-05-08 | 260 | 3 | 486 | Repaired | 3 (3) | 358 students, 0 earlier | 0.3 |
| `set8` | 2007-05-22 | 260 | 5 | 479 | Repaired | 3 (3) | 328 students, 0 earlier | 4.5 |
| `set8` | 2007-05-11 | 260 | 5 | 474 | Repaired | 3 (3) | 310 students, 0 earlier | 0.3 |
| `set8` | 2007-05-04 | 260 | 3 | 464 | Repaired | 3 (3) | 253 students, 0 earlier | 0.7 |
