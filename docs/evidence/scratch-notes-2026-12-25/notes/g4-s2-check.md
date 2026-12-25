# g4-s2-check: verification of 8628b71 (step 2, ordered solve)
Verdict PASS. RUN: own fuzz (random recursive schemas, own evaluator, real old _solve_scc, oracle, fresh rebuild), 0 wrong answers/rows;
10 source breaks all red; measure.py re-run at 100 people, 40/121 pages, both databases, rows same; handover from the 0.1.4 code on SQLite; two writers on PostgreSQL.
The new solve reads up one statement a key; every world measured was still cheaper than the old one except the new page (+15 to +19).
Scripts: scratchpad/g4s2/ (myfuzz.py, breaks.py, brk.py, cost*.py, st.py).
