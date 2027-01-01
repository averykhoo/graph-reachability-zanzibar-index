# TK-384: "what can everybody in the organization see" on Confluence, state on 2027-01-01

ACTIVE-PLAN. NOT MERGED. `unmerged.patch` is the whole change against `da656ab` (`git apply --check` it there; it was
the branch `wt/tk384`, which exists only in the cloud container). The patch brings its own fuller README, which
replaces this one.

* **Measured (one run each, SQLite, builder's figures):** 600,000 pages, 237 ms, where the old way is REASONED to take
  about an hour. At 5 % the verifier measured 128 to 144 s before and 0.10 s after, the same 67 answers.
* **The first version had a wrong ALLOW** (`verifier/report.md` finding 1, `verifier/ghost.py`): a stored `team:*`
  parent was counted for a subject whose own name occurs in no tuple. Never on a pushed branch as code.
* **The patch holds a fix for it** (`selfsets.py::SelfSets._star_holds`) and its tests, stopped half way: the fix has
  NOT been verified, no test run is recorded for it, and the floors are not recounted.

* `author/` holds the builder's throw-away scripts as they were when it was stopped (`unmade.py` and `s50257.py` are
  about finding 2; `ref.py` tries the referee of the new benchmark row). Paths in them point into the container.

Next action: apply the patch, run `tests/test_tk384_self_sets.py`; write the test for finding 2 (`implicit_keys`) if it
is not there; the dated note in the patch's README; then have `verifier/camp.py` and `camp2.py` run again by someone
other than the author; then floors, lints, merge, gate. After that run the graph cells of Confluence again for the
new benchmark row.
