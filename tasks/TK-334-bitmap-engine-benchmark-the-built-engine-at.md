---
type: Task
id: TK-334
title: 'Full-scale test: all three engines working and benchmarked on full Jira and full Confluence'
brief: 'Per action: time and peak memory of check, lookup, reverse lookup, add, remove; run on an idle machine'
pri: LATER
state: open
deps: [TK-332, TK-349, TK-350, TK-356, TK-358]
source: session 2026-12-13a
created: 2026-12-13
moved: 2026-12-13a
updated: 2026-12-26a
---

Bitmap engine: benchmark the built engine at tenant scale against DEC-42 and both existing backends

Owner (DEC-43 amendment 2026-12-13): "building and benchmarking that should be one or two tasks on the board". Run the Atlassian scale bench (Jira and Confluence, up to f=1.0) on the TK-332 engine: lookup and lookup_bitmap latency per subject with result sizes, check p50, write cost (including big-group and subtree-restrict writes), storage size; compare against the set engine and graph index cells in docs/tk314-scale-results-2026-12-06.md; verdict against DEC-42 (under 0.5 s per lookup).

## Traps
- Benchmarks run alone; date every number; quote result size with every time.

## Read first
- docs/tk332-bitmap-engine-design-2026-12-12.md; docs/tk314-scale-results-2026-12-06.md; benchmarks/atlassian_scale_bench.py

## Log

- 2026-12-23a (claude-code/cloud): READ 2026-12-24 (independent check of the redesign note): in the generated Confluence world 59% of pages (70% at f=1.0, 420,534 of 600,800) are visible to nobody, because restriction lists along a path do not intersect; the 50% restricted share is a guess. So the predicted 0.16 to 0.24 s for a typical person may be too low for a real site. Run the full-size Confluence benchmark ALSO with a low restricted share (5% and 20%) where most pages are visible, and say which profile each number belongs to. Also required: statements and time of one check.
- 2026-12-23a (claude-code/cloud): One check, full-size worlds, PostgreSQL median, store kept open (2026-12-24, shared machine; docs/roaring-faster-check-2026-12-24.md, branch commit 765c346): Jira 13.8 to 2.7 ms, Confluence level 1 8.3 to 2.1, level 8 50.6 to 7.8, level 40 110 to 7.3; statements 6 to 8 at any depth. SQLite 1.1 to 5.1 ms. Opened anew per check: 7 to 13 ms on PostgreSQL. Checked by a second agent: about 760,000 facts against the oracle, 0 wrong. Lookups not re-timed since. Next: the final full benchmark on an idle machine, both databases, 5% and 20% restricted.
- 2026-12-23a (claude-code/cloud): Owner, 2026-12-25, verbatim: "Also I think we should measure CPU load, ram, as well as storage and our current latency, and maybe throughput, for checks lookups inserts and deletes, iirc that's all the things we do, so this should be done in the full scale test when the engines and index is ready". SCOPE from it: set engine, roaring engine and graph index, full Jira and full Confluence, SQLite and PostgreSQL. Per operation: latency p50/p95/p99, throughput (1 client and several), client and server CPU, peak and settled memory, disk before and after. Operations: check; what can X see; who can see Y; insert; delete. PROVISIONAL, added by the coordinator because the library does them too: expand, the first bulk load / rebuild, and opening the store in a new process. Writes split into small (one person, one issue) and wide (big group, page restriction). Waits for: the glue merged and the graph index full-size form (docs/tk350-full-size-plan-2026-12-25.md on wt/scale).
- 2026-12-23a (claude-code/cloud): Benchmark tool built on branch wt/bench (87633e8 code and tests, 9fab993 doc and smoke evidence): latency, throughput, client and server CPU, memory and disk for checks, lookups, inserts and deletes on all three engines, both sites, both databases. Independent recheck: PASS after a first FAIL (7 findings, all fixed). Three minor findings are being fixed on the same branch (order of the checks in the throughput mix, about 10 percent bias; silent cut of repeats; WAL disk unwatched for an ordinary user). Only smoke sizes were run, on a busy machine: NO result yet. Next action: merge the tool, then the full-size cells on an idle machine once the engines are ready.
- 2026-12-23a (claude-code/cloud): The postgres job of gate run on 63167e6 was red: 4 tests of tests/test_tk334_full_scale.py need to see the server processes, and on GitHub the server is in a container. Fixed in 2a9ab72 (tests/server_elsewhere.py: the refusal is asserted, then only the CPU reader and the data directory are stood in for; no skip). Checked by the author in another PID namespace: 4 failed before, 43 passed after. The gate run on the merge decides.
- 2026-12-23a (claude-code/cloud): Next action: run benchmarks/full_scale.py on an idle machine once blocks and the compressed tables are in: three engines, Jira and Confluence at full size, SQLite and PostgreSQL. The set engine lookups (5 to 9 minutes at full size) have to be repaired first.
- 2026-12-26a (claude-code/cloud): 5847319: TK-334: a full-scale benchmark that compares all three engines alike
- 2026-12-26a (claude-code/cloud): 0b9943f: TK-334: the full-scale benchmark says which checks were asked, that repeats were cut, and stops when it cannot watch the WAL's disk
- 2026-12-26a (claude-code/cloud): Owner, 2026-12-26, verbatim: "Btw aside from what can this person see I also want the numbers for who can see this page/task / And time to add and remove a tuple, and max mem needed for each action (check lookup reverse lookup add remove) / Is there a task for getting all this working and benchmarked? Add this to that". SCOPE from it: this row is the umbrella for the three engines working and measured at full size. REQUIRED in the final table, per engine, site and database: check, what can X see, who can see Y, add one tuple, remove one tuple; each with its time AND its own peak memory. State of benchmarks/full_scale.py (READ 2026-12-26): it times check, what can X see, who can see Y, and inserts and deletes by kind (one new issue is several tuples; one person joining a small group is one tuple). MISSING: peak memory per action (today one peak for all reads together and one for all writes), and a line that says add one tuple / remove one tuple. Being built.
