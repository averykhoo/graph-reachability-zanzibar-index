# TK-403: two small speedups of a very wide write

FROZEN 2026-12-31: evidence measured against e308927. Not edited afterwards, except for this note.

> **Outcome, 2026-12-31 (after an independent check, `verifier/report.md`): neither change is in the library.** Where
> the text below says "committed", read "tried"; the code and its test are `set-node.patch`.
>
> - `set_node` stores into the node's `__dict__` behind SQLAlchemy's back. The check found the stored state equal on
>   every version it ran, and the saving real (7.6% insert, 6.2% removal). But when it simulated a SQLAlchemy whose
>   attributes no longer read from there, wrong counts were stored with no error at the default setting.
> - The variant with public calls only (`set-node-public.patch`) saves 4.8% and 3.8%, under the bar of 5%.
> - The test in `set-node.patch` also misses the store of `implicit`; anyone who takes it up must fix that first.
> - The noise is larger than the table's caption says: the Jira 0.2 base insert took 445 s once and 625 s once.

Base is e308927 (`overlay.PAIRS_IN_MEMORY` 200,000). One 4-core box, SQLite, Python 3.13, the reduced sites in
`/var/tmp/bulkspike_data` (every run works on a copy; `run.py`). Timed runs had no other test process beside them.
Each claim says whether it was measured or reasoned.

## Verdict

- **Built and committed: `Overlay.set_node` costs less.** It stores the two counts into the node object instead of
  two `set_committed_value` calls (`overlay.py::_set_counts`), and reads them once.
- **Built, measured, not committed: operand nodes read by id** (`operand-ids.patch`, applies on the commit of the
  first change). No time saved beyond the noise, and the memory it saves shows on one removal only.
- **"One update per node per piece of work" was not built as worded** (reasoned): the database already gets one
  row a node. What `set_node` costs is Python per pair, and `_change_edges_from_unreached` runs once per object, so
  deferring the counts across objects would leave `reference_count` stale for whoever reads it in between
  (the collection of nodes, the kill at zero).

## Profile at the new bound (measured, `prof/`)

py-spy on the base, "a big group gets a project / a space". The top innermost costs did not move from the step-5
profile at the old bound: `set_node` is first (7 to 10% of samples), object-mapper frames are 9 to 15%. Sending the
pair sets is a smaller share than at 50,000. `Pair.__init__` (5 to 6%) and the sort key in `blocks.py::_write`
(2 to 5%) are next; neither is clearly a better target than the two tried (reasoned).

## Change 1: `set_node` (measured)

- One call, in a loop on one node (`micro2.py`): 2.84 us on the base, 1.11 us with the change.
- Confluence 0.05, a group gets a space, eight alternating pairs (`confirm.sh`, `logs/confirm.txt`), median wall
  seconds: insert 16.87 to 15.88, removal 17.68 to 16.18. Median of the saving within a pair: 6.6% and 7.6%. The
  timer around the derived edges' entry into the overlay: 4.19 to 3.16 s.
- Jira is dominated by the pair sets and the gain is inside the noise (table below).
- Peak memory: unchanged.
- **What it leans on** (reasoned, pinned by `tests/test_tk403_set_counts.py`): on an object with no change of its
  own and nothing expired, `set_committed_value` of a plain column is a store into `__dict__`. Any other object
  still goes through `set_committed_value`. The test asks the installed SQLAlchemy.

## Change 2: operand nodes by id (measured)

`blocks.py::_read` loads an ORM object for every node it asks about. In a wide write 60 to 80% of them are operands
that are not themselves decided, of which almost none is ever changed (`census2.py`). The patch reads those as
`(id, key)` columns (`Overlay.find_ids`), and `processor.py::_Reads.node_id` looks there.

- Time: no gain that stands out of the noise (table below).
- Peak extra memory of the insert: 2 to 7% lower at every size.
- Peak extra memory of the removal: Jira 0.2 about 220 to 124 MB, twice (`logs/series.txt`, `logs/mem.txt`); the
  peak of the process 1494 to 1388 MB. No such drop at Confluence 0.2 or at 0.05.
- Statements: up by 0.1 to 3% (the one read of nodes is two).
- Why it was left out (a judgement): the bar was 5% of a wide write or a clear cut in memory. The largest peak
  of the insert moves by 3%, and the price is a second way to read a node.
- Not run on it: the test modules, the fuzz, the planted fault.

## Table (measured, `logs/series.txt`)

Wall seconds, one value a run, insert / removal. "1" is the committed change, "2" is 1 plus the patch. The box
repeats a run to about 20% at worst, so single runs at Confluence 0.2 and Jira 0.2 settle nothing.

| site and write | | base | 1 | 2 |
|---|---|---|---|---|
| Confluence 0.05, space | insert | 17.5, 16.4, 18.2 | 16.1, 15.4, 16.5 | 16.0, 15.9, 16.0 |
| | removal | 17.7, 17.0, 17.4 | 16.6, 16.4, 16.6 | 16.5, 17.9, 20.9 |
| Confluence 0.05, page | insert | 6.1, 5.7, 5.6 | 5.3, 5.8, 5.2 | 5.1, 5.2, 5.3 |
| | removal | 5.3, 5.0, 5.2 | 5.4, 4.7, 4.7 | 4.5, 4.5, 4.6 |
| Jira 0.05 | insert | 127, 148 | 105, 130 | 114, 103 |
| | removal | 121, 144 | 138, 132 | 140, 133 |
| Confluence 0.2, space | insert | 121 | 134 | 104 |
| | removal | 120 | 112 | 147 |
| Jira 0.2 | insert | 445 | 437 | 453 |
| | removal | 509 | 535 | 626 |

CPU seconds were within 0.6% of wall in every run. Peak of the process, MB, insert / removal: base and 1 are equal
(559/579, 623/676, 1250/1241, 1377/1494 for Confluence 0.05 space, Jira 0.05, Confluence 0.2, Jira 0.2).

## Same stored state (measured, change 1)

- `equal2.sh` (`logs/equal.txt`): Jira 0.05 and Confluence 0.05, four writes and their removals, the pair sets,
  nodes (with `reference_count` and `implicit`), families and residues equal to the base.
- Planted fault (`plant2.py`, `PLANT=counts`, one count one too high once): the comparison shows the node.
- `fuzz2.py` (`logs/fz.txt`): 60 seeds of random writes on a boolean schema, also with a small block layout; a hash
  of every graph index table after each write is the same on both trees, and checks agree with `tests/oracle.py`.
- The test modules that touch `overlay.py` and `blocks.py`, the cut-off-write, change-report, self-check and lookup
  modules among them, pass on the committed change on SQLite, and their server-backed part on PostgreSQL
  (measured).
