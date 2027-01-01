---
type: Task
id: TK-334
title: 'Full-scale test: all three engines working and benchmarked on full Jira and full Confluence'
brief: 'Per action: time and peak memory of check, lookup, reverse lookup, add, remove; run on an idle machine'
pri: NOW
state: open
deps: [TK-332, TK-349, TK-350, TK-356, TK-358, TK-357, TK-325, TK-359, TK-360, TK-361, TK-362, TK-363, TK-364, TK-365, TK-366, TK-367, TK-368, TK-369, TK-370, TK-371, TK-372, TK-373, TK-374, TK-375, TK-376, TK-381, TK-382, TK-384, TK-386, TK-388, TK-389, TK-383, TK-400, TK-401, TK-402, TK-411]
source: session 2026-12-13a
created: 2026-12-13
moved: 2026-12-26a
updated: 2026-12-26a
---

Bitmap engine: benchmark the built engine at tenant scale against DEC-42 and both existing backends

Owner (DEC-43 amendment 2026-12-13): "building and benchmarking that should be one or two tasks on the board". Run the Atlassian scale bench (Jira and Confluence, up to f=1.0) on the TK-332 engine: lookup and lookup_bitmap latency per subject with result sizes, check p50, write cost (including big-group and subtree-restrict writes), storage size; compare against the set engine and graph index cells in docs/tk314-scale-results-2026-12-06.md; verdict against DEC-42 (under 0.5 s per lookup).

## Traps
- Benchmarks run alone; date every number; quote result size with every time.

## Read first
- docs/tk332-bitmap-engine-design-2026-12-12.md; docs/tk314-scale-results-2026-12-06.md; benchmarks/atlassian_scale_bench.py

## Goal

The set engine, the roaring engine and the graph index each hold ALL of the synthetic Jira site (1,000,000 issues) and ALL of the Confluence site (600,800 pages), and ALL of a realistic Jira tenant built from teams (240,397 issues), on SQLite and on PostgreSQL, give the same answers, and are measured by one tool on one idle machine.

Done when:
1. All 18 combinations (3 engines, 3 sites, 2 databases) build and run at full size inside 4 cores, 15 GB of RAM and about 53 GB of disk, the cloud machine. None is recorded as "not built".
2. Every answer asked is the same on the three engines, and samples agree with `tests/oracle.py`. A wrong answer voids the figure.
3. One table per site and database gives, for each engine: check, what can X see, who can see Y, add one tuple, remove one tuple, each with its time and its own peak memory. Beside it: CPU, throughput, disk, build time and open time.
4. A lookup is compared with the target of 0.5 s (DEC-42). Missing it does not hold the task open: after a fair attempt the measured figure stands (owner, 2026-12-26). The other actions have no bar but the machine.

Not in the goal: tuning past what makes full size work, the release (TK-344), a wider Lean proof.

## Depends on

The plan, with files, checks and what may run side by side: docs/tk334-breakdown-2026-12-26.md. State lives on each row.

| row | task | what |
|---|---|---|
| F1 | TK-357 | rollback fix |
| F2 | TK-349 | glue in blocks |
| S1 | TK-359 | Set engine: the first write stops building a graph of the whole store |
| R1 | TK-360 | Roaring engine: a lookup reads its parent rows as one union |
| S2 | TK-361 | Set engine: an in-memory view by object, kept up to date by every write |
| S3 | TK-358 | set engine: "what can X see" |
| H1 | TK-362 | The oracle checks full-size benchmark records |
| H2 | TK-363 | Full-scale benchmark: the team site, better samples, a runner that resumes |
| G1 | TK-364 | Compressed graph index: new tables, packing, reads and apply, not wired in |
| G2 | TK-365 | Graph index: one function that reads all stored pairs |
| G3 | TK-366 | Graph index: every pair statement of a write goes through one module |
| G4 | TK-367 | Compressed graph index: the builder writes the new tables |
| G6 | TK-368 | Compressed graph index: what a write reads, with counts |
| G5 | TK-369 | Compressed graph index: checks and lookups read the new tables |
| G7 | TK-370 | Compressed graph index: a write sends its changes to the new tables |
| G8 | TK-371 | Compressed graph index: the self-checks see the new tables |
| G9 | TK-372 | Compressed graph index: cut over, the old pair table goes |
| G10 | TK-373 | Compressed graph index: old databases refused, the rebuild run for real, docs |
| M1 | TK-374 | Full-scale rehearsal: set and roaring engines |
| M2 | TK-375 | Full-scale rehearsal: graph index with wide writes |
| M3 | TK-376 | Full-scale final run: all cells at one commit |
| F3 | this row | peak memory per action, a line for one tuple |

Parents: TK-350 holds G1 to G10. TK-325 (team site) is delivered through H1 and H2. TK-332 (roaring engine) owes nothing before the run but R1. TK-356 (group subjects) is needed only if a group may be the X in "what can X see": asked of the owner 2026-12-26.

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
- 2026-12-26a (claude-code/cloud): Owner, 2026-12-26, verbatim: "I guess 334 is some kind of epic that lists a bunch of other tasks they need to be done? Make it explicitly list all the things it depends on , and put 334 at now / And lmk what the goal of 334 is so I can check we are pointed at the right thing and it is broken down enough to ultracode" (two contractions written out). Done: NOW (TK-344 to NEXT), sections Goal and Depends on. The goal wording is the agent reading, PROVISIONAL until the owner has checked it.
- 2026-12-26a (claude-code/cloud): Owner, 2026-12-26, verbatim: "I'm not sure what realistic limits are for something like this but I guess it should be able to run in this cloud env or on my laptop? [...] Set engine lookups from 5 mins to 0.5s might be a little too ambitious so give it a fair shot but if we can't then we can't and we'll take whatever numbers come out of it. / Okay to add the realistic jira or confluence, but isn't this dataset a real one?" READING (agent, PROVISIONAL): the limit is the machine, 4 cores, 15 GB RAM and about 53 GB of free disk (cloud, RUN 2026-12-26). Every cell has to finish inside it. 0.5 s per lookup stays the target, not a condition of done. Third site added: the team-shaped Jira tenant (TK-325: 240,397 issues, 1,000 people). Realistic Confluence is the share of restricted pages, 5% beside 50%, already planned. All sites are generated (benchmarks/atlassian_scale_gen.py), none is an export. benchmarks/full_scale.py knows no team site yet: owed.
- 2026-12-26a (claude-code/cloud): Owner, 2026-12-26, verbatim, answering the four questions of docs/tk334-breakdown-2026-12-26.md section 6: "1 sure okay but ideally change the table name so we don't nuke the old tuple store by accident and can still roll back, primarily so we don't rule out backtesting for now so we know the new db schema works the same / 2 wait why's it different? I guess the roaring engine doesn't support this out of the box? But graph and set do right? / 3 you're in a Claude cloud env so I don't think anyone should be bothering you in here / 4 yes push at any time and as often as you want to your branch". READING (agent, PROVISIONAL): (1) a breaking version is allowed; the compressed form gets new names for EVERY index table it rebuilds, nodes, residues, outbox and cursor included, and no code drops or writes an old one. (2) all three engines take a group as the subject; it is the graph index that fails about 100 parents deep and is slow, so TK-356 STAYS on the list, because the engines must answer alike. (3) the final run is here. (4) standing leave to push claude/festive-lovelace-90qtk0.
- 2026-12-26a (claude-code/cloud): Hours of the final run, from an independent check of the benchmark tool: about 12 h as it stood, about 7 with three cuts (graph build limit 10 minutes, memory of a slow lookup taken from the timed call, no unmeasured slow lookups). This does not count graph cells that really build: unknown until TK-367 measures full size.
- 2026-12-26a (claude-code/cloud): PROVISIONAL benchmark choices (agent, on wt/benchmem 636da37, not merged): a slow lookup is asked once and printed with n=1, checks and writes at most twice; its peak memory comes from that same timed call; a graph build stops at 600 s by default (--build-cap overrides, the cap is printed). Follows the owner rule that actions slower than about 2 s need one or two runs. Estimate for all 24 full-size cells 7.4 to 11.1 h, reasoned, before the TK-359 saving and without graph cells that really build. Evidence: docs/tk334-full-scale-benchmark-2026-12-25.md on that branch.
- 2026-12-26a (claude-code/cloud): Owner, 2026-12-26, verbatim: "Probably because postgres eats local CPU and ram? But it's okay to run the full benchmark on SQLite only if that helps, we prove pg correct separately". So: the full-size cells and the full-size Jira build run on SQLite only (12 cells, not 24). Agent call, PROVISIONAL: PostgreSQL gets small-scale cells (about 0.1) for a speed comparison, and its correctness stays with the postgres leg of the gate.
- 2026-12-26a (claude-code/cloud): The full-scale benchmark tool is merged (independent check: MERGE, four fixes in). Plan: 12 full-size SQLite cells, 2.5 to 4.3 h, reasoned, without a graph index that really builds. First full-size graph build done, see TK-367.
- 2026-12-26a (claude-code/cloud): Full-size figures of all three engines on SQLite are in: docs/evidence/full-scale-final-2027-01-01/README.md. No wrong answer. Check is under 4 ms and who can see Y under 15 ms everywhere. Over the 0.5 s target: what can a person see on full Jira, on every engine (4.6 to 7.7 s for 896,333 names); on Confluence with 5% restricted, roaring 1.4 s and the graph index at the line (0.50 s typical, 0.69 s heavy); the set engine by lookup, 6 to 7 s, but 0.13 to 0.53 s by lookup_bitmap. Graph writes remain slow: 19 to 32 s for a person joining a small group, 50 and 61 min for the widest Jira grant and its removal, 13 min on Confluence 5%. Left before closing: TK-384, then the two Confluence graph cells again.
- 2026-12-26a (claude-code/cloud): TK-411 (wide writes on whole sets) added as a dependency on the owner word of 2027-01-01. Found beside it: TK-412, the Confluence fixture has 6 of 15 space permissions and the benchmark grants the big group view only, so its big-grant figure is a low one.
- 2026-12-26a (claude-code/cloud): DEC-51: the graph index gets one more attempt on the current sites (TK-411, TK-351, TK-384); if it is not close to the other two engines, the owner will probably archive it or keep it for small sites. The fuller Confluence permissions (TK-412) do not block this task.
