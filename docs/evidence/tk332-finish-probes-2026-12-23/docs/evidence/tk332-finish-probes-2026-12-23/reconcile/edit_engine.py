import re
p='docs/tk332-finish-plan-2026-12-23.md'; t=open(p,encoding='utf-8').read()
def cut(a,b,new):
    "replace from a up to (not including) b"
    global t
    assert t.count(a)==1,(t.count(a),a); i=t.index(a); j=t.index(b,i+len(a)); t=t[:i]+new+t[j:]
def sub(a,new):
    global t
    assert t.count(a)==1,(t.count(a),a); t=t.replace(a,new)
sub('''Nothing here is built, and no time was measured. All decisions are the agent's, PROVISIONAL.
''','''Nothing here is built, and no time was measured. All decisions are the agent's, PROVISIONAL.
**Reviewed 2026-12-23** (before the first commit, so the body was corrected in place): an attack round found 10 problems, all
real; section 10 says what changed for each. Order of work and file ownership: `docs/roaring-build-plan-2026-12-23.md`.
''')
sub('''memory, and opening reads two rows. Every read starts and ends by reading one header row. That row carries a random
**stamp** replaced by every write, which is what catches a read that mixed two states, and the log position, which is
what catches a view that is behind.''','''memory, and opening reads two rows. Every read runs inside one database snapshot, so it cannot mix two states, and starts
with one header row: the log position, which catches a view that is behind, and a random **stamp** replaced by every write,
which keys the answer cache.''')
sub('''"runs SELECTs in autocommit"). |
''','''"runs SELECTs in autocommit"). The same schedule at READ COMMITTED on PostgreSQL 16 is also True. |
| P7b | Does one snapshot per read fix P7? | **Yes** (`snap.py`). SQLite in WAL mode with an explicit `BEGIN`: False. PostgreSQL with a `REPEATABLE READ READ ONLY` transaction: False, and the pooled connection is back at READ COMMITTED afterwards. SQLite without WAL: the writer waits for the reader. |
''')
sub('''Scripts: `objbound.py`, `cycle.py`, `small.py` in the session scratchpad `roar/` (not tracked: build step 1 copies them
to `docs/evidence/tk332-finish-probes-2026-12-23/`, or they are lost).''','''Scripts: `objbound.py`, `cycle.py`, `small.py`, `attack-engine/{a,pg}.py`, `reconcile/snap.py` in the session scratchpad
`roar/` (not tracked: build step 1 copies them to `docs/evidence/tk332-finish-probes-2026-12-23/`, or they are lost).''')
cut('The view can still be behind when another','- `catch_up(batch=None)`','''**One writer door per id, checked on every write.** A `BitmapStore` write does not advance a graph index on the same id, and a
sync `Store` serves untokened reads without looking at its lag (READ: `_store.py::Store._fresh_enough`), so a revoke made
here would stay ALLOW there with no bound (RUN: check True at lag 1, in a freshly opened `Store` too). So: under the source
lock, a `BitmapStore` write (and `build_bitmap_view(..., writable=True)`) looks for an `IndexCursor` whose `source_store_id`
is this id and raises `GraphIndexOwnsWrites` if there is one. One indexed probe per write, because a graph `Store` can be opened
at any time. Reads and `catch_up` stay allowed: **with both on one id, the graph `Store` writes and this view follows.**
Runners-up. Judge lag inside `Store` on untokened reads: changes a documented contract for every async user. Advance the graph
index from here: 17 to 58 s per new issue (`tk314`).

The view can still be behind when another front door (a graph `Store` on the same id) wrote. Then:

''')
sub('''- An **untokened read** that sees a lag catches up first, then answers.''','''- An **untokened read** that sees a lag catches up first (on D5's own session, never the caller's), then answers.''')
cut('### D5. One stamp','### D6.','''### D5. Every read runs in one snapshot, on its own short session

**Choice.** A read opens a short session on the caller's engine, starts a snapshot, reads the header (`stamp, generation,
watermark, stall` and the newest log id) in its first statement, judges the lag (D3), evaluates in as many statements as it
takes, and ends the transaction. All statements see one commit point (RUN, P7b), so there is no retry, no second header read
and no lock, and a lookup costs the same under any write rate.

- **PostgreSQL:** `REPEATABLE READ, READ ONLY`, set for that one transaction. A hot standby accepts it (REASONED).
- **SQLite file:** an explicit `BEGIN`. In WAL mode writers are not held up; without WAL a writer waits for the read.
- **SQLite on one shared connection** (in-memory): the caller's session is used as it is. Nothing else can write in between.
- **Not a breach of the isolation rule.** `store/source.py::assert_read_isolation` refuses a pinned snapshot because a catch-up
  under one can skip a committed log row for good (READ). This transaction advances nothing and cannot write, and its lag is
  judged inside the same snapshot. The helper sits beside that function; everything that writes stays at READ COMMITTED. The
  step that builds it also amends the sentence in `CLAUDE.md` ("the only accepted isolation level").
- **The caller's transaction is never ended by a read.** A catch-up owed by a read also runs on a short session. On SQLite, a caller
  that already holds the write lock would block it, so that case raises `LookupNotFresh` ("commit first").
- A session bound to a `Connection` instead of an engine is refused at open on PostgreSQL: a second connection could not see it.
- Cost: a caller already inside a transaction holds two pooled connections during a read. Documented.

`BmStore` gains `stamp`, a random 63-bit number, new on every applied write and rebuild; `epoch` is dropped (P5). It is the
key of D9's cache only. `generation` becomes a random 63-bit number too, drawn at every build and rebuild: as a counter, dropping
and rebuilding the view gave generation 1 again with ordinal 1 naming another object (RUN). `FORMAT_VERSION` becomes 2; an older
view is refused with "rebuild".

**Runners-up.** Read the stamp before and after under READ COMMITTED and retry, with a lock after 3 losses (the first draft):
sound, but one stamp per store makes unrelated writes void a read. At 5 writes a second a 0.5 s lookup loses 92% of its
rounds (REASONED), and overlapping share locks keep a waiting writer out (RUN on PostgreSQL 16). Versioned rows need a garbage
collector. One recursive SQL statement brings a second evaluator.

''')
sub('''commit. A `catch_up` worker takes the `BmStore` lock only. A reader takes at most `BmStore` `FOR SHARE` and then asks
for nothing else, so no cycle of waits exists (REASONED).''','''commit. **`rebuild` and `build_bitmap_view` take both locks in the same order, before the first DELETE, and read the log head after
both.** With the source lock alone, a `catch_up` worker's row written under old ordinals survived the rebuild, and a user
created later could read a document nobody gave them (RUN on PostgreSQL 16). A `catch_up` worker takes the `BmStore` lock only
and finds no row to lock before the first build, so it refuses. Readers take no lock, so no cycle of waits exists (REASONED).''')
sub('''an empty log creates one; otherwise raise and name `build_bitmap_view(session, store_id)`.''','''create one only when the log AND `RelationTuple` are empty for this id, both probed in one statement under the source lock;
otherwise raise and name `build_bitmap_view(session, store_id)`, which reads `RelationTuple`. An adopted store has tuples and no
log (RUN: a view born empty there gives a false ALLOW under `but not`).''')
sub('''(READ). New form, under the source lock: allocate''','''(READ). New form, under both locks of D6: allocate''')
sub('''the object-side order. Memory is one name-to-ordinal map plus one group.''','''the object-side order. Each stream uses `yield_per` (a server-side cursor on PostgreSQL): a plain `execute` there fetches every
row first (RUN: 600,000 rows cost 102 MB before the first one, 0 with `yield_per`). Memory is one name-to-ordinal map, one
batch and one group.''')
sub('''and can never be stale, because the stamp is read first.''','''and cannot be stale: key and value come from one snapshot, stamps never repeat, and an entry is added only after the whole
evaluation ended inside that snapshot. Nothing computed outside a snapshot is ever put in it.''')
sub('''the condition to `ordinal` (an OUTER join under `covers_all`, since an unmentioned
object has no entity row and is allowed).''','''the condition to `ordinal`. Under `covers_all` the join is OUTER and the condition is
`ordinal IS NULL OR NOT (ordinal = ANY(:excluded))`: an unmentioned name has no entity row and is allowed, and without the
`IS NULL` arm it is dropped as soon as the exclusion list is not empty (RUN: `NULL NOT IN` a non-empty list is NULL).''')
sub('''**That statement also requires
`zanzibar_bm_store.generation = :generation`.** Without it,''','''**That statement also requires
`zanzibar_bm_store.generation = :generation`**, outside the `OR`. Without it,''')
sub('''## 4. The nets it joins
''','''**Where exclusions happen.** Only in the "who can" direction (`[user:*] but not blocked`). A forward answer with exclusions needs an
object wildcard feeding a boolean relation, and every backend refuses that (RUN; `tests/test_tk116_oracle_only_setengine.py`).
Tests and sabotages of `excluded` therefore use `lookup_reverse_bitmap`. `covers_all` has one meaning per direction: forward, a star
on the OBJECT side; reverse, a star on the SUBJECT side.

## 4. The nets it joins
''')
# steps
cut('| 1 | View format 2','| 2 | Object-bound','''| 1 | View format 2: random `stamp` and `generation`, bigint, virtual constant, header read, snapshot reads (the helper is built in the build plan's stage S2); keep the probe scripts (M) | `bitmapengine/models.py`, `storage.py` (class renamed `BitmapView`), `evaluator.py`, `engine.py`; `docs/evidence/tk332-finish-probes-2026-12-23/` | `test_bitmap_storage.py`, new `test_bitmap_read_isolation.py` with a hook between any two statements (P7's schedule at every position), both databases | read without the snapshot: P7's false ALLOW. Make `generation` a counter: drop the view rows, rebuild, and a held ordinal names another object. `Integer` columns: an ordinal above 2^31 on PostgreSQL |
''')
sub('''turn into "a plain `SetEngine` is refused" and "an unowned id is refused"); `test_tk122_table_namespace.py` | apply the view after the commit; advance''','''turn into "a plain `SetEngine` is refused" and "an unowned id is refused") | apply the view after the commit (test: a second session reads watermark = log head straight after, `catch_up` disabled; otherwise the next read repairs it and stays green); create the empty view when only the log is empty (an adopted store with a `blocked` tuple); drop the `IndexCursor` probe (graph `Store` and `BitmapStore` on one id, revoke here, untokened check there); drop `yield_per` (test: at most one batch of rows held); advance''')
sub('wire `_BitmapSide` to answer from a set engine, corrupt a `BmObj` row, and require a red run','wire `_BitmapSide` to answer from a set engine, corrupt a `BmObj` row, turn `verify()` OFF, and require the GRID to be red (`verify()` alone would go red and prove nothing about the wiring)')
cut('| two writers; reader against','\n','''| two writers; reader against writer; `catch_up` worker with a lag against a writer, and against a rebuild; graph `Store` and `BitmapStore` on one id, both directions; rebuild under readers; reads on a read-only server session; peak client rows of a build | drop the `BmStore` lock, in the schedule lagging worker against writer (two writers stay serialized by the source lock and would stay green); rebuild skips the `BmStore` lock (the orphan-row schedule of D6); reverse the lock order in `rebuild` ONLY, against a writer (deadlock; reversed everywhere, no cycle forms) |''')
sub('''drop exclusions under a star; drop the generation condition and rebuild between lookup and query; key the cache by fingerprint (P6);''','''through `lookup_reverse_bitmap`: drop exclusions under a star, and drop the `IS NULL` arm; drop the generation condition and rebuild between lookup and query; key the cache by fingerprint (P6) and by a counter (P5); fill the cache from an evaluation outside a snapshot (P7's schedule, then a second call);''')
sub('''Steps 2 and 3 touch separate new files and can run side by side after 1.''','''Steps 2 and 3 can run side by side after 1: step 3 touches only its own new files until step 4 wires it in.''')
sub('| Bitmap side in every `ParityEngine` | yes |','''| Reads while a writer runs | no change expected (D5) | lookup p50 beside one busy writer over 1.5x the quiet p50: find the cause before any claim against DEC-42 |
| Bitmap side in every `ParityEngine` | yes |''')
cut('- **R4.**','\n## 9.','''- **R4.** A read takes a second pooled connection when the caller is inside a transaction. A pool as small as the number of such
  callers can stall. Documented, with the remedy (end the transaction first, or a larger pool).
- **R5.** On SQLite without WAL a long read delays the writer. The docs recommend WAL; the benchmark records the mode.
''')
t=t.rstrip('\n')+'''

## 10. The attack round, and what became of each finding (2026-12-23)

Each was checked again before the change; "RUN" means its probe was repeated for this reconciliation and gave the same result.

| # | finding | checked | outcome |
|---|---|---|---|
| 1 | A `BitmapStore` revoke stays ALLOW in a graph `Store` on the same id | RUN | D3: the write is refused when a graph index reads this id |
| 2 | A view born empty over tuples with no log | RUN | D7: both must be empty |
| 3 | Rebuild and a `catch_up` worker do not exclude each other | RUN, PostgreSQL | D6: rebuild takes both locks |
| 4 | Retry on a store-wide stamp starves long lookups, then writers | RUN (locks); arithmetic redone | D5 redesigned: one snapshot per read |
| 5 | `generation` as a counter repeats | RUN | D5: random |
| 6 | Five sabotages would prove nothing | READ, REASONED | section 5: moved or given a schedule |
| 7 | The cache could keep a torn answer | REASONED | D9: filled only from inside a snapshot |
| 8 | NULL ordinal under `covers_all` with exclusions | RUN | D12 |
| 9 | A read could commit or drop the caller's statements | READ | D5: reads use their own session |
| 10 | The streaming build is not streaming on psycopg2 | RUN | D7: `yield_per` |
'''
t=re.sub(r'\n{3,}','\n\n',t); open(p,'w',encoding='utf-8').write(t)
