# build-E5
- wtE5 / wt/e5. Edited parity.py, test_matrix.py, test_lookup_oracle.py, test_hypothesis.py. No src change so far.
- scratch build-E5/: workcount.py (PY_START + SQL count), count.sh/all.sh -> work-{base,new}, sabplug.py/sweep.sh -> sweep.out, pgplug.py (PG 55711, dir in build-E5/pgdir)
- Work count (function starts / SQL, hypothesis seed 1): all tests tiles 3949M -> 4577M (+15.9%) / 10.06M -> 11.31M (+12.4%); tiles +16.4, +25.1, +20.6, +3.6%.
- Sweeps, PG, fuzz seeds green; committed.
