# Building the whole closure at full size (scale-builder, 2026-12-25)

> **FROZEN** 2026-12-25: a study report filed as its author left it, not yet independently checked. Raw logs were not kept; quoted output is in the text. Rows: `TK-349`, `TK-350`, `TK-351`, `TK-28`.

Labels: RUN (executed), READ (in the code), REASONED. Base commit b15243b. Prototype in scratch only, nothing in `src/`.
Files beside this one: `sb.py` (builder), `sinks.py` (comparison sink, compressed blocks), `rows.py` (plain rows into the shipped
tables), `reader.py` (decoder), `t1.py` / `t3.py` / `t4.py` / `cyc.py` / `deep.py` / `sab*.py` (checks), `prof.py` (profile). `*.log`: raw output.

## 1. Answer

**It works at full size, on one core, in minutes, under 600 MB of memory.** RUN, f=1.0, facts read from a SQLite table:

| world | facts | pairs | object nodes | CPU s | peak memory | file | per pair |
|---|---|---|---|---|---|---|---|
| Jira open, 1,000,000 issues | 3,077,807 | 4,527,357,990 | 20,728,548 | 300 | 552 MB | 692 MB | 0.15 bytes |
| Jira scoped, 1,000,000 issues | 3,077,785 | 3,444,316,657 | 20,819,030 | 254 | 480 MB | 694 MB | 0.20 bytes |
| Jira team, 240,397 issues | 714,773 | 515,221,356 | 4,860,936 | 39 | 165 MB | 37 MB | 0.07 bytes |
| Confluence, about 600,800 pages | 3,674,054 | 87,406,978 | 7,605,422 | 114 | 398 MB | 325 MB | 3.7 bytes |

About 13 to 15 million pairs per CPU second on Jira, 0.8 million on Confluence (there the cost is per page, not per pair).
Smaller sizes (RUN): Jira open f=0.01 47,300,107 pairs, 5.9 s, 138 MB; f=0.1 452,296,844 pairs, 28.7 s, 210 MB. Confluence f=0.01 1,385,856
pairs, 1.0 s, 54 MB; f=0.1 9,879,071 pairs, 8.4 s, 158 MB. An idle process with the library loaded is 25 MB.
"File" holds both directions, all path and direct counts, residues and entity names, in SQLite; it holds no node rows (section 6).
**Confluence is a small closure.** The 4.5 billion pairs are Jira open alone; the page tree is a boolean relation, so it makes no chains of rows.

## 2. Where today's builder spends (RUN, `prof.py`, Jira scoped, 1,000 issues, 3,642,500 pairs, SQLite)

1,658 MB peak, 432 bytes per pair, 147 CPU s, 40 microseconds per pair. At 429,629 pairs: 571 bytes per pair.

| phase | CPU s | memory after, MB (84 before) |
|---|---|---|
| read and route facts, bridges | 0.2 | 86 |
| **boolean backfill** | **28.3** | **1,042** |
| topological order | 2.4 | 1,157 |
| path counts (`pvec`) | 2.7 | 1,317 |
| node rows | 3.1 | 1,371 |
| sort all pairs in one list | 2.7 | 1,629 |
| **insert edge rows** | **105.1** | 1,698 |

- Memory: the backfill holds the closure twice as Python sets (`reach_out`, `reach_in`), about 60% of the total; then `pvec`, then the
  sorted list of pairs. Time: 28 s asks one yes/no question per person and relation, 105 s is one row per pair.
- **On Confluence that builder never runs** (READ): `page#can_view` is recursive, so `bulk_build` refuses and `store/build.py::_materialise`
  loads tuple by tuple.

## 3. How the prototype works

1. **Numbers for names.** Facts become arrays (route, subject, object). A route (subject type and predicate, star or not, relation, object type)
   is put through `RuleSet.apply` once; the rules look at nothing else (READ), so millions of facts share a few dozen routes.
2. **Order.** Objects are built after everything their facts mention, last ready first, so a project's issues and a page's children
   follow each other. A node id is "start of the (type, relation) range + place in that order".
3. **One set per object node.** Everybody who reaches it is one roaring bitmap: the union of the sets of its direct subjects. If a union
   adds nothing, the old set itself is handed on, so issues with the same audience share one object in memory.
4. **Exact path counts.** A count is kept in binary across bitmaps: bitmap i holds the subjects whose count has bit i. Adding is a
   ripple carry with `xor` and `and`. Where every count is 1 (all but 6,069,105 of 4.5 billion pairs, 0.13%) there is one bitmap and no extra work.
5. **Booleans on whole sets.** `or`, `and`, `but not` are union, intersection, difference on one object. A star is its wildcard node inside
   the set, so the star rules come out of the same three operations. Edges, `neg`, `upos` are read off the result.
6. **Recursion.** An acyclic page tree needs nothing special: parents come first. Only objects that really form a cycle are solved as a group, by
   repeating until nothing changes (safe: recursion through `but not` is refused by the compiler).
7. **Forgetting.** An object's sets are dropped when its last dependent is built.
8. **Second direction.** No external sort. The output is cut into pieces of 65,536 object ids; when a piece is done, each distinct audience is
   added once per member, not once per object. That is why 4.5 billion pairs cost 300 s.

## 4. Is it the same? (RUN)

Compared: every pair with direct count, path count and derived flag; every node with its implicit flag and reference count; every residue.
Reference: the shipped bulk builder, or the shipped tuple-by-tuple load where the bulk builder refuses.

- The 8 corpora of `tests/test_bulk_build.py`, both Jira profiles and Confluence at small size: equal.
- **1,331 random stores** from the generators of `tests/test_hypothesis.py`, 0 different: 350 boolean, 300 boolean with star bridges, 281 star
  bridges with object wildcards, 400 recursive. The other 269 schemas of those runs are refused by the compiler itself.
- Page graphs that need 6 or 7 rounds of the fixpoint (12, chosen for that), and a Confluence site whose page tree loops back on itself (12,671 pairs): equal.
- **At full size, by sample:** take random issues, build only what they depend on with the shipped builder, compare all rows ending there, both
  directions. Open 40 issues, 177,885 rows; scoped 60, 204,360; team 60, 129,412; and their residues: equal.
  Confluence 60 pages, for 25 of the 1,000 people (the shipped load is too slow for all): 938 rows and 176 residues equal; the forward direction is
  complete for everybody. A second sample of 100 pages: 1,657 rows, 280 residues, equal.
- Forward and reverse pieces are made separately, and their pair totals match on every full-size run.
- Written as plain rows into the shipped tables, the 8 corpora and two Jira worlds give identical rows and pass the shipped invariant checker.
- **The comparison can fail:** seven deliberate breaks (lost carry, ignored multiplicity, parent not its own member, lost star exceptions, usersets
  not pinned, star not spread, fixpoint cut short) were each caught. The last one was NOT caught by the ordinary recursive generator,
  only by graphs built to need many rounds: that test must come along.
- One field differs by design: on recursive schemas the shipped load can leave a residue `version` above 1; a fresh build writes 1. It was
  normalised in the comparison.

## 5. Plain rows or blocks

- **Rows work with the same builder but the database is the limit.** SQLite 4.3 microseconds per pair in total. PostgreSQL 16.6 microseconds of server CPU per
  pair with `COPY` (two foreign key checks and three indexes), 0.5 on our side, 135 bytes of table and 286 of log per pair (1,146,632 pairs).
  REASONED from that: Confluence 0.4 CPU hours and 12 GB; team 2.4 hours and 70 GB; Jira open 21 hours and 610 GB.
- **So: rows are fine for Confluence, awkward for team, out for open and scoped Jira.** Blocks are needed there.
- Blocks measured here: forward, one bitmap per (subject, 65,536 object ids): 335 MB, 434,517 rows for Jira open; reverse, per 4,096 objects, each distinct
  audience once: 117 MB. A check is one row fetch, 6 to 17 microseconds of CPU, row size at most 8 KB. Decoding a whole reverse block takes about 3 ms.
- The builder hands over one object at a time (`edges`, `derived`, `residue`), so another block format is another 100 lines, not another builder.
- SQLite's file is about 1.5 times the payload because the large rows spill over pages.

## 6. What stands between this and the product

1. **Node ids.** The table's id is a 32-bit column on PostgreSQL. Ranges with gaps use 34,619,968 ids for 21,055,304 nodes, and ids are never reused, so about 60
   full rebuilds would use the column up. Either number without gaps (known only after a counting pass) or widen it. The sequence must be moved on after the build.
2. **Node rows.** 21 million of them at full Jira, some GB as rows, more than the closure in blocks. They follow from type, relation and place, so an entity row plus
   bitmaps ("exists", "explicit") would do; that is a format decision for the block design. Reference counts are computed (direct counts of both ends).
3. **Residues.** 2,581,154 on Jira open with 9,783,050 references, but only 69,145 different ones (counted per block): 11 MB in blocks. As rows they need the
   existing two tables.
4. **Foreign keys.** On PostgreSQL edges need their nodes first, and counts are known only at the end: write edges to a temporary file, then nodes, then edges (done in
   `rows.py`), or drop the foreign key in the block tables.
5. **The entity numbers** of `graphindex/id_map.py` are made by SQL over all node rows; the builder has them already.
6. **Transactions.** Everything is written in one transaction as today. Not tried at full size on PostgreSQL.
7. **Two shapes give up on purpose** (`Unsupported`) and must fall back to today's path: a from-chain userset of a bridged wildcard shape that appears after its
   bridge, and more than 2^32 ids. Neither occurred in the 1,331 stores.
8. **The write path must be able to read this format**; that belongs to the block design and `TK-349`.
9. **Proof.** `bulk_build` is pinned by tests, not by Lean (READ, `formal/CORRESPONDENCE.md`), so this adds a paragraph there, no proof.

**numpy: not needed.** Everything here is `pyroaring`, which is already a dependency, plus the standard library. The dense transpose where numpy would help is
already cheap: at Jira f=0.05 the closure takes 3.3 s and all block building together 4.4 s.

## 7. Suggested order

1. Land the builder writing today's tables: it is useful by itself (Confluence gets a bulk build for the first time; 432 bytes per pair become a fixed
   cost of a few hundred MB). Size about 700 lines replacing 1,170, the identity tests exist; add the many-rounds recursive test. Estimate M.
2. Decide the block format with the write path, then give the builder that output. Fix node ids at the same time.

## 8. Limits

- Synthetic worlds; audiences repeat a lot. If each issue had its own unrelated audience, the block size and the 300 s would grow: scoped has 363,693 distinct
  audiences against 281,128 and cost less, so the worlds here do not show that limit.
- Loading, 3 million facts: about 12 s, from a plain SQLite table with one index-free scan, not from the shipped table with its ORM.
- CPU seconds are from a shared machine with a load of 8 to 12.
- Group nesting in the worlds is flat; deep groups were only tested in the random stores.
- One cycle of 16,000 pages took 2.2 CPU s in 3 rounds (RUN); an adversarial cycle can need many rounds, each over the whole group.
