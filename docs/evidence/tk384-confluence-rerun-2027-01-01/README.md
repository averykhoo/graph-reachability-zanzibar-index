# Confluence graph cells again, with the organization lookup of TK-384

ACTIVE-PLAN for TK-384. Raw output only: NOT yet checked by `check.sh` or the referee, and no figure is drawn from it.

- Code `c58d5fd`, a clean clone. Cell 1, `confluence-50 graph`, ended with exit 0 after 1943 s.
- Cell 2, `confluence-5 graph`, was stopped on the owner's word soon after its start ("Don't start anything, just push
  whatever you have and stop", 2027-01-01). Any record of it here is partial.
- Short test runs shared the machine with the end of cell 1, so a slow timing there may be theirs.

To finish: put `R.jsonl` in an output folder and run `docs/evidence/final-run-rehearsal-2026-12-31/start.sh` with
`--only 'confluence-50 graph' --only 'confluence-5 graph'` (a finished cell is skipped), then `check.sh` beside it and
the referee as in `docs/evidence/full-scale-final-2027-01-01/`.
