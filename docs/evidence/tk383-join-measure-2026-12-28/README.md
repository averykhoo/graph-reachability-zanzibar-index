FROZEN 2026-12-28. Evidence for docs/tk383-group-joins-2026-12-28.md.

# TK-383 measurements, 2026-12-28 (RUN on commit 0d6e78d, SQLite, set form, shared 4-core machine)

Python: `/root/.venvs/zanzibar/bin/python`. `PYTHONPATH=<checkout>:<checkout>/src:<this folder>`. Databases go to
`$T383_DIR` (default the temp dir). `build.py <scale>` first (Confluence, restricted share 0.5; 0.1 takes a minute).
The set engine a `Store` opens takes about 0.6 GB at scale 0.1.

| script | what |
|---|---|
| `measure.py 0.1` | one add and one remove of a person in g56: pairs, keys, statements, calls, self CPU |
| `phase.py 0.1 [bound]` | inclusive CPU by phase (`T383_NEW=1`: with the trial code) |
| `bound.py 0.1 5000` | the shipped road with `overlay.PAIRS_IN_MEMORY` lowered: what a 10x larger write does |
| `levels.py 0.1 old\|new\|newchunk [bound]` | join on the shipped road and on the trial, with a digest of the stored state |
| `space.py 0.1 old\|chunk\|levchunk` | "a big group gets a space": CPU, peak memory above the open store, state digest |
| `t383plugin.py`, `chunked.py` | THE TRIAL, patched in from outside (also pytest plugins: `-p t383plugin -p chunked`). `T383_SCOPE=all\|named` |
| `fuzz.py 0 8` | oracle + row equality with the shipped road; `T383_CHUNK=3`; sabotages `T383_SAB=nounion\|nopass` |
| `full.py` | read-only counts on the full-size trial database |

`results.txt`: the literal figures the doc quotes.
