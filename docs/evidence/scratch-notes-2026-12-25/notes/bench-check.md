bench-check notes (RUN 2026-12-25, commit 5847319)
- autovacuum worker that starts and ends in a stretch -> attribute_cpu 'ended' -> serving(): 0.41 s charged to 586 'select 1' (0.877 vs 0.15 ms/op), default naptime, 30 s stretch.
- PG in another pid namespace: cell ends rc 0, state done, "-" for server CPU, reason not in any record; doc 2 says it stops.
- final options: 30 lookup people; mix asks only indices 9,19,29 (3 people), +/-10-16% CPU.
- independent CPU/statement/disk check on roaring PG and set SQLite agrees.
