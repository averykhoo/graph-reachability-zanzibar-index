# TK-403 bulk write prototype: evidence

FROZEN 2026-12-30: raw evidence, not edited.

What [`docs/tk403-bulk-write-design-2026-12-30.md`](../../tk403-bulk-write-design-2026-12-30.md) was measured with.
`prototype.patch` applies to commit `7ca35e7` and is NOT library code: its known gaps are in section 2 of the design.
`scripts/` holds the timing, equality and fuzz scripts (paths inside are of the machine that ran them), `logs/` their
raw output. `logs/tests-bulk.log` is an earlier version of the prototype, with the path forced on.
