# blockfix running note (repair of the major finding of blockcheck)
- RUN reproduced: spill.py 100 3000 1 -> 2,600 stale / 400 of 3,000 after join; store.py 20 300 -> Store.check True on 260; one.py 500 900 default bound -> 421,200 stale. gen seed 22 raises AttributeError on Nd (looking)
- Base src for the prototype is c1128f0 (notes/blockfix/base, ref = by_reference applied, old = da09b01 prototype). On the worktree's own src (3a landed: _write_people) a data cycle with a star change raises AttributeError: shipped SQL inside a call. Never a wrong answer; adding an override.
- REPAIR 1: seam.py::Since (rows above a real id = earlier calls' rows + spilt rows from the table, then blocks in memory). RUN spill/store/one/gen 6,22,26,53: all right now (0 stale, one.py 421,200 -> 0). Old behaviour kept as sabotage `spiltlost`.
- REPAIR 3 (minor): load_rects (many small rectangles as one covering one, <=1024 cells, less at small bounds), deletes by key for lone pairs and residue refs, node inserts in one batch on SQLite. RUN grow.py batch 400: 1,218/820 -> 22/40 statements (group), 2,023/1,227 -> 75/48 (star).
- override _write_people -> False so the prototype also runs on this worktree's own src.
- NEXT: routes.py (write|public|two|outer|outer2) in fuzz.py/fuzz2.py; witness worlds; Store; PG; ref; bench alternating; doc 13 correction.
- FOUND by the new routes: edges after a cascade in ONE open call used the stored parents the cascade had kept -> 3 stale ALLOW (fuzz seed 20, route outer2). No public caller sends that; repaired in Overlay.edges (sabotage `oldmemo`).
- RUN witness.py green everywhere, red under spiltlost (public, outer, real Store) and oldmemo; limits.py public (default bound, 900x500): 0 left / spiltlost 421,200 left; batch: 400 bans 19/37 (group), 45/40 (star) statements.
- PG: my own server on 56713, data /var/tmp/blockfix-pg-* (path in blockfix/pgdir). Campaign blockfix/camp.sh -> camp.log
- RUN camp.log (lite, ref, pg, head src, owc): 0 wrong, rows equal shipped. Sabotages red in fuzz2 (spiltlost 1 case, oldmemo 3), fuzz.py green for both (worlds too small); fuzz3.py = the check's generator, tracked, with routes.
- RULE before timing: code frozen (hashes below); SQLite 1000i widest, 8 alternating pairs old(da09b01)/new, 5 repeats a process; kill figure = scaled median of the 8 process medians, do and undo; unscaled reported too. No rerun. All nine writes: 3 alternating rounds of 3, both databases.
9fe6f0af2248085dd63b43d744100e51333b1911299e15e76fc061eeb9a28a7a  /tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25/seam.py
375adf35f29b0566930905a917816c13165e7b65e2ea9c20d1ba8e877eeaad9e  /tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25/glue.py
50367a0f76d0db696c8c66c915de0248105c6884736136a9024d6b8b288ce3cc  /tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25/sets.py
- FOUND by fuzz3 (seed 80040): a person whose last edge goes while a data cycle is being cleared -> AttributeError, a legal write refused (da09b01 too, glue.write). Repaired in glue.py::cycle (start again for everyone), witness world + sabotage midway.
- RUN camp2/camp3 (fuzz3, both dbs, ref): 0 wrong after the midway repair. FROZEN:
9fe6f0af2248085dd63b43d744100e51333b1911299e15e76fc061eeb9a28a7a  /tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25/seam.py
57cee552c05308f04ec85de3ffad6755ef03de5a5360023fb63b9309d43a4be5  /tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25/glue.py
50367a0f76d0db696c8c66c915de0248105c6884736136a9024d6b8b288ce3cc  /tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25/sets.py
- RUN kill series (8 pairs, machine load 9): widest 1000i SQLite scaled medians do/undo old 130.6/134.9, new 139.9/133.3; unscaled over 150. GO by the rule. calls.py (deterministic): 429,578 -> 429,658 Python calls, so the do difference is noise.
- RUN nine writes 3 rounds both dbs: ratio new/old median 1.015 SQLite, 1.00 PG; digests (rows, rows+outbox) equal da09b01 at 300i and conf. NEXT: repo tests with plugin (public route), limits.py, doc, commit, stop PG
- RUN repo suites (Store, parity, hypothesis, matrix; public route, bound 5) 109 passed new AND old: the repo's tests do not see the fault.
- COMMITTED; server stopped and deleted; copies removed
