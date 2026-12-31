# context-engine feedback

Feedback on `context-engine` (the engine and its kit) from running it in this repo, for the
engine repo (`C:/Users/user/PycharmProjects/context-engine`) to pick up. One entry per item,
newest last; each says who raised it and when. Fixing an item happens in the engine repo; mark
it there, not by editing the entry here.

## 2026-12-06: full gate per commit is too slow; engine writes to `tasks/` stale the code gate

Raised by: owner, 2026-12-06 (session 2026-12-05c, claude-code/claude-opus-5-5 writing it down).

Owner, verbatim: "Should we build more and run the gate less often? The full gate takes a lot of
time and I think we can afford to rely on the faster tests for most tasks". On the proposal below:
"Yes okay". Recorded here as DEC-33.

- **Cadence.** The contract's § Gate says to run the gate before every commit that touches code,
  tests or a record. Here the full phased gate takes most of an hour (10 phases), so running it
  per board row dominated the work. This repo now fast-checks each commit (the touched modules'
  tests, plus `lean` for `*.md`/Lean edits; the message says "fast-checked") and runs the full gate
  per batch and before every push, with the full gate at once for algorithm, locking/PostgreSQL,
  `verify.sh`, floor or golden changes. The framework could name such a tier (a scope-limited
  "fast" gate for local commits, the full gate for pushes) instead of each repo overriding it in
  `CLAUDE.md`.
- **Engine writes stale the code gate.** Every `task close`, `task comment`, `task new` or
  `record new` that touches `tasks/` changes a file this repo's tests read
  (`scripts/gate_status.py::CODE_SCOPE_MD_KEEP` lists `tasks/`), so a bookkeeping op right after a
  green gate makes the whole test tier stale and forces a re-run before the push. Sessions dodge
  it by holding bookkeeping until after a gate, which delays the records. Possible engine-side
  help: a way to tell which record edits a repo's tests really read (e.g. frontmatter vs comment
  sections), or guidance on keeping test corpora off the live board. A repo-side task to check
  whether the tiles need `tasks/` at all is being filed here too.

## 2026-12-06: a hook refuses a reader agent's report file, against the persist-as-you-go rule

Raised by: claude-code/claude-opus-5-5 (session 2026-12-05c), 2026-12-06.

The contract's coordinator rule says every subagent persists its output to its own file as it
goes. A `context-engine:reader` agent asked to write its report to
`.scratch/2026-12-05c/tk323-refetch/report.md` had its Write refused: "Subagents should return
findings as text, not write report files." It returned the report as text, and the coordinator
persisted it by hand. The hook and the rule disagree; one should give way (e.g. allow writes
to the file a task names, as the reader type's description already says it may).

## 2026-12-06: a repo lint still reads the frozen pre-engine ledger for `asked:` receipts

Raised by: claude-code/claude-opus-5-5 (session 2026-12-05c), 2026-12-06.

`context-engine ask raised` writes the asked receipt to the engine's ledger stub
(`docs/ledger/session-log.md`), but this repo's `scripts/handoff_lint.py` (run by `verify.sh lean`)
still demands an `asked:` line in the FROZEN `docs/history/session-log.md` whenever an ASK sits at
NEXT or NOW, so a freshly raised NEXT question turns the gate red. Worked around by filing ASK-15
at LATER. Repo-side fix: teach handoff_lint to read the engine ledger (a TK for this repo), and the
adoption kit could flag repo lints that read a frozen ledger.

Recurred 2026-12-07 (session 2026-12-07a): ASK-17, raised in chat in 2026-12-05c, sat at NEXT and
turned `verify.sh lean` red on 062eae8 (`handoff_lint: ... it says asked: none, but ASK-17 sit(s)
at NEXT or NOW`). Worked around the same way: demoted to LATER (6d6a173) so the push gate could go
green. The repo-side fix is still owed.

## 2026-12-07: digest text written by `session close` is not checked against the repo's id format

Raised by: owner, 2026-12-07 (session 2026-12-07a, claude-code/claude-opus-5-5 writing it down).
Recorded as DEC-36.

Owner, verbatim: "we should use lint to catch that earlier in the future". Then: "put this into the
context engine feedback too with the cited example".

**The cited example.** The 2026-12-05c clean close passed a digest line containing "TK-305 cites" with the hyphen missing (the token `TK` + `305`, run together)
to `context-engine session close`, which wrote it verbatim into the engine's ledger
(`docs/ledger/session-log.md`, entry 2026-12-05c, commit f879f63). This repo cites a task as `TK-n`
(hyphenated); the run-together form is the retired pre-engine form. `context-engine lint` passed the tree. The slip
surfaced only at the next full gate, about 40 minutes in: `tests-tile:2/4` on 6d6a173 failed
`tests/test_tasktool.py::test_shipped_config_is_measured_not_an_example` with

    AssertionError: id_prefix 'TK': 1 minted-shape token(s) outside tasks/ resolve to NO task. ...
    Got [<the run-together token>], first seen at {<token>: '...\docs\ledger\session-log.md'}.

Fixed by hand in 4aadbb5, which cost a third gate run (about 70 minutes) before the push. The same
slip, in source citations, had already cost a red gate once before (fixed in 7493fa7).

**Suggestion.** The engine knows every id prefix and the shape of a real id. `session close`,
`task comment` and `context-engine lint` could check free text written into a ledger entry or a
record for tokens that look like an id but are not one (a retired alias form, a missing hyphen, an
id that resolves to nothing), and refuse or warn before writing. That moves the check from the end
of a repo's gate to the moment the text is written. Repo-side, DEC-36 moves the same check into
`scripts/handoff_lint.py` (fast, run in `lean` and at close).

Recurred the same day, worse (2026-12-07a): writing DEC-36 itself, the agent's context line
spelled the bad token out again, and `record new` stamped and committed it at once (075b532). The
test went red on the decision file, and a stamped body cannot lose text: re-filing it as a fresh
decision was refused by lint G-W7 (an op line may never be deleted, and its record may never go),
so the only repair was `record correct` inserting `[-]` inside the token (b675806). Two more
asks follow from this:
- **Check before stamping, not after.** `record new`, `ask answer`, `task comment` and `session close`
  write append-only or near-permanent text. An id-shape check (the same one suggested above) belongs
  in those ops, before the stamp and the auto-commit, since a slip there is permanent.
- **A documented repair for a stamped slip.** `record correct` can only insert. A bracketed
  insertion happened to break this token, but a wrong id, a wrong number or a leaked secret cannot
  be fixed that way. A "strike" correction (the text kept but marked, e.g. `~~TK…~~[TK-…]`, with
  the scan told to ignore struck text) or an explicit supersede that may also redact would give
  one.
Owner, verbatim, on asking how to avoid this: "Btw how can this be avoided next time? Is it a
context engine thing? Should it be put into feedback".

## 2026-12-07: record commits and the gate's freshness keys fight over sequencing (case study)

Raised by: owner, 2026-12-07 (session 2026-12-07c, claude-code/claude-opus-5-5 writing it down).

Owner, verbatim, on seeing a record-only commit (the session close) need a re-gate before it could be
pushed: "Hold on so of the record commit breaks lean but I need to update lean in a record isn't that
something that will never reconcile". Then: "Also record in context engine feedback that tests on docs
probably shouldn't cover the record commits otherwise that breaks the sequencing, and include this
specific case as a study".

**Principle (owner).** Checks that run over docs should not cover the record commits the procedures
themselves make (session start, comments, close), or the procedures cannot be sequenced: every record
written after a gate re-opens the gate.

**Case study, 2026-12-07 (first-hand READ).**
1. Session 2026-12-07a opened with `session start`, which writes the ledger stub, so the stub was committed
   (062eae8) before gating, to gate exactly the commit to be pushed.
2. Gate on 062eae8: `lean` red. `scripts/handoff_lint.py` (run inside `lean`) read the frozen pre-engine
   ledger for an `asked:` receipt for ASK-17 at NEXT; worked around by demoting ASK-17 (6d6a173).
3. Gate on 6d6a173: `tests-tile:2/4` red, about 40 minutes in. `tests/test_tasktool.py::
   test_shipped_config_is_measured_not_an_example` scans every tracked `.md` for task-id-shaped tokens, and
   the previous session's CLOSE entry in `docs/ledger/session-log.md` held a run-together id. A record
   written by `session close` reddened a pytest tile.
4. Fixed (4aadbb5), third gate green, pushed. Later records (ASK-17 answer, DEC-36, DEC-37, row comments,
   two more closes) were fast-checked and committed; gated as b76f5e1 and pushed.
5. The 2026-12-07c close was then written AFTER that push, as the procedures order it (close last). Pushing
   it needed `lean` again, because any markdown change moves the tree id `lean` is keyed on
   (`scripts/gate_status.py`, `t2a`). One more lean run (about 4 minutes) settled it, since gate results
   live in the untracked `.gate-runs/ledger.tsv`: it does reconcile, but only because nothing records the
   gate inside the tree.

**What makes it fragile.**
- The repo's freshness model says engine writes are prose: `scripts/gate_status.py` keys `docs/ledger/` and
  `context.toml` to `t2a` only, with the comment "No collected test reads either". Step 3 shows a collected
  test does read them (the token scan walks every `.md`). So a record commit can turn a pytest tile red
  while `gate_status` still reports the tiles as covered: the freshness key and the check's real inputs
  disagree.
- `session close` is both the last step of a session and a commit; a push gated before it is never on
  exactly HEAD, and a close written before the gate must carry a receipt for a gate that has not run yet
  (the receipt regex accepts "not run").

**Suggestions.**
- Engine/framework: say which checks may read records. Record-shape checks belong in `context-engine lint`
  (fast, and run on every record write); repo tests should not scan the engine's own records, or the repo
  should key them as code. A record commit should then need lint only, never a test tile.
- Engine: let `session close` (and `session start`) be gate-neutral by construction, e.g. a documented
  "records-only" push path that requires lint clean and the code-scoped gate still covered, instead of the
  full phase set re-keyed on prose.
- Repo side (this repo): TK-324 moves the token scan into `handoff_lint` (inside `lean`, keyed to `t2a`), so
  the check's input and its freshness key agree; the remaining tile-side copy is the backstop.

Recurred 2026-12-11 (session 2026-12-11a). Close commit `c0d5555` changed only `docs/ledger/ops.jsonl`
and `docs/ledger/session-log.md`, and `scripts/gate_status.py` then reported `lean: missing` on the tree,
so one more `lean` run (about 5 minutes, nearly all of it the Lean build, which reads no record) was
forced before the push. Owner, verbatim, 2026-12-11: "And we should figure out how to deconflict engine
records and lean, and also add this to the engine feedback if it's not in there". Repo-side analysis and
options: `docs/tk328-records-vs-gate-2026-12-11.md` (TK-328). Its finding for the engine: in this repo a
ledger write can redden only two repo checks (the `asked:` receipt and the run-together id scan); if the
engine enforced those at `session close` / in its own lint, a close could be gate-neutral by construction,
as suggested above.

## 2026-12-10: `criterion set` cannot choose which marker file is the claimant

Raised by: claude-code/claude-sonnet-5-5 (session 2026-12-09b, TK-309), from the verifier's finding.

`context-engine criterion set AC-n --status tested` fills the "Claimed by" cell from the first marker
file it finds and has no flag to choose another. For AC-3 the first file was a parse-time test from
before DEC-35, so the cell named a test that does not state the criterion. The only way to change the
claimant was to take the markers off the other files and re-set the status (`planned`, then `tested`;
setting `tested` on a row already `tested` is refused as nothing to do, so the stale cell stays).
Suggestions: a `--claimed-by <path>` option, or recompute the cell when `criterion set` runs on a row
whose cell no longer matches the markers.

## 2026-12-23: the local machine limits the rate of work; the gate should be able to run in CI

Raised by: owner, 2026-12-23 (session 2026-12-23a, claude-code writing it down).

Owner, verbatim: "okay the less we can run locally the better, also note this into context engine
feedback, reason being the local laptop is limiting the rate of getting things done because it just
cant compute fast enough to get tests passed (or maybe it's io)". Recorded in DEC-44's amendments.

- **Measured here** (`docs/tk331-gate-tiers-plan-2026-12-23.md`, sections 0 and 1): on 2026-12-14 the
  laptop took about 4.8 times GitHub's time for the same commit, while other work was running on it. A
  full local gate has taken 2 to 4.6 hours; on GitHub, one machine per phase, recent runs took 12 to 29
  minutes. Whether the laptop is short of CPU or of disk speed is NOT known: no run recorded CPU time
  next to wall time.
- **Where the framework assumes a local gate.** The contract's § Gate and § Rules say to run the gate
  before every commit that touches code and before every push, and `gate run` / `gate status` know only
  results produced on this machine. With the gate in CI the order turns round: push a work branch, let
  CI gate it, then move `master`. "Gate before every push" then forbids the very push that starts the gate.
- **Suggestions.** Let `[gate]` name a CI workflow as the gate, with a local fast check (the touched
  modules) per commit. Let `gate status` accept a green CI run for the exact commit as the receipt. Word
  the push rule as "gate before the default branch moves", with pushes to work branches free. Record CPU
  and wall time per gate run, so "slow machine" can be told apart from "slow disk" and from "busy box".

## 2026-12-30: lessons on checks that fool you, for the kit's sabotage runbook

Raised by: owner, 2026-12-30 (session 2026-12-26a, claude-code writing it down).

Owner, verbatim: "Stories of mistakes - any examples? Maybe I could put them somewhere". On the proposal
to add the general ones here: "Okay".

Each of these happened in this repo to a check that was green and trusted. None is specific to this
project. The kit's `docs/runbooks/sabotage.md` already has "a guard must not pass by finding nothing"; the
traps below are not in it. Suggestion: add them to its § Traps, or as a short page "how checks fool you"
beside it. The full catalogue is the table at the top of `docs/sabotage-procedure.md`.

- **Vary the input for real, and prove that it varied.** A sweep over six random seeds set an environment
  variable the test library never reads, so it ran one seed six times. Print the seed from inside the run,
  and refuse a setting that nothing reads.
- **Count what was exercised, not what was run.** A random test for `and` / `but not` rules on one engine
  rejected every such rule for that engine, so it never tested one, and was green all its life. Another
  could skip every step of a run. Assert a minimum number of interesting cases inside the test.
- **A missing dependency must stop the run, not shrink it.** With one optional package absent, half the
  comparison matrix disappeared and the rest passed. Refuse to start instead.
- **A check must not read its answer from the thing it checks.** An audit recomputed results from the same
  derived table as the code under test, so it agreed with the bug through two real access errors. At least
  one referee has to share no code and no derived data with its subject.
- **Compare everything that can differ.** Two states were compared as sets, so a difference in how often an
  item occurred could not show. Say in the check's name or docstring what it does not compare.
- **An exit code and a log that disagree are two runs, until shown otherwise.** Two test runs wrote to one
  fixed log path, so the pass of one was read beside the failures of the other. Use a fresh log file per
  run, and never read a status through a pipe.
- **A number in prose is wrong within weeks.** A test count in `CLAUDE.md` was soon hundreds too low. Keep
  such a figure in one generated block that a check compares with the live value, and point to it.
- **A comment that justifies a guard can be about the wrong system.** An isolation-level check accepted a
  setting because of how another database behaves, one this project does not support; on the supported one
  it let through access it should have refused. Test the reason on the system in use.

## 2026-12-31: a made-up record id in a doc, code or a test is not caught

Raised by: owner, 2026-12-31 (session 2026-12-26a, claude-code/cloud writing it down).

Owner, verbatim: "Is that check not in context engine? Help message the context agent with the feedback".

This repo is deleting its retired task tool. One of that tool's tests refused a task id, cited anywhere in the
repo, that no record has. The engine covers only part of that, so this repo has to keep its own copy
(`scripts/handoff_lint.py`, the "task citations" check).

- **Seen at engine 8e253bb.** On a scratch copy, one unfiled task id at a time was added to `CLAUDE.md`,
  `docs/README.md`, `docs/runbooks/gate.md`, a source file and a test helper. `context-engine lint` stayed
  clean each time; this repo's own check failed each time. `CLAUDE.md` and the runbooks are on
  `[guards] links`, so listing a doc there does not turn the check on.
- **Why (read, not run).** `guards.py::record_refs` (G-D3) reads the bodies of current records only.
- **Suggestion.** Run the same check over a configured list of paths, code and tests included, for the id
  series the repo configures, aliases accepted. Off while the list is empty, like the other doc guards.
- **What this repo's check does.** It walks every `.py`, `.md`, `.lean` and `.txt` file outside `tasks/`, for the
  task series only, takes ids and aliases from the records plus a list of ids retired before the engine, and fails
  if it saw too few files. It has no way to allow a made-up id on purpose, so tests and comments have to spell one
  in another form; an allow marker would be better.
- **Not checked.** Engine versions newer than 8e253bb.

## 2026-12-31: lint accepts a dependency cycle and a hand-edited dangling dependency

Raised by: agent (claude-code/claude-sonnet-5-6), building TK-409.

- **Seen at engine 8e253bb**, on a scratch copy. `task dep TK-409 --add TK-11` then `task dep TK-11 --add TK-409`
  both succeeded, and `context-engine lint` stayed clean on the cycle. A hand-written `deps: [TK-<99999>]` also
  linted clean; only the `task dep` write refuses a missing record.
- **Also clean:** a `parent` that names no record, and a label no list declares (a second agent, same day).
- **Why it matters.** The retired task tool's lint held both on this board (deps resolve, deps and parents
  acyclic). An item in a cycle never becomes ready.
- **Suggestion.** A lint guard: every `deps` and `parent` id resolves, and the graph is acyclic.
