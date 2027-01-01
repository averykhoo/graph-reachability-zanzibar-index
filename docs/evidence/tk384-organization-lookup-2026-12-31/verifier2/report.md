ACTIVE-PLAN: independent verification of TK-384 at bb80377 (wt/tk384), 2027-01-01. Clone: v384; scripts: v384s/.

READ: diff 8279dc6..bb80377 whole. REASONED: star rule in selfsets._star_holds is the same as processor.ttu_check (own shape; else an instance = a name with a node).
Finding (trivial): tests/test_tk384_self_sets.py::test_the_statements_do_not_grow_with_the_parents_held docstring holds the placeholder SABOTAGE_BATCH instead of observed output.
RUN: 6 named test modules + benchmark tests: 418 passed rc 0. camp.py 7310000-7310700: 490 worlds, 207,728 comparisons, 0 differences.
camp2.py 8420000-8420500: 500 worlds, 700,640 checks, 0 differences. camp3.py (own; v384s/camp3.py) 1000-1702: 703 worlds, 37,120 lookups (24,543 unmentioned), 2,639,044 oracle comparisons, 1,317 chunk jumps, batches of 1/2/3/900, 0 differences.
Shipped-test mutants so far: red = star_shape_ignores_type, mentioned_by_bare, mentioned own-pred. GREEN (survive): len_gt_1_false, own_wrong_any, patched_any_type (equivalent, reasoned), nonfar_scc_skipped.
PostgreSQL 16: shipped tk384/tk356/tk349 63 passed rc 0; camp3 20000-20184: 185 worlds, 686,601 comparisons, 0 differences. PG collect 3101.
big.py: 2,100 held parents / 9k objects at production batch size: lookup = set engine, oracle sample right.
Test gaps (code right, mutants survive shipped tests; hand.py shows each is a real behaviour): own_wrong_any (WRONG ALLOW), len_gt_1_false, no_own_wany, batch_drops_second (missing answers). each_last_chunk_only and of_family_chunk0 are caught by tests outside test_tk384. nonfar_scc_skipped, patched_any_type, names_batch1: equivalent in answers (reasoned; camp green).
Wider modules (tk383, lookup_oracle, tk381, tk386, tk369, tk349) also stay green (162 passed) under own_wrong_any, len_gt_1_false and batch_drops_second; no_own_wany: see v384s/mut-s3b.log.
No test under tests/ names the new benchmark row (ORGANIZATION, sampled_organization).
Floors: tests 8469 = 8469, conformance 1297 = 1297, PG collected 3101 = 3101. MIN_PG_ON_SERVER=2482 NOT measured (whole PG leg not run).
VERDICT: GO AFTER FIXES (tests only: pin own_wrong_any, len_gt_1_false, no_own_wany, a batch over 900 parents; fill SABOTAGE_BATCH). No wrong answer found.
