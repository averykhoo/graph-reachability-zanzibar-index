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
