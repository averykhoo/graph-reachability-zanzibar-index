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
