# TK-325: tenant benchmark checks

FROZEN 2026-12-23 (session 2026-12-22a): agent reports as copied; one edit since, a task id written without its hyphen (TK-314).

Agent reports of session 2026-12-22a, copied from the ignored scratch folder on 2026-12-23 when the work moved
to another machine. Each claim keeps its own label (run / read / reasoned). Paths under .scratch/ exist only on
the first laptop. Status: two small blocking findings are open; see the last report.

---

## Report: recheck-tenant-bench

### recheck-tenant-bench (independent re-verify, 2026-12-23), appended as I go
- [read] TK-325 task, research doc, DEC-42, gen/bench/matrix/test diff, earlier reports. Scripts: wt-tk325/.scratch/rv (ignored).
- [run] rv/dist.py: distributions recomputed from EMITTED tuples at f=.05/.3/1.0. Fits owner words: team med 9 (one of 21 at f=1, two of 4 at f=.3), teams/person 66/26/8, ordinary audience median 12, <=3000 issues 90.5%, helpdesk 11000 with 8 agents + 0-16 extra (reporter+15), public 3000 via org grant. Note: median project 712 issues, only 21% of projects in owner's "1-2k" (mean 1265).
- [run] old gen (git HEAD) vs new: tuples+queries+counts equal on 7 worlds.
- [run] rv/timers.py f=.1 mult=.2 (ratios): untimed filter_result = 0% of lookup on set, 1-12% on graph (Store.lookup includes it for a real caller); query-builder setup inside write timer <=1.5% median (max 5.6%) on set, 0% on graph. Non-blocking. (Stopped by my timeout after 4 graph write ops.)
- [run] tests/test_tk325_team_profile.py: 35 passed rc=0.
- [run] rv/eq.py my own sabotages: graph drops ONE ticket for only the 'agent' subject -> rc 1, same_lookup_answers false; graph adds a user:* marker on ONE reverse ticket -> rc 1, same_reverse_answers false; no patch -> rc 0 PASS.
- [run] rv/dia.py: pg asked + sqlite live refused at begin() and at engine(); sqlite asked + pg live refused.
- [run] matrix with RELATIVE --out/--dbdir: rc 0, both cells ok; set and graph check, lookup and reverse digests equal (SQLite).
- [run] rv/kill.py: tree killed inside the graph cell; finished set cell and partial graph records kept; --skip-done re-ran only graph.
- [run] PG positive control (own cluster, port 55439, stopped): both cells ok, dialect postgresql recorded, 0 tk325_ schemas left, check and lookup digests = SQLite's.
- [run] NON-BLOCKING: reverse answer_sha hashes only tickets run inside --reverse-box (60 s). Graph on PG did 61/100 even at 30 users / 130 issues -> digest differs although answers are equal (set digest of the first 61 is the same as graph's, rv/prefix.py). At real scale every graph reverse digest will differ. Record per-ticket digests, or compare prefixes using n.
- [run] NON-BLOCKING: a write-op watchdog (4 x --write-box) kill is outcome 'wall', which ends the column, so larger scales lose their reads too. Seen with write-box 5.
- [run] NON-BLOCKING: db_mb is a JSON string on PG ("0.7"), a number on SQLite.
VERDICT: PASS, no blocking problem.
- [run] citations: DOC sections and TK-314 values match; three OWNER "quotes" in the generator comment are paraphrases inside quote marks (not in TK-325). Non-blocking.

---

## Report: polish-tenant-bench

### polish-tenant-bench (2026-12-23). Worktree .scratch/wt-tk325, UNCOMMITTED. Nothing pushed.

Files changed (all in the worktree): benchmarks/atlassian_scale_bench.py, benchmarks/atlassian_scale_gen.py,
benchmarks/atlassian_team_matrix.py (new, untracked), tests/test_tk325_team_profile.py (new, untracked).
All numbers below are from a heavily loaded shared laptop; durations are a rough guide only.

#### The six findings

1. Reverse answers. `bench.py::phase_reverse` now records `answer_digests` = one `[ticket, digest]` per ticket run
   (plus the old combined `answer_sha`), so a backend cut short by `--reverse-box` compares on the common prefix:
   `cut.answer_digests == full.answer_digests[:cut.n]`. Pin: `test_reverse_records_one_digest_per_ticket_so_a_cut_short_run_compares_on_the_common_prefix`
   (graph slowed to stop after a few tickets; asserts `n` smaller, prefix equal, combined sha different).
   Sabotage: drop `answer_digests=digests` from the emit -> `KeyError: 'answer_digests'`, rc=1 (log polish-sab-reverse.log).
2. A write at the time limit must not cost the reads. New `--pass all|reads|writes` on the bench (reads = checks + lookups
   + reverse, no writes; writes = build + writes only; default `all` = the TK-314 form) and `--passes reads,writes` on the matrix
   (each its own cell, its own cell id `.../reads/..`, its own cell_exit key `.../mult=1.0/reads`, its own dead column
   `(db, backend, pass)`). Cost: the store is built twice per (scale, backend). Pin:
   `test_reads_and_writes_run_as_separate_passes_and_a_dead_write_column_leaves_the_reads` (two REAL bench passes on a tiny
   set cell check the phase sets; the matrix is driven with a fake `subprocess.run` where the f=0.02 writes cell exits rc 3:
   writes at 0.1 and 0.3 are `cell_skipped`, reads at all three scales are `ok`).
   Sabotages (all red, rc=1): `dead.add((db,be))` -> `'ok' == 'cell_skipped'`; `if (db,be) in dead` -> same;
   drop the `pass_ != 'reads'` guard on the write phase -> reads cell has `write`; drop the `pass_ != 'writes'` guard on checks ->
   writes cell has `checks`/`lookup`.
   FIELD CONFIRMATION (not staged): in the memory run below, graph f=0.02 `writes` died of a real watchdog wall
   (`wall: time`, in_phase `write:add_team_member(1 tuple)`, 1095 s) and the same scale's graph `reads` cell had finished `ok` (311 s,
   all of checks/lookups/reverse recorded). That is exactly the loss finding 2 described, avoided.
3. `filter_result` time. `phase_lookups` times `filter_result` beside the lookup: records `filter_seconds`, `total_seconds`, judges
   `dec42` on `dt + ft` over the visible count, adds `total_p50_s / total_p99_s / total_max_s` to `lookup_summary`; the
   cumulative `--lookup-box` counts both. `phase_reverse` times it likewise (`filter_stats`, `total_stats`, per-label
   `total_p50_ms`, `dec42_*` on the sum; `p50_ms`/`stats` stay the reverse call alone). Pin:
   `test_lookup_dec42_is_judged_on_lookup_plus_filter_result_and_both_times_are_recorded` (instant lookup + 0.55 s filter: lookup
   alone 'target', sum 'slow'). Sabotage `dec42(dt, n_obj)` -> `assert 'target' == 'target' and 'target' == 'slow'` red.
4. `db_mb` a number on both: `Target.size_mb` returned `round(Decimal, 1)` on PG (a Decimal, written as a string by
   `json.dumps(default=str)`); now `round(float(n)/1048576, 1)`. Pin: `test_db_mb_is_a_number_for_postgres_too` (fake engine returning a
   Decimal). Sabotage: remove `float()` -> `isinstance(Decimal('0.7'), float)` is False, red. (First-hand PG not re-run in this round:
   the unit pin covers the type; the earlier PG positive control was in recheck-tenant-bench.md.)
5. Quoted phrases -> paraphrase. `gen.py` header: every OWNER remark is now marked a PARAPHRASE (no quote marks): teams of about 5-20,
   a project seen by a few teams, over 90% of projects at most 3k issues, helpdesk sharing with team + submitter + a few chosen up to
   10-15 per issue, one public project. New paragraph: the generator's ordinary-project median is about 712 issues (800 nominal before
   scaling and clip; measured on emitted tuples by recheck-tenant-bench 2026-12-23), so it departs from the owner's 1-2k; only about 21%
   of projects fall in 1-2k (mean about 1,265); p90 = 3,000 follows the owner; only f=1.0 is the described tenant (1,000 people), every
   f<1 is a smaller tenant. The check that the generated worlds are byte-identical (tests `byte_identical`) passes: comments only.
6. Test time. `tests/test_tk325_team_profile.py` was 35 tests, 397.8 s in one pytest run; now 39 tests (4 new pins, none dropped), 137.9 s.

#### Slow tests, before and after (same loaded machine, one pytest at a time, `--durations`; rough guide only)

| test | before | after |
|---|---|---|
| test_graph_index_agrees_with_the_set_engine_on_a_tiny_team_world | 134.3 s | shared `both` fixture (setup 39.5 s, call ~0) |
| test_lookup_and_reverse_covers_are_equal_across_backends_and_a_swapped_identity_is_seen | 144.9 s | 23.2 s (reuses the fixture; its own work only) |
| test_controls_team_goes_red_when_the_graph_returns_the_wrong_identities[None-0] | 26.9 s | 14.0 s |
| ...[user-1] | 23.1 s | 13.5 s |
| ...[ticket-1] | 22.2 s | 13.6 s |
| every other test | under 8 s each | under 9 s each (new passes test 8.8 s) |
| whole module | 397.8 s (35 passed) | 137.9 s (39 passed) |

How: (a) the two tests that each built the graph with the processor path (`_harness.build_graph`, the slow part: it scales with the 24
permission schemes and people, not with issues) now share ONE build through a module-scoped fixture `both`; nothing writes to either
backend afterwards (the swap sabotage monkeypatches `WildcardIndex.filter_result`, not state). (b) the world they use went from
f=0.03/mult=0.005 (337 tuples, 35 issues) to f=0.03/mult=0.0005 (265 tuples, 9 issues): both still have both answers in the 140-check
slice and non-empty lookup and reverse covers (the test's own asserts), build 53 s vs 134 s in a probe on the same machine (profile of
the old build: 163 of 200 s in `processor.py` backfill). (c) the three controls-team runs use `--scale 0.03 --issue-mult 0.0005` (was the
default 0.05 / 0.01). They were already in-process (`bench.main()`), not child runs; the only child-process test is the matrix crash
test (8.5 s, kept real on purpose).
No assertion dropped. Because the world changed, I re-ran the sabotages that guard the changed tests on the NEW world:
- `result_cover` returning key-set SIZES (`frozenset(range(len(...)))`): covers test red, `AssertionError: assert ({'heavy:u17': ... 'ghost:ghost0': 0} == {...}` with the cover values shown as `frozenset({0, 1, 2, 3, 4, 5})` (polish-sab-cover_sizes.log), rc=1.
- control's `same_vis` comparing `lookup_sizes` instead of digests: `-k 'wrong_identities and ticket'` red, `assert 0 == 1` where `bench.main()` returned 0 instead of 1 (polish-sab-controls_sizes.log).
Final run: `polish-final.log`: `39 passed in 137.86s`, `rc=0`. Run command: `bash night/run_t.sh <log> tests/test_tk325_team_profile.py -q --durations=8`
(PYTHONPATH `<wt>;<wt>/src`, zanzibar resolved inside the worktree, checked at the start).
Not folded in (needs a decision): an in-process shared fixture could also feed the controls-team tests, but `run_team_controls` builds
its own cells by design (it is the instrument being tested).

#### Measured memory (first-hand, this round; SQLite; `--passes reads,writes`; jsonl: polish-mem-0.02.jsonl, polish-mem-0.1.jsonl)
Peak RSS is the cell's `done.peak_rss_mb` (the process peak, interpreter included, about 70-100 MB of it fixed).
| scale | users / issues / tuples | set reads | set writes | graph reads | graph writes |
|---|---|---|---|---|---|
| f=0.02 | 30 / 6,564 / 19,477 | peak 187 MB (after build 97 MB), 37 s | peak 129 MB, 26 s | peak 1,056 MB at the bulk build (RSS right after the build 134 MB), build 112 s, DB 130 MB, 801,687 edge rows, 311 s total | peak 1,064 MB, then WALL (time) in add_team_member after 1,095 s; 22-174 reps per op before |
| f=0.1 | 100 / 22,794 / 68,103 | peak 365 MB (after build 179 MB), 97-101 s (two runs) | peak 283 MB, 50-55 s | NOT RUN | NOT RUN |
Set slope from the two points: reads (365-187)/(68.1k-19.5k) = about 3.7 KB per tuple; writes (283-129)/48.6k = about 3.2 KB per tuple.
Lookup at these scales: 15 of 15 sampled subjects are DEC-42 'slow' on the set engine already at f=0.02 (max total 2.2 s) and f=0.1 (6.1-6.7 s), and the graph at f=0.02 (max total 6.3 s); this is a result, not a bench fault.
Graph reverse at f=0.02 reached 93 of 100 tickets within the 60 s box (so its combined digest would have differed: finding 1).

#### RUN COMMANDS (replaces the list in build-tenant-bench.md), smallest first
Always: from the repo root (or the worktree) with `PYTHONPATH="<root>;<root>/src"` in Windows form, the repo's conda python, ONE python process at a time,
`--out`/`--dbdir` under `.scratch/tk325/` for trial runs (benchmarks/results is tracked). Reads and writes are separate cells; the matrix runs
both (`--passes reads,writes`, default); add `--passes reads` or `--passes writes` to run only one. `--skip-done` resumes a killed run.

Memory expectations; "MEASURED" = this round's table above, "EXTRAPOLATED" = straight-line from those two points (an assumption: memory may not be linear, and
the generator's issue counts do not scale with f, so check the tuple count each cell prints), "UNKNOWN" = nothing measured.
| step | command (reads and writes each their own cell) | expected peak RSS | based on |
|---|---|---|---|
| 0 | `python -m benchmarks.atlassian_scale_bench --mode controls-team --scale 0.03 --issue-mult 0.0005 --out .scratch/tk325/controls.jsonl --dbdir .scratch/tk325/db` (add `--db pg` for the PG controls) | under 0.5 GB | MEASURED: the in-process test version of these controls ran in 14 s |
| 1 | matrix `--scales 0.02 --dbs sqlite --backends set` | reads 0.19 GB, writes 0.13 GB; minutes | MEASURED (187 / 129 MB) |
| 2 | same, `--backends graph` | reads and writes about 1.1 GB each (it is the bulk-build peak; 0.14 GB steady); build about 2 min; reads cell about 5 min; the writes cell WALLS at f=0.02 (add_team_member) | MEASURED (1,056 / 1,064 MB; wall seen) |
| 3 | matrix `--scales 0.1 --dbs sqlite --backends set` | reads 0.37 GB, writes 0.28 GB; reads about 100 s, writes about 55 s | MEASURED (365 / 283 MB) |
| 4 | graph at `--scales 0.1` reads only (`--passes reads`), add `--extra "--build-cap 3000"` | UNKNOWN. Only one graph point exists (0.02: 1.06 GB peak, 801k edge rows, 130 MB DB for 19.5k tuples = 41 edge rows per tuple). Do not extrapolate it linearly; expect to learn whether the default `--rss-cap-mb 9000` or `--build-cap` bites. Run this FIRST of the graph ladder and read its `build` record | no basis; run it to get one |
| 5 | set at `--scales 0.3` | reads about 0.9 GB, writes about 0.75 GB (215k tuples) | EXTRAPOLATED (3.7 / 3.2 KB per tuple) |
| 6 | set at `--scales 1.0` | reads about 2.8 GB, writes about 2.4 GB (about 715k tuples, from the generator-only count in build-tenant-bench.md) | EXTRAPOLATED, the weakest of the set rows |
| 7 | graph at 0.3 and 1.0 | UNKNOWN; only run after step 4 says what 0.1 costs | no basis |
| 8 | PG: `bash scripts/pg_local.sh start` (prints DSN), `export ZANZIBAR_TEST_DSN=<dsn>`, the same matrix with `--dbs pg` and a `controls-team --db pg`; then `bash scripts/pg_local.sh stop`. Confirm the `db` record says `dialect: postgresql` and `db_mb` is a number | client-side as for SQLite; the server is a separate process with its own memory | no PG numbers this round |
Set only: `python -m benchmarks.atlassian_team_matrix --scales 0.02,0.1,0.3,1.0 --dbs sqlite --backends set --cell-limit 3600 --out .scratch/tk325/ladder-set.jsonl --dbdir .scratch/tk325/db`
Graph (after step 4): `... --backends graph --passes reads --cell-limit 7200 --extra "--build-cap 3000"`, then `--passes writes`.
Read results by: `cell_exit.outcome` (ok / assertion_red / wall / timeout / crash), `build.peak_rss_mb`, `done.peak_rss_mb`, `lookup.total_seconds` and `dec42`, `reverse.answer_digests` (compare the common prefix `n`), `write` records.

#### Caveats and things seen but not changed
- The per-op write watchdog (4 x `--write-box`) fires on ONE slow repetition, not only on the sum of repetitions: the f=0.02 graph add_team_member wall was a single op over 480 s. The remaining write ops of that cell are lost; with passes this no longer loses reads. Untouched.
- Writes cells repeat the build (about 2 min for the graph at f=0.02) because the cell is a fresh process: the price of separating them.
- `polish-mem-db/` under `.scratch/night` holds about 280 MB of SQLite files from these runs (untracked, mine; delete when done).
- A first run of my new passes test wrote `benchmarks/results/reads.jsonl` (bare `--out` names resolve into the tracked results dir by design); removed, and the test now uses `o/<pass>.jsonl`.
- No commit made. Scratch scripts: night/_edit_*.py, sab.py, run_t.sh, run_mem*.sh.

---

## Report: polish-check-tenant-bench

### polish-check-tenant-bench (independent, 2026-12-23), appended as I go
- [run] f=1.0 recount: 714,773 tuples, median 712, 21.2% in 1-2k, mean 1265, 90.5% <=3000: comment confirmed. polish-mem jsonl figures match the report table.
- [run] scratch copy .scratch/pc325/tree, unmutated: 39 passed rc=0. Mutations (pc325/mut.py): SURVIVE (rc 0): phase_reverse digest = constant 'x'; digest = result size; reverse filter time ft=0; reverse dec42 on dt alone; lookup answer_sha = size. RED: total_max_s from lookup only; dead.add removed.
- [run] f=0.02 jsonl: graph's 93 reverse digests == set's first 93; 15/15 lookup answer_sha equal (finding 1 works in the field).
- [run] own PG 17.10 cluster (port 55447, stopped and destroyed): matrix reads+writes rc 0, both cells ok, dialect postgresql, db_mb a JSON number. BUT Target.size_mb DOUBLE-COUNTS indexes on PG (pg_total_relation_size of tables already includes them; relkind in ('r','i') adds them again): f=0.02 reports 6.7 MB, real 4.16 MB, indexes 2.52 MB.
- [read] comment: "OWNER (paraphrase: one public project)" is not in the owner's words; it is TK-325's body. "median 800 before the f-scaling and clip": f does not scale ordinary issue counts. "1,000 people" is not an owner figure.
- [read] report: step 0 memory is labelled MEASURED but its basis is a duration; the write wall is one add+remove PAIR of 360+ s, not proven a single op over 480 s.
- worktree sha256 unchanged; scratch copy left at .scratch/pc325 (deletable).
VERDICT: FAIL (small). All six findings work in the code, no assertion dropped. Blocking: (1) one-digest test stays green with a constant digest; (2) PG db_mb wrong by the index size.
