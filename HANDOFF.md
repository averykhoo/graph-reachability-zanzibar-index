# HANDOFF — the one-hop note

LIVING. What is true now, the next session's first steps, and facts not derivable from the code.
**The board is the record engine's** (`context-engine task list`; adopted 2026-11-03, context-engine
CE-167), and this note keeps no copy of it. Formal execution state is in
[`formal/HANDOFF.md`](formal/HANDOFF.md); durable rules and the gate in [`CLAUDE.md`](CLAUDE.md); doc
conventions in [`docs/README.md`](docs/README.md). The pre-engine note, with its banner history, is
[`docs/archive/HANDOFF.md`](docs/archive/HANDOFF.md).

**A user-assigned task overrides the ranking.** Do not re-rank at session start: work the task,
then re-rank once at the close (`context-engine task promote <id> <pri>`).

## Banner (2026-12-26a)

- **STOPPED 2027-01-01 on the owner's word, to save tokens. Resume from the branch
  `claude/festive-lovelace-90qtk0`, not `master`**, with the open pause record. Everything is pushed; nothing
  is left in the old cloud container.
- In order: read the gate of the newest commit; finish TK-384 (steps in
  `docs/evidence/tk384-confluence-rerun-2027-01-01/README.md`); then the cheap prototype of TK-411, memory
  bound first, figures to the owner before a full build (DEC-51).
- 0.1.4 is the newest release. A tag is a release: only on the owner's word. `master` moves only with
  permission. This branch must not be squashed on the way to `master` (DEC-50 keeps a commit in its history).
- The gate is GitHub's run on the branch (DEC-44); a new push cancels the running one.
- The record engine is context-engine @ 8e253bb (framework 0.6). The top session delegates (DEC-13).

## Facts

- Do not mirror a future `[Unreleased]` heading into `userdocs/reference/changelog.md` under that word.
- Gate: ask `python scripts/gate_status.py`, never this note. `t2c` includes `tasks/` and this note,
  so an engine op on a task or a note edit after the tiles stales them; `context.toml` and
  `docs/ledger/` do not.

## Still owed

The board, under TK-334; the open pause record lists what session 2026-12-26a deferred.

## Next session

- `context-engine orient` (the hook prints it), `context-engine session start`, then
  `context-engine task show <id>` for what it ranks first.
- Formal item? Read [`formal/HANDOFF.md`](formal/HANDOFF.md) first.
- End of session: the engine's clean close (`docs/runbooks/procedures.md` § Clean close): the gate
  (CLAUDE.md § Gate), `session close`, `banner set`, commit by path.
