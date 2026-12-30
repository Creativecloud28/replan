# How repair time grows

Made by `python -m evals.scale` on Darwin arm64, one processor core per repair. No AI is involved.

Each row is five separate disruptions: four times a hall closes for a day, and once an invigilator is ill. The time is for the whole search, up to three options each, before any AI step.

| Exams | Students | Halls | Staff | Typical | Slowest | Options | Rules broken |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 34 | 540 | 5 | 14 | 0.4 s | 2.0 s | 11 | 0 |
| 68 | 1,080 | 10 | 28 | 0.2 s | 0.2 s | 11 | 0 |
| 136 | 2,160 | 20 | 56 | 0.4 s | 0.6 s | 11 | 0 |
| 272 | 4,320 | 40 | 112 | 1.1 s | 1.3 s | 11 | 0 |
| 544 | 8,640 | 80 | 224 | 2.3 s | 3.4 s | 11 | 0 |

- "Options" counts every plan found. `checker.py`, which shares no scheduling code with the solver, tested each one.
- Every option was proven to move students as little as possible, given the options before it.
- Universities above 15,000 choices of (exam, time, person) are solved in steps by `replan/big.py`: when, then where,
  then who. For comparison, the exact model that decides all three at once took, for the first option alone: 34 exams, 0.4 s; 68 exams, 28.5 s; 136 exams, no answer in 60 s.
- `tests/test_big.py` checks that both methods find repairs of equal cost to students, or agree that there is none, on random small universities.

These universities are made up. They are copies of the sample that share one week, one pool of halls and
one pool of staff, and 15% of students are offered an exam from another copy so that the copies depend on each other.
Real enrolments are messier, so treat the times as a guide to growth, not a promise.
