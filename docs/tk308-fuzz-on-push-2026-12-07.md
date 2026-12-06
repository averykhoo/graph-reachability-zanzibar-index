# TK-308: fuzz.yml on push, never scheduled (2026-12-07)

Status: ACTIVE-PLAN (docs/README.md §3). Built locally, not pushed; the CI proof (a `fuzz` run beside
`gate` for the pushed SHA, verdict from the watcher) is owed after the push.

## What changed (first-hand READ of the diff)
- `.github/workflows/fuzz.yml`: `push: branches: [master]` added (workflow_dispatch and workflow_call kept, no
  `schedule`, no `concurrency`); header rewritten to cite DEC-22 and DEC-23; `SEEDS` and `HYPOTHESIS_PROFILE`
  env fall back with `|| '7 19 31 53 71 97'` / `|| 'ci'`; the script refuses empty `SEEDS` and counts runs (`ran`),
  red when zero ran.
- `tests/test_tk308_fuzz_on_push.py`: two tests (text pin on fuzz.yml; seeds differ under CI=true GITHUB_ACTIONS=true).
- `CLAUDE.md` GitHub Actions bullet: "still says on demand until TK-308" dropped; file 33329 -> 33269 bytes.
- `docs/gate-runbook.md` §3: one paragraph "In CI (TK-308, DEC-22, DEC-23)".

## Why the fallback and guard (REASONED from reading, then measured below)
On a `push` event `inputs.seeds` / `inputs.profile` are empty, so the old step ran `for s in ` zero times and printed
"GREEN: all seeds" having run nothing.

## Local proof the step's shell loop goes red (first-hand MEASURED 2026-12-07)
The `run:` block was extracted verbatim from fuzz.yml into `.scratch/.../loop/step.sh` and run with a `python` shim
for the conda env, on planted one-test modules:
- planted failing module, SEEDS="7 19": rc=1, last line `RED: seeds 7 19`.
- SEEDS="" : rc=1, `RED: no seeds to run`.
- SEEDS="   " (whitespace): rc=1, `RED: zero seeds ran` (the `ran` counter, not the `-n` guard, catches it).
- passing module, SEEDS="7 19": rc=0, `seed 7: rc=0  1 passed ...`, `GREEN: all seeds`.

## Sabotage of the new tests (first-hand MEASURED 2026-12-07; literal outputs also in the test docstring)
- `schedule:` + cron added: 1 failed, 1 passed, "fuzz.yml must not have a schedule trigger".
- SEEDS `||` fallback removed: "SEEDS must fall back to the default seeds on a push event".
- header DEC-22 removed: "the header must cite DEC-22".
- `ran` guard message removed: "the script must be red when zero seeds ran".
- `push:` removed: "fuzz.yml needs a push trigger on master under on:".
- `parent=base` removed from the `ci` profile, run under CI=true GITHUB_ACTIONS=true: 1 failed, 1 passed,
  "seeds 7 and 19 drew identical examples: the CI profile is derandomized". Restored: 2 passed.

## Open / UNVERIFIED
- CI wall time per module on GitHub runners: UNVERIFIED (local sequential sweep ~1550 s, salvage 2026-11-25a). If a push
  run exceeds ~30 min, cut seeds per push, do not revert to on-demand.
- The push watcher brief must say "gate AND fuzz runs" (procedures.md needs no edit).
- Done-when needs one real push showing the fuzz run for its SHA.
