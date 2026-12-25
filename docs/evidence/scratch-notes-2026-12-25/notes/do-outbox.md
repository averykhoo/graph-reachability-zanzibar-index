# do-outbox running note
Design: bulk_build writes ONE marker row (action SNAPSHOT) instead of a row per pair; drain_deltas/outbox_rows raise SnapshotRequired across it; prune keeps newest marker; incremental rebuild writes marker too (_materialise). cascade over marker raises; verifier -> verify_all.
PG on 56051, dir in /tmp/claude-0/s/625499367457/scratchpad/do-outbox.pgdir
src+tests+docs written; sabotage recorded; now wide tests, logs /tmp/claude-0/s/625499367457/scratchpad/do-outbox/part-*.log; then commit, stop PG
DONE committed; PG removed
