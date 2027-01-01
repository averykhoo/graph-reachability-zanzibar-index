# HANDOFF — the one-hop note

LIVING. What is true now, the next session's first steps, and facts not derivable from the code.
**The board is the record engine's** (`context-engine task list`; adopted 2026-11-03, context-engine
CE-167), and this note keeps no copy of it. Formal execution state is in
[`formal/HANDOFF.md`](formal/HANDOFF.md); durable rules and the gate in [`CLAUDE.md`](CLAUDE.md); doc
conventions in [`docs/README.md`](docs/README.md). The pre-engine note, with its banner history, is
[`docs/archive/HANDOFF.md`](docs/archive/HANDOFF.md).

**A user-assigned task overrides the ranking.** Do not re-rank at session start: work the task,
then re-rank once at the close (`context-engine task promote <id> <pri>`).

## Banner (2026-12-23a)

- **Resume from the branch `claude/zealous-cray-qr926i`, not `master`.** Read
  [`docs/handoff-cloud-session-2026-12-26.md`](docs/handoff-cloud-session-2026-12-26.md): what is merged, the
  order of the work left, the side branches, the traps, and the agent's calls the owner has not reviewed.
- 0.1.3 is the newest release (`6560444`). 0.1.4 is prepared, not tagged; it takes everything on the branch.
  A tag is a release: only on the owner's word, pushed by the owner. `master` moves only with permission.
- The gate is GitHub's run on the branch (DEC-44); it takes about 50 minutes.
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
