---
type: Task
id: TK-34
aliases: [TK34]
title: On-push CI check that the graph index is not much slower than brute force (re-scoped from the nightly canary)
brief: 'owner yes (ASK-13): on-push, never scheduled (DEC-22/23); generous ratio; not a verify.sh phase; sabotage first'
pri: LATER
state: closed
size: M
deps: []
related: []
parent:
labels: [perf]
source: hand
source_hash:
created: 2026-08-21
taskpy_created: 2026-08-21b
taskpy_moved: '2026-09-10'
taskpy_updated: '2026-09-10'
updated: 2026-12-05c
status: deprecated
closed: 2026-12-05c
moved: 2026-12-05c
---

`docs/gate-runbook.md:752-762` carries a concrete lightweight proposal: build one fixed store (e.g. `simple` N=8000), time a fixed op mix (K writes, K lookups, K checks), print rates, compare to a recorded baseline with a *generous* threshold (flag only a >2x regression). *"Runs in seconds"*. It sits between grepping test durations (free, noisy) and a full `scale_bench` sweep (accurate, minutes). The decision was left pending and `benchmarks/canary.py` still does not exist.

Filed `LATER` rather than `HOLD` because, unlike the appendix leads, this one is fully specified and the only open question is whether anyone wants it — and perf round 6 is about to land a series of changes with no regression tripwire behind them.

## Traps

⚠ **The runbook's own recommendation is DO NOT GATE ON IT.** Machine variance makes a hard threshold flaky; the proposal is a nightly alarm, not a gate phase. Wiring it into `formal/verify.sh` would make the gate flaky, which is worse than having no canary.

⚠ **A tripwire is an assurance step, so it can fail by passing.** A canary whose baseline is regenerated on every run alarms never. Sabotage it per [`docs/sabotage-procedure.md`](docs/sabotage-procedure.md): plant a 2x slowdown and watch it fire, and record the literal output in the file's docstring.

## Read first

- [`docs/gate-runbook.md`](docs/gate-runbook.md)`:750-765` — the proposal and the recommendation not to gate on it
- `benchmarks/scale_bench.py` / `benchmarks/stmt_bench.py` — the existing instruments and the store builders to reuse
- [`docs/sabotage-procedure.md`](docs/sabotage-procedure.md) — mandatory before the tripwire is believed

## Log

### 2026-08-21b

**Provenance.** COVERAGE.md PART 1 U-19 (`GRB-H-1`, tier 3, sweep-h only); COVERAGE.md §C4 re-confirmed the file still does not exist. Proposal at docs/gate-runbook.md:752-762.

### 2026-09-10

TK53 disposition 2026-09-10: NOT an append. Both passes agree the statement is ALREADY CARRIED, and the drafted prose would have DUPLICATED `docs/sabotage-procedure.md` -- its opening already names "every measurement instrument whose number you intend to act on: a benchmark, a profile, a probe", and :227 is a whole section titled "A pin you REGENERATE to accept a change cannot be the alarm for that change (2026-08-31b)", which is the canary trap stated in its general form.

Verified `:227` first-hand.

No prose was written -- writing it would have been a second home for a rule that already has one, against the routing rule in `docs/README.md`. The row stays open as an undecided PROPOSAL (nightly perf tripwire: never built, decision pending); only its statement is no longer sole-homed.
- 2026-11-25a (claude-code/claude-opus-5-5): rerank 2026-11-25a: RE-SCOPED on the owner yes (ASK-13). Was: benchmarks/canary.py nightly tripwire against a recorded baseline. Now: an ON-PUSH CI check (never scheduled, DEC-22/DEC-23) that the graph index is not much slower than brute force (DEC-22 bar), e.g. index check/lookup vs the set engine or oracle-style enumeration on one fixed store, with a generous ratio threshold (machine-relative, so no stored baseline to regenerate). The traps still hold: not a verify.sh gate phase (flaky), and sabotage it with a planted slowdown and watch it fire. Kept LATER (proposal said SOMEDAY; NEXT is at its cap of 5). Not implemented this session. Related: TK-228 (the one perf row that might breach the bar).
- 2026-12-05c (claude-code/claude-opus-5-5): PROVISIONAL coordinator calls: canary lives in its OWN workflow file (.github/workflows/canary.yml, push-triggered), not gate.yml, so a noisy canary cannot block a release via publish.yml; CI proves the alarm with a "! ... --plant-slowdown" step. Ratio R from >=5 local runs, date-recorded; recalibrate after first CI run (OWED).
- 2026-12-05c (claude-code/claude-opus-5-5): LANDED: benchmarks/canary.py, .github/workflows/canary.yml, tests/test_tk34_canary_workflow.py, docs/tk34-canary-2026-12-07.md. R from 14 dated local runs (2026-12-07): build 300 check 80 lookup 4 reverse 220; planted x2 OK, x10 rc1 CANARY RED. First verifier FAILED (CI import crash would have passed step 2); fixed; re-verify PASS. OWED: first CI run (canary job green, step 2 as expected) and R recalibration from CI ratios. Honest limits in the doc: pins today ratios, does not assert the DEC-22 bar. Row left OPEN for the CI half.
- 2026-12-05c (claude-code/claude-opus-5-5): closed: on-push canary proven on CI: canary run 47695584216 on c03c0f2 SUCCESS, CANARY OK at x1, planted x10 fired CANARY RED (demorgans reverse 714.94 > R 220, gdrive check 153.98 > R 80); CI ratios match local (check 15.76), no recalibration needed
  residual risk: RISK-18
