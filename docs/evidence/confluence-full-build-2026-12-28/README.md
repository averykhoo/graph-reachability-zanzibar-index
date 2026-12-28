# Full-size Confluence on the graph index: built, and its answers checked (2026-12-28)

**FROZEN** 2026-12-28 (session 2026-12-26a). RUN at `164a6da`, set form, SQLite, on a machine shared with other agents (load 3 to 5): read the times as upper bounds.

- **Build** (`benchmarks/pair_build.py`, `build.txt`): 600,800 pages, 3,674,054 tuples, 87,406,978 pairs. 453 s, process peak 629 MB, database 1.8 GB.
- **Answers** (`answers.py`, `answers.txt`): the public reads of `Store` against `tests/oracle.py` over the stored tuples. No wrong answer:
  - `check`, five `can_*` relations of 140 pages: 10,125 questions, median 1.7 to 2.0 ms.
  - "what can X see" (`can_view`), 9 people: 1,620 questions, 0.11 to 0.71 s a lookup.
  - "who can see Y" (`can_view`), 40 pages, all 1,000 people: 40,000 questions, 3,278 of them allowed, median 7 ms a lookup.
  - Both directions of the stored pairs hold the same pairs. A deliberately false answer was caught.
- **Opening a `Store` took 94 and 112 s, and the checking process peaked at 10.6 GB.** The store loads the set engine of the whole site; the process also held the script's own index of all tuples, so the store's share is lower and was not measured apart.
- Not done: writes, group subjects, PostgreSQL, the other engines, an idle machine. Few of the `check` questions are allowed (47); the allowed ones are mostly in the two lookups.
