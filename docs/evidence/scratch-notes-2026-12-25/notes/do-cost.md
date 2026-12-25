do-cost started; script docs/evidence/roaring-check-cost-2026-12-24/check_cost.py
RUN smoke confluence f=.003 sqlite (shared): 17 stmts at depth 1, 60 at 8, 262 at 40; ~0.4 ms client CPU per statement; median 22 ms -> over 10 ms already
own PG: notes/do-cost-pg.sh start|stop (56031); runner notes/do-cost.sh; outputs notes/do-cost/*.jsonl
KEY (RUN, small): what-if "driver" form (one text statement per object hop) = 2.4 ms at depth 1-4, 9 ms at depth 40 on SQLite vs shipped 8..106; graph index 2.0-2.8, set 0.15-0.9. ~1/2 of shipped client CPU is rebuilding SQLAlchemy expressions per statement (cProfile).
Chain: notes/do-cost/chain.sh -> main.jsonl, chain.log
FINDING (RUN): PG 'rows removed by filter' grows with store (181/322/940 per check Jira f=.0003/.01/.1): PG16 planner reads whole small families to satisfy ORDER BY; edited pages() to break down by statement from the f=1 cells on
conf f=1 pg done: depth-fixed statements/rows/bytes equal at f .01/.1/1; median 57 ms mix under load 6; lookup typical .40 s heavy .67; PG reads whole space#organization/perm_view families (removed rows)
KEY 2 (RUN): PG server work per check is NOT flat: 'ord IN (-1,x)' is a Filter not an Index Cond for project/space families, so each check reads every project's/space's row: Jira f=1 (800 projects) ~7000 index entries, 457 buffers vs 122 at f=.01. Statements/rows returned/bytes ARE flat. planner.py (evidence dir) tests a fix (point arms) + larger families; run after chain.
Groups of person, group size: no effect (18 ms at 1/60/1000 groups; 10k-member groups 24 KB, no time).
planner done: family reads flip to exact index conds somewhere above ~800 members; costs <0.1 ms each; UNION ALL form for 200-batch triggers parallel Gather (300 ms) -> no parallel workers there. PG now unneeded: stop it.
chain ALLDONE 30 cells rc=0. f=1 cells ~1.5x CPU of f=.1 on sqlite but in Python expression building, not SQL -> testing with sizes.py (all sizes open in one fresh process, interleaved)
committed; PG stopped; all done
