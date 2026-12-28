---
type: Task
id: TK-395
title: 'User docs: log bytes after a checkpoint, writers held off by a lookup, a regular whole check, going back a version'
brief: The four texts DEC-47 asks for
pri: LATER
state: closed
deps: [TK-380, TK-389]
source: session 2026-12-26a
created: 2026-12-28
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

From DEC-47. (1) userdocs/how-to/postgresql.md: why a small write logs whole pages right after a checkpoint; wal_compression, checkpoint_timeout, max_wal_size; never turn full_page_writes off. (2) A group lookup can hold index writers off; lock_timeout and statement_timeout on the reader bound it. (3) With paranoia residue, run check_residue_hygiene on a copy regularly. (4) The upgrade note, together with TK-372: 0.1.4 is the version to go back to; 0.1.3 or older has to rebuild first; compare old and new at one log position, best on a copy.

## Log

- 2026-12-26a (claude-code/cloud): closed: Done in the 0.1.4 preparation
  residual risk: none
