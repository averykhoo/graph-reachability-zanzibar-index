# vs11 report (verifier of 8ba09d5, 3604037)

FROZEN 2026-12-31: the checking agent's own notes, as written.

- wheels: my own v013/v014 and the author's venvs: whl sha256 = PyPI JSON digest (c5ae4ad1.. / fa427b3c..); 38/65 package files equal the wheel, no extra file, RECORD 42/69 entries, 0 bad.
- CHANGELOG released sections (0.1.4 on) byte-equal to 07f91d2.
- g0 grids: plain 94/220 ALLOW, nested 136/480, boolean 136/518 (22 denied by block), wildcards 141/486 (23 denied by ban, 9 star tuples, 2 userset-star, 1 object star), jira 559/24462, conf-shaped 192/1220, confluence 884/18571
- xw.py/x13.log: sync=False + catch_up + expand + check_many + toggles, 0.1.3 SQLite: all ok; only red is the deliberate one (old sync store not rebuilt).
- own full 0.1.4 SQLite run: rc 0, log identical (248 lines) to the author's bar paths and seconds; log replay == stored tuples for all 9 stores
- alt.py: added doc sentence true both ways, 0.1.3 and 0.1.4 (alt stale without its own call, right with it)
- nose.py: Store.check with SetEngine reads made to raise still answers; SQL touches cursor_v2, reach_out_v2, node_v2, residue_v2, tuple_log only
- faults in copied trees, author's run.py: ans (block ignored under a star) red G1,G0=G1,G2,G5,G5w; old (new remove_tuple deletes one zanzibar_edge row) red "2 tables of the old release"; lost (one tuple row deleted, log kept, 100th write) and swallow (add returns token, writes nothing): G2/G5w/history_kept all stay ok (275 rows vs 276 written, 273 vs 275); red only via the 'load' of the fresh db. GAP: worker.py::write never compares stored() with `have`, prints len(have) as "stored".
- counts.py: in all four committed logs total tuple rows = sum of written set sizes at 4 points each, so the real runs lost nothing.
- own full 0.1.3 PostgreSQL run rc 0 (1096 s), log identical to the author's; 0.1.4 xrun on PG rc 0 (252 ok), 0.1.3 xrun on PG only the deliberate red
- old-table damage after the old rebuild: 1 zanzibar_edge row -> 1 answer; 6 zanzibar_residue rows -> 41 answers, seen on all surfaces
- one-line check in worker.py::write catches lost and swallow (sfx_*.log); doc tests 75 passed; vs11_* databases dropped
- VERDICT: MERGE AFTER FIXES (one small one, the write check + README sentence); the claims themselves hold
