# Columnar closure, the case FOR (working notes, 2026-12-24)
READ so far: core.py::_add_direct_edge_unsafe_impl enumerates |A|x|D|+|A|+|D| pairs AND reads every existing row (needed for flip detection -> outbox).
processor.py::_map_deltas_to_keys consumes one outbox row per flipped pair; _reconcile_subject probes edges pointwise; derived results written back as direct edges.
tk345 json: non-closure statements 0.37-0.93 of a routine write.
Probe script: /tmp/claude-0/s/625499367457/scratchpad/col_for/shape.py
RUN shape.py o200 (1,047,301 pairs, 1000 users/200 issues open): row table+indexes 65,273,856 B (62.3/pair); columnar sorted+delta varint+zlib6 65,536-pair segments: s2o 39,276 B, o2s 22,019 B => 61,295 B both = 0.0585 B/pair (1065x). Roaring per key: 430,692+326,365 B payload. can_view: 198,166 pairs, only 3 distinct audiences. 524,922 pairs (50%) are processor-written derived direct edges; 515,332 indirect only.
RUN shape.py o1000: 4,825,706 pairs, rows 304,619,520 B; columnar 179,973+85,336=265,309 B (0.055 B/pair, 1148x); roaring 1,787,309+1,521,188 B; 25 distinct can_view audiences over 1000 tickets; derived-direct 2,522,121.
RUN s200 (scoped): 790,404 pairs, 49,111,040 B rows; columnar 46,015+22,017=68,032 (0.086 B/pair, 722x); roaring 770,491 B; 156 audiences of 200; derived-direct 312,695.
WEB clickhouse collapsingmergetree doc: Sign rows collapse in background merge at unknown moment; reads must sum(Sign) or FINAL.
RUN shape.py o200 w (writes, paranoia off, all 5 kinds x3): add issue 3999-6380 pairs, all flips, 0 count-only updates; ~48-52% go into derived public families for ordinary issues, up to 63%; reconcile 5103-6358; statements 53,569-85,014 with 24-30k outside closure.
 add_team_member target 2 (u989->g0): 307 rows changed, 185,117 _reconcile_subject calls, 616,081 statements, 613,518 outside (99.6%). s200 target 0: 65 rows, 46,734 reconciles, 117,636 / 116,815 outside (99.3%).
 CAUSE (READ): processor.py::_fan_out and the feeders in _map_deltas_to_keys only ever call full(key): every dependent object is re-derived for ALL subjects though one subject changed. Subject-scoped fan-out is a relational fix worth more than any storage change (REASONED).
 s200 stopped by me after 4 writes; team world not run.
RUN post.py: one ticket's pairs (med 4989 / 4304) as ONE compressed delta blob = 698.5 / 481 B median; shuffled ids 0.145 (o200) and 0.231 (o1000) B/pair; ticket pairs per user, o1000 min/med/max 2798/4182/6676 for 1000 tickets.
Sizes exclude count column, derived flag, row/page overhead, block index.
Verdict: storage solved, enumeration + cascade not. Build number: statements outside the closure <=20% on worst routine write; now 99.6%.
Worlds deleted; scripts + json + logs kept in col_for/.
