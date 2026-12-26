# seam note
17:55 equality fuzz eq.py/cmp.py: rows equal 706bcea vs seam on 80 seeds; outbox order sometimes differs
PYTHONHASHSEED=0: rows and exact ordered outbox equal 40 seeds (old code itself is hash dependent in order)
18:05 statements (advance_index route, bench_store.py) 300i: new 55/57, level 40/47, widest 44/44, narrow 38/38, site 38/44; conf: site 109/112, restrict 69/68, new_page 59/46, move 28/26. Base widest 11409.
!!! 18:58 FROM THE COORDINATOR (independent check of the prototype, major, RUN): stale ALLOW through the public route (add_tuple/remove_tuple, then run_cascade(watermark); so Store too) when the cascade flips more than 4 x BOUND pairs: seam.py::Overlay.rows_after, given a real outbox id as `after` (not FAKE, not wm0), returns old rows plus self.flips, but forget() has already moved earlier flips out, so later rounds never see them. Fix that worked there: return Spilt(self, 0) when self.spilt. src/ must not have this: add a test on the Store route with a small bound (300 docs, bound 20, group removed: Store.check must turn False everywhere), also with an older watermark and several cascades in one transaction. Repro scripts: notes/blockcheck/.
## 19:50 UTC
- HEAD fba63cb. Outbox row lost its name (Overlay._send_flips after _send_nodes) found by the witness world at bound 1, fixed.
- conf-tiles 1-5 green (verify.sh, runs/c1.sum c2.sum). tests tiles: runs/f2.sum; tile 1 had 2 reds (both fixed), tiles 1+2 to rerun on final tree (f3).
- bench alternating: res.jsonl (alt.sh), table.py; then pub.sh copies evidence. Equality final: eq/all.txt (eqall.sh).
- left: PG leg (runs/pgleg), doc placeholders (@TABLE@ @FACTORS@ @EQUAL@ @RUNS@), records phase, stop PG server.
22:35 final: g1 tiles, gc conf, pgleg3, r1 records, l1 lean green; PG server stopped, /var/tmp/seam-pg-j39t3d NOT deleted (removal refused by the harness)
