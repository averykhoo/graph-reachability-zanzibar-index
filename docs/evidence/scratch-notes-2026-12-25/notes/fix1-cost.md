fix1-cost started; plan: restore full cells.jsonl from notes/do-cost/main.jsonl; new conditions.py (cold store/conn, groups on a page, server count, client share, heap effect); edit doc
smoke ok; found: 300+ groups on a page -> engine scans whole group#member family when wanted >= fraction of the type. split clocks: building the statement ~1/3 not 1/2 (profiler inflated). chain running -> notes/fix1-cost/{cond.jsonl,chain.log}
chain done; conditions.jsonl copied; next: doc edit + commit
committed; PG stopped; done
