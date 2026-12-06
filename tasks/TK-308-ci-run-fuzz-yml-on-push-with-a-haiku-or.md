---
type: Task
id: TK-308
title: 'CI: run fuzz.yml on push with a haiku or scripted babysitter, never scheduled (DEC-22)'
brief: CI config change of its own; push trigger, no schedule; the watcher covers the fuzz run (DEC-22)
pri: NOW
state: closed
deps: []
source: session 2026-11-24a
created: 2026-11-24
moved: 2026-12-05c
updated: 2026-12-05c
status: deprecated
closed: 2026-12-05c
---

Run `.github/workflows/fuzz.yml` (the multi-seed hypothesis sweep) on every push, watched by a babysitter, and never on a schedule. Decided by the owner: DEC-22 (2026-11-24): "Fuzz on demand is a side effect of me not watching cicd pipelines and never acting on them, and Claude will usually only see the repo and won't check all historical runs, so there's no point running fuzz on a schedule, it's easier to just run on push with a haiku or scripted babysitter". This supersedes the 2026-10-07 "on demand and before a release only" rule in the workflow's header comment.

- Add a `push` trigger to `fuzz.yml` (keep `workflow_dispatch` and `workflow_call`); add no `schedule`.
- Rewrite the workflow's header comment so it states the DEC-22 rule, not the 2026-10-07 one.
- The babysitter: the push procedure's CI watcher (haiku agent or a script) covers the fuzz run as well as gate.yml, keyed on the pushed SHA (`docs/runbooks/procedures.md`, `~/.claude/CLAUDE.md` CI watcher rule).
- Update `CLAUDE.md` § Running things (the GitHub Actions bullet) and `docs/gate-runbook.md` sec 3 to drop "pending" once it lands.
- A CI config change of its own, kept off feature branches.

Done when: `fuzz.yml` has a `push` trigger and no `schedule`; one push has shown a fuzz run appear for its SHA and the watcher reporting its verdict; the header comment, `CLAUDE.md` and `docs/gate-runbook.md` say "on push, babysat, never scheduled" and cite DEC-22.

## Traps
- A sweep of six seeds per push costs runner minutes; if it is too slow, cut seeds per push rather than reverting to on-demand (the owner's point is that on-demand runs never happen).
- `HYPOTHESIS_SEED` does nothing; seeds go through `--hypothesis-seed=N` only.

## Read first
- `.github/workflows/fuzz.yml`
- `docs/decisions/DEC-22-charter-goals-anti-goals-mandates-and.md`
- `docs/gate-runbook.md` sec 3

## Log

- 2026-11-24b (claude-code/claude-opus-5-5): DEC-23 (owner, 2026-11-24) relaxes this: fuzz and hypothesis may also run locally before push; CI on push, local before push, or both are acceptable ("since GitHub minutes are free for public projects it doesn't really matter"); still never scheduled. The push trigger stays a valid way to close this row; the Done-when wording should accept either route.
- 2026-11-25a (claude-code/claude-opus-5-5): SALVAGE (2026-11-25a, from gitignored .scratch/s23a/fuzz.tsv + fuzz.sh, the local six-seed sweep of session 2026-11-23a, file dated 2026-11-23 06:43; READ by the 2026-11-25a salvage agent, not re-run): what one sweep costs, the per-push price this row adds. Method (fuzz.sh): the conda env's pytest, one module and one `--hypothesis-seed=N` per command (default ci profile), seeds 7 19 31 53 71 97, each rc and the last log line recorded. Result: 30/30 runs rc=0, "FUZZDONE fail=0". Per module, pass count and wall time per seed (min-max, sum of 6): tests/test_lookup_oracle.py 52 passed, 90-101 s, 572 s; tests/test_lookup_hypothesis.py 17 passed, 38-50 s, 255 s; tests/test_hypothesis.py 34 passed, 37-51 s, 260 s; tests/test_irrelevant_alternatives.py 3 passed, 13-16 s, 87 s; tests/test_generator_coverage.py 35 passed, 62-64 s, 376 s. Total 1550 s (~26 min) run sequentially on the laptop; CI runners in parallel jobs will differ (not measured). Only "all green" was tracked before (docs/ledger/session-log.md, 2026-11-23 entry).
- 2026-12-05c (claude-code/claude-opus-5-5): Finding 2026-12-06 (verifier READ in hypothesis 6.160.0 _settings.py/core.py; fix 5df67af): under CI env vars hypothesis auto-loads its built-in ci profile (derandomize=True, database=None) and our profiles registered without parent= inherited it. derandomize is checked before --hypothesis-seed, so every past GitHub fuzz.yml six-seed sweep ran the SAME examples six times. 5df67af parents all repo profiles on default, so CI seeds are now real. When building TK-308, check the sweep log shows distinct examples per seed.
- 2026-12-05c (claude-code/claude-opus-5-5): PROVISIONAL coordinator calls: no concurrency cancel on fuzz.yml; only the pytest seeds-differ pin, no extra CI statistics; empty-input fallback (SEEDS/HYPOTHESIS_PROFILE) plus zero-seeds-is-red guard required; CLAUDE.md edit must keep handoff_lint clean.
- 2026-12-05c (claude-code/claude-opus-5-5): closed: fuzz.yml on push, never scheduled; local proofs done (443020a). CI run on the pushed SHA still owed.
  residual risk: RISK-16
- 2026-12-05c (claude-code/claude-opus-5-5): CI proof DONE 2026-12-07: pushed c03c0f2, fuzz run 47695584255 SUCCESS on push (about 12 min), 6 seeds 7/19/31/53/71/97 each rc=0 18 passed, GREEN: all seeds; gate 47695584224 SUCCESS. Watcher record .scratch/ci-watch/c03c0f2ae015a208b78c2d531eee31107f4993f5.md.
