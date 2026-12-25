
## 11. Five faults found by an independent check, and their repair (2026-12-25)

Everything here is **RUN** by this note unless marked. Base of comparison: the prototype as committed at `4a2e106` ("before"), on the same worlds, in turn. The check could not break the answers, the equal rows, the speed or "no hub node".
`limits.py` holds the four write cases as directed worlds, each also run with its rule broken; `lookups.py` the lookup one.

| # | fault, confirmed | repair | before | after |
|---|---|---|---|---|
| 1 | taking ONE grant of a group off one object read every residue that names the group, and every such object | `seam.py::Overlay.mentioned`: does ANY residue name this person, one index probe a person, pending changes counted | (the check's run) 2.6 ms at 100 objects, 25.6 at 8,000; statements 19 to 27 | 19 statements at 1, 100, 1,000 and 8,000 objects; 2.6, 2.6, 2.6 and 3.8 ms; the same 19 on PostgreSQL |
| 2 | a write refused by the fan-out limit first read both sides and the whole rectangle | the sides are COUNTED first, all edges of a write in one statement (`::sizes`, `::capped`) | (the check's run) 8,000 by 8,000: 347 statements, 28,918 ms | 5 statements, 3.2 ms, at every size; shipped code 9 and 6.0 |
| 3 | by reference made "who has this permission on this object" dearer | see below | sum over a page's five permissions and two people: shipped 6,072 statements | 1,417 by reference; 1,539 with today's rows and the same repair |
| 4 | the path-count limit was compared edge by edge, so one batch could store a count above it | the batch is summed per pair, then compared, before the first change (`::people_`) | limit 3, four ways to one object: accepted, 4 stored | refused, as shipped |
| 5 | the buffer bound was tested only between batches | the work is cut: one stratum into pieces of keys (`glue.py::cut`), one batch into pieces of pairs, one edge too large by itself into rectangles that are each read, written and forgotten (`::wide`) | bound 100, one person gains 3,000 objects: 9,001 pairs pending | 100 pending |

**Item 3: the cause is not the one the check argued.** The extra read per ordinary operand (`::_untainted_reverse_userset_keys`) is 2 to 9 statements of several hundred. Counted by caller, the cost is that the lookup decides each userset that might be a member by a `check` of its own,
and each of those reads the object's stored parents again; by reference has more operands behind a parent, so it repeats more. A write already keeps those reads for the length of its cascade (`_stored_cache_scope`, `_node_cache_scope`). Opening the same two for the length of one
lookup is five lines, holds nothing afterwards, and answers are equal by name on all 18 questions asked:

| sum of all questions | shipped | today's rows, parents read once | by reference, parents read once |
|---|---|---|---|
| Confluence, 40 pages: 5 permissions of a page, 2 people | 6,072 statements, 1,791 ms | 1,539, 591 ms | **1,417, 565 ms** |
| Jira, 300 issues: 8 permissions of an issue, 2 people | 2,502, 1,070 ms | 1,285, 740 ms | **1,235, 650 ms** |

So this repair is worth building **by itself, now, whatever becomes of step 5**: it needs no new form. With it by reference no longer makes this lookup slower on either measure; single questions differ by up to 3 statements either way.
It is still hundreds of statements for one lookup, because candidates are decided one by one: a separate piece of work, not this plan's.

**What is bounded, and what is not.** One person gaining 12,000 objects, 44,001 changed pairs in the largest batch: at a bound of 2,000 never more than 2,000 pairs pending or 7,998 read, peak memory 38 MB against 118 at the default 50,000. Nodes, residues and the flips already sent are forgotten too; the flips are read again from the outbox.
**Not bounded:** the list of objects whose answer must still be looked at, about 0.9 KB an object (from a memory trace), so about 1 GB for a person who gains 1,000,000 (REASONED). The shipped code holds that list as well. Bounding it means reading the rounds from the outbox in stretches; owed by step 3 if such joins must run on a small machine.
Nor is a single data cycle, or the audience of a single object, cut into pieces. A small bound costs statements (3,448 against 72 for 3,000 objects at a bound of 100), so 50,000 stays the first value. A very small one can be passed by one rectangle (9 pending at a bound of 5).
One more consequence: a refusal that comes after a piece was sent leaves that piece in the open transaction, as a refusal of a later edge always did. The caller must roll back, and step 3 owes a refusal to commit after such an error.

**What the repairs cost.** 1 to 9 more statements a write, and CPU up by 9% at the median of all measured pairs. A few rose by 25% to 38%: the Confluence site join does so repeatedly (15 to 20 ms on SQLite, 32 to 41 on PostgreSQL), the others are single undo steps in the noise of a shared machine (REASONED). CPU ms and statements, each "write; undo"; PostgreSQL with the composite foreign keys; other work shared the machine:

| write | SQLite before | SQLite after | PostgreSQL before, driver text | PostgreSQL after, driver text | the same, by reference |
|---|---|---|---|---|---|
| **300 issues:** new issue | 75; 77 / 51; 79 | 79; 80 / 52; 83 | 165; 119 / 37; 80 | 171; 120 / 38; 84 | 103; 78 / 40; 68 |
| security level | 16; 20 / 39; 61 | 17; 19 / 42; 64 | 24; 36 / 34; 62 | 27; 40 / 37; 65 | 26; 38 / 39; 58 |
| widest join | 62; 66 / 52; 54 | 66; 69 / 58; 60 | 108; 96 / 53; 55 | 116; 104 / 59; 61 | 108; 95 / 60; 61 |
| narrow join | 12; 11 / 42; 42 | 13; 12 / 48; 48 | 23; 22 / 43; 43 | 26; 24 / 49; 49 | 26; 24 / 51; 51 |
| site join | 72; 73 / 48; 55 | 78; 80 / 51; 58 | 121; 106 / 49; 56 | 121; 116 / 52; 59 | 93; 93 / 56; 57 |
| **1,000 issues:** new issue | 84; 88 / 51; 80 | 106; 82 / 52; 83 | 167; 125 / 37; 81 | 171; 123 / 38; 84 | not run again |
| security level | 22; 21 / 41; 62 | 24; 22 / 44; 64 | 29; 45 / 36; 63 | 30; 44 / 39; 65 | not run again |
| widest join | 205; 268 / 80; 86 | 249; 217 / 88; 94 | 350; 299 / 81; 87 | 389; 321 / 89; 95 | not run again |
| narrow join | 32; 31 / 42; 42 | 35; 35 / 48; 48 | 64; 57 / 43; 43 | 62; 56 / 49; 49 | not run again |
| site join | 265; 238 / 81; 95 | 214; 292 / 84; 98 | 350; 329 / 82; 96 | 425; 353 / 85; 99 | not run again |
| **Confluence:** site join | 15; 15 / 66; 67 | 20; 19 / 74; 75 | 34; 32 / 67; 68 | 37; 35 / 75; 76 | 35; 35 / 77; 78 |
| restrict a page | 136; 147 / 67; 65 | 151; 154 / 72; 70 | 192; 307 / 67; 66 | 198; 335 / 72; 71 | 198; 254 / 69; 67 |
| new page | 19; 19 / 55; 53 | 21; 21 / 56; 55 | 47; 35 / 47; 54 | 46; 40 / 48; 56 | 41; 33 / 48; 53 |
| page moved | 6; 6 / 26; 24 | 5; 5 / 27; 25 | 10; 9 / 27; 25 | 12; 12 / 28; 26 | 9; 9 / 29; 27 |

Against the 3a + 3b prototype, run again in the same turn, every one of these writes is still at least 1.95 times cheaper (the widest join at 1,000 issues on PostgreSQL without 6a; 5.4 times with it), and the page move about 150 times. All rows, all versions and both databases: `results.jsonl`, `run: section 11`.

**Are the answers still right?** Yes. **0 wrong in 1,507,944 facts against the oracle** and 228,522 against a second evaluator, over 444 random schemas (189 recursive), with 4,378 whole row states equal to c1128f0's; every accept and refuse equal too, also with a fan-out limit of 4 and path-count limits of 1 and 2.
Of these facts: 278,436 by reference, 112,782 on PostgreSQL, 39,768 with object wildcards, over 400,000 with a buffer bound of 1 to 8, where one write is cut into many pieces. The toy second form answered 2,104 more reads and equalled the rows after 399 batches; `glue.py` still does not know it.
One digest of all rows is equal between 3a + 3b and the repaired prototype after each of the 28 measured steps, on both databases (1,000 issues on SQLite only), and with a bound of 2,000. Two writers on PostgreSQL: no errors, rows equal to a fresh store, at bounds of 50,000 and 5.
Suites: 177 passed and the same 6 red as in section 10 (they patch methods the prototype does not call); hypothesis, Atlassian fixtures and scope fuzz 443 of 443 at a bound of 5; lookup oracle green in both forms.
**New, step 5 owes it:** by reference, 3 cases of `tests/test_matrix.py::test_matrix_4way_boolean` stop at their guard "boolean fixture minted no leaf families", because that form makes none there; with the guard taken out in the copy they pass. The fixture needs a relation that keeps a private family.

**Sabotage of the new rules.**

| rule broken | directed world (`limits.py`) | fuzz, 40 seeds |
|---|---|---|
| `staleref`: a residue removed in this write still counts as naming the person | red: a dead group's node is left, rows differ | red, 5 cases |
| `pairlimit`: each edge of a batch compared alone | red: 4 stored over a limit of 3 | green: random histories did not need it |
| `latecap`: no count before the reads | red: accepted | not run |
| `nobound`: nothing is cut | red: 9,001 pending at a bound of 100 | green, as it must be: cutting changes no answer |

**What step 3 owes on top of section 4:** the counts before the reads, the summed path limit, the existence probe and the cut, each with its row of `limits.py` as a permanent test; the bound at 1 as a permanent fuzz run (it is what exercises `wide`);
and four more reads in the storage seam, which the full-size plan's packed form must answer too: `sizes` (how many pairs on each side, not read), `page` (one stretch of one side, by id), `held` (the sum of one side's direct counts), beside `reach` of section 10. The toy second form has all of them.
On PostgreSQL the probe and the counts use index-only scans on the 1,000-issue store (RUN, `explain`). A count costs about 1 ms per 1,000 to 3,000 pairs of the side, so like the shipped limit it is cheap, not free.

**Not done:** nothing in this section ran at 1,000,000 issues. By reference was not run again at 1,000 issues. The prototype is still not wired into `Store`.
