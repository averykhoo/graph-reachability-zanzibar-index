# What one check costs on the roaring engine (2026-12-24)

FROZEN 2026-12-24 (session 2026-12-23a): a measurement at `fcc499b`; no product code was changed for it.

Scripts and raw results: `docs/evidence/roaring-check-cost-2026-12-24/`. Everything is RUN unless a line says READ or REASONED.
## Answer
- **Yes, it is over the limit.** The limit was about 10 ms per check on PostgreSQL. Median: Jira **14 ms**, Confluence **9 ms** on a root
  page, **31 ms** eight levels down, **142 ms** on the deepest pages (level 40). By the plan's rule, shared audiences are the next build.
- **The cost does not grow with the size of the store.** The same questions on 41,000, 372,000 and 3.7 million tuples, all open in one
  process and asked in turn: Confluence at level 8 took 29.4, 30.5 and 31.0 ms. Statements, rows and bytes per check do not change either.
- **It grows with page depth:** about 6 statements for each page on the way up, plus 12. Nothing else tried had a comparable effect.
- **The time is in the number of statements, not in the data.** A check reads 14 to 170 small rows (1 to 12 KB), in 25 to 262 statements.
  About two thirds of the wait is Python on the application's side, most of it SQLAlchemy putting each statement together.
- **Most of it can go without a redesign.** A trial that fetches everything a check needs from one page or issue in ONE statement, sent as
  prepared text, gave the same answers 2 to 5 times faster: Jira **4 ms**, Confluence 4 ms at the root, **8 ms** at level 8, 29 ms at level 40.
  It still takes one step per page level, so pages deeper than about 10 levels stay over 10 ms on PostgreSQL.
- **Lookup:** a typical Confluence person at full size took 0.40 s on PostgreSQL and 0.33 s on SQLite, under the 0.5 s limit. The people in
  the most groups took 0.67 s and 0.54 s, over it. Jira: 0.02 to 0.03 s. (Five people of each kind, three runs each.)

**My recommendation (the owner's or coordinator's call):** do the one-statement-per-object fetch first. It is two methods of one class
(`src/zanzibar/bitmapengine/objects.py::Cone`), changes no stored data and adds no new place for a stale ALLOW. Then decide on shared audiences for what is left: deep Confluence pages.

## One check, at full size (3.1 to 3.7 million tuples; Jira team 0.7 million)
`BitmapStore.check`, the public call, with its snapshot. Median / p99 in ms. "Trial" is the merged fetch described above.

| question | statements | rows, KB | PostgreSQL | trial | SQLite | trial |
|---|---|---|---|---|---|---|
| Jira open, mixed | 28 | 31, 2.4 | 13.8 / 28.3 | 4.3 / 14.1 | 6.8 / 8.9 | 1.7 / 2.7 |
| Jira team, mixed | 25 | 14, 0.9 | 14.7 / 19.4 | 4.5 / 6.4 | 5.7 / 6.3 | 1.5 / 1.6 |
| Confluence, level 1 | 18 | 17, 1.2 | 9.1 / 16.2 | 3.8 / 7.5 | 4.3 / 10.0 | 1.4 / 9.3 |
| level 4 | 36 | 28, 1.9 | 20.4 / 31.2 | 5.9 / 8.1 | 14.2 / 22.2 | 1.7 / 6.7 |
| level 8 | 61 | 45, 3.0 | 31.0 / 46.7 | 8.0 / 10.7 | 18.0 / 37.5 | 2.3 / 7.3 |
| level 14 | 98 | 69, 4.6 | 44.0 / 69.0 | 11.7 / 16.8 | 23.9 / 52.2 | 3.2 / 12.2 |
| level 40 (the deepest) | 261 | 171, 11.9 | 142 / 198 | 28.6 / 40.4 | 106 / 207 | 9.9 / 23.1 |

- The mean page is at level 9 in this world. SQLite sends one statement less. The trial needs level + 6 statements (Jira: 7 or 8).
- The machine was shared (load 2 to 6 on 4 cores), so times are high and p99 most of all. Compare within a row, or by statements.
- PostgreSQL ran on the same machine. BEGIN and ROLLBACK are two more round trips. **Over a network** each statement adds one: at 0.5 ms
  each, about 15 ms for Jira and 50 ms for a page at level 14 (REASONED). That makes fewer statements worth more, not less.

## Beside the graph index and the set engine
Small worlds (2,200 to 3,500 tuples), because the graph index is too slow to build on large ones; asked in turn. Median / p99 in ms.

| world | database | roaring | trial | graph index | set engine (in memory) |
|---|---|---|---|---|---|
| Jira open | PostgreSQL | 12.0 / 15.1 | 3.4 / 3.9 | 1.7 / 2.6 | 0.10 / 0.21 |
| Jira team | PostgreSQL | 10.9 / 13.7 | 3.2 / 4.3 | 1.7 / 2.8 | 0.10 / 0.20 |
| Confluence, levels 1 to 14 | PostgreSQL | 14.9 / 56.3 | 4.2 / 13.1 | 2.3 / 4.9 | 0.14 / 0.31 |
| Jira open | SQLite | 6.3 / 7.5 | 1.5 / 1.7 | 1.0 / 1.5 | 0.09 / 0.18 |
| Jira team | SQLite | 5.8 / 8.1 | 1.4 / 2.0 | 1.1 / 2.0 | 0.10 / 0.18 |
| Confluence, levels 1 to 14 | SQLite | 9.8 / 50.6 | 1.9 / 5.4 | 1.4 / 3.5 | 0.14 / 0.39 |

So the graph index is 5 to 7 times faster per check today, and 1.3 to 2 times faster than the trial. 1,200 answers (200 per row) were compared
with the oracle: 0 wrong. In every cell all forms and engines were compared with each other on every question: no difference.

## What makes it grow, and what does not
| what | result (Confluence, 0.01 of full size, PostgreSQL, levels 1 to 14; medians) |
|---|---|
| store size | flat; see Answer. One small effect on PostgreSQL only, below |
| page depth | 6.2 statements and about 3.4 ms per level |
| groups of the person | none: 18.4, 18.4, 18.5 ms for someone in 1, 60 and 1,000 groups. A check reads the page's side only (READ) |
| size of the groups | none in time: 22.2, 23.4, 21.3 ms at 100, 1,000 and 10,000 members each. Bytes read go from 3 to 34 KB |
| people in the site | none: 23.5 ms with 100,000 people instead of 1,000 |
| groups inside groups, 3 levels | small: 27.3 ms, 8 more statements, 162 rows instead of 40 |
| allow or deny | none at the same depth (level 4: 16.0 and 16.4 ms). In a mix, denies look slower because denied pages lie deeper |

**The PostgreSQL effect.** The buffers a Jira check touches grew from 122 to 457 between 0.01 and 1.0 of full size. For small sets of rows, such as
all projects' schemes, the planner reads every project's index entry (up to 800 here) instead of the two it needs. It costs under 0.1 ms
per statement. With 1,000 projects or more (tried to 100,000) it switched to exact reads. Two `=` reads in place of `IN` always read exactly.

## Where the statements go
Jira is the same for every issue: 1 for the isolation level, 1 for the state of the view, 2 for names to numbers, then one per relation
(5 of the ticket, 6 of the project, 8 of the scheme, 1 to 2 of groups, 1 of the site, up to 4 of a security level), in 5 rounds.

Confluence: for EACH page from the one asked up to its root, one statement for each of `parent`, `space`, `home_space`, `view_open`,
`restricted_viewer`, `restricted_editor`, against one and the same table. Then about 8 for the space, the site and its groups, once.

- **Together at once:** everything of one page, everything of one project, everything of one scheme. That is the trial: level + 6 statements.
- **Not together as stored:** the levels. The next parent is inside a compressed value, which SQL cannot follow. One statement for the
  whole way up needs the raw tuples (a recursive query) or a stored list of ancestors (REASONED, not tried).
- **Also seen (READ, not measured):** the walk goes to the root before it judges anything, so a page whose own restriction already refuses
  the person costs as much as any other.
- A profile on SQLite at level 8: about half of the client time builds the statement objects anew on every check.

## `check_many`
It reads what the batch shares once. Full size, PostgreSQL, one person, median ms for the batch (statements), then the trial:

| batch | Jira open | trial | Confluence | trial |
|---|---|---|---|---|
| 10 scattered | 17 (26) | 7 | 83 (115) | 20 |
| 50 scattered | 44 (29) | 16 | 124 (128) | 59 |
| 200 scattered | 92 (32) | 77 | 366 (132) | **654** |

The last cell is a trap for whoever builds the trial: PostgreSQL started parallel workers for the large merged statement, about 300 ms of
server time against 46. The build must keep large batches as they are, or switch parallel plans off for these reads.

**Not measured:** a real network, an idle machine, a cold disk, many readers at once, the graph index at any larger size, relations other than `can_view`.
The first four cells of `cells.jsonl` give the index entries read as one total, not per check; nothing else in them differs.
The statement count was checked once against the server's own log: 18, plus BEGIN and ROLLBACK.
