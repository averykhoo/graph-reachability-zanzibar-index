import re
p='docs/tk335-roaring-index-plan-2026-12-23.md'; t=open(p,encoding='utf-8').read()
def cut(a,b,new):
    global t
    assert t.count(a)==1,(t.count(a),a); i=t.index(a); j=t.index(b,i+len(a)); t=t[:i]+new+t[j:]
def sub(a,new):
    global t
    assert t.count(a)==1,(t.count(a),a); t=t.replace(a,new)
sub('''No timing was taken as evidence. Owner words: `DEC-43` amendments 12d, 12e, 13a and `DEC-42`.
''','''No timing was taken as evidence. Owner words: `DEC-43` amendments 12d, 12e, 13a and `DEC-42`.
**Reviewed 2026-12-23** (before the first commit, so the body was corrected in place): an attack round found 14 problems, all real,
though one named a remedy that does not exist; § 9 lists each. Order of work: `docs/roaring-build-plan-2026-12-23.md`.
''')
cut('6. READ: object wildcards are refused','7. READ: node ids','''6. READ, RUN: object wildcards feeding a boolean relation are refused by BOTH backends (since TK-320;
   `tests/test_tk116_oracle_only_setengine.py`), so a FORWARD lookup never has exclusions on any accepted schema. "Who can" lookups do:
   `[user:*] but not blocked`.
''')
sub('src/zanzibar/store/cascade_mark.py','src/zanzibar/graphindex/cascade_mark.py')
sub('''| D3 | Delete, do not patch |''','''| D3 | Delete, do not patch (**open until M2**, § 3.7) |''')
sub('''  `token` (random per claim), `claimed_at`, `covers_all`, `payload` (portable roaring bytes; NULL means claimed, not ready).''','''  `token` (random per claim), `claimed_at`, `covers_all`, `payload` (portable roaring bytes; NULL means claimed, not ready),
  `unmapped` (JSON list of names the resolver did not know).''')
sub('''# BitmapLookup: ids (portable bytes; .bitmap() decodes), covers_all, excluded, unmapped, cached
```
''','''# BitmapLookup: ids (portable bytes; .bitmap() decodes), covers_all, excluded, unmapped, cached
Store.lookup_reverse_bitmap("can_view", "ticket:T-1", subject_type="user", ids=...)   # "who can"; never cached
```
''')
cut('- `covers_all`: a star on','- Refused: an id outside','''- `covers_all`: every object of the type, including ones the index has never seen; the caller reads it as "all rows minus
  `excluded`". **Only one marker variant counts per direction: `all` for `lookup_bitmap`, `any` for `lookup_reverse_bitmap`.** The other
  variant is a by-product with no claim (READ: `wildcard.py::LookupResult`) and is ignored. RUN: with `member: [user, group:*#member]`,
  alice in `g1` only gets the marker `(group, member, any)` while `check` on `g2` is False; reading it as "all" is a wrong ALLOW.
- `excluded`: only `lookup_reverse_bitmap` can fill it (fact 6). An excluded name without an id raises, on both backends.
- `unmapped`: names the resolver did not return. They are cached WITH the payload, and a hit resolves just that list again and adds any
  id found. That is sound: a name on the list is part of the answer, so the drop rule covers it like any other. Without this, one deleted
  ticket with leftover tuples would switch the cache off for everyone who can see it. Over 10,000 names: returned uncached.
''')
cut('- `SetEngine.lookup_bitmap` has','### 3.3','''- `SetEngine` gets both calls in the same shape, computed live and never cached, so the backends can be compared.

''')
sub('''the old outbox rows''','''the old outbox rows''') if False else None
cut('**Older writers.**','### 3.4','''**Older writers.** `advance_index` finishes by setting `applied_log_id` on the shape rows to the new cursor. If, on entry, a shape row
does not equal the cursor, someone moved the index without dropping: it deletes that shape's cached rows before going on. Setting the
value without the entry check would hide the gap, so that is a sabotage (S7).

- **A reader compares database values only, in one statement:** the hit read joins payload, shape row and `IndexCursor`, requires
  `shape.applied_log_id = cursor.applied_log_id`, and returns the cursor and the stall columns for the freshness test. `Store.cursor` is
  never used here: it is an ORM copy nothing refreshes (RUN: after another instance wrote, it said 2 while the database said 3). With
  it, instances would delete each other's rows after every write, and could serve a revoked bitmap.
- On a mismatch the read is a miss. Its claim (T1, holding `FOR SHARE`) reads the cursor from the database, locks the shape row, deletes
  the shape's rows and sets the value.
- Below `Store` (the cache module driven directly, as in `tests/parity.py`) there is no cursor, so the caller passes `cursor=None` and the
  check is off. `Store` always passes one; a missing cursor row is then a miss, not a pass.

Runner-up: a release note saying "upgrade all writers first". A mechanical refusal is worth one small UPDATE.

''')
cut('Before anything: `lookup_bitmap` requires','1. **T1, claim.**','''**T1 and T2 run on their own short session on the same engine; the caller's session only runs the hit read and is never committed.**
`source.py::_require_clean_session` would not protect the caller: a row already flushed or executed is invisible to it, and T1's commit
made one public (RUN). The own session also carries no paranoia guard, which would scan every residue of the store on each of the two
commits (RUN: 0.17 s per commit at 20,000 residues at the `residue` tier); T1 and T2 write only the two cache tables. Where no second
connection exists (in-memory SQLite, a session bound to a `Connection`): compute live, cache nothing.

''')
sub('''REASONED, not run: this needs the server, so it is step 5's test. Neither step waits for a writer, which matters because a write can
hold the store lock for many seconds, against a 0.5 s target.''','''REASONED, not run: this needs the server, so it is step 5's test. Neither step waits for a writer, which matters because a write can
hold the store lock for many seconds, against a 0.5 s target.

**What the `token` is for.** Two sessions never need it: a deleted claim is simply gone. Three do: R1 claims and computes; W revokes, deletes
the claim, commits; R2 claims the same key; R1 publishes its old answer into R2's row unless the token is compared. The same holds
when R2 replaced R1's aged claim.''')
cut('**SQLite.** T1 and','### 3.5','''**SQLite.** T1 and T2's publish take the write lock, but **not** through `core.py::take_row_write_lock`, which waits (RUN: 40.1 s behind an
open writer). A sibling in `core.py`, `try_row_write_lock`, asks once with `busy_timeout` 0 on that connection, restores the old value
in a `finally` (the connection goes back to the pool), and reports busy, which means return uncached. On PostgreSQL the same
function is the `SKIP LOCKED` select, so the dialect branch stays in one place. With one writer at a time the two cases above apply.

''')
sub('''the JSON and applies the same test as `WildcardIndex._collect_residue_memberships`. One statement''','''the JSON and applies the same test as `WildcardIndex._collect_residue_memberships`. That test compares ids, so arm (b) also selects S's own
node id, as a scalar subquery: fetched in an earlier statement, S could be "no node" while a later one blocks it by id, and a star would
then let it through. Of the variants only `all` becomes `covers_all`. One statement''')
sub('''`roaringbitmap` and test containment.''','''`roaringbitmap` and test containment.''')
cut('READ, RUN: a new issue gives','## 4. Part 2','''READ, RUN: a new issue gives a new object to each person who can see it, so each such person's `ticket#can_view` bitmap is dropped.
In the small open world one new issue flipped 40 of 40 users; in the team profile, 3 for an ordinary project and 30 of 30 for a public one.

**And nobody can refill while a write runs.** T1 skips when the store row is locked, and on this backend a write holds it for 17 to 58 s per
new issue (READ, `docs/tk314-scale-results-2026-12-06.md`, 1,000 users). So in an open tenant with writes back to back the hit rate goes to
about zero (REASONED), and every read is a live lookup: 0.03 to 0.54 s median at the sizes that build. Answers stay right.

**So D3 is decided by M2 before the fill is built, not after.** For open tenants the runner-up is the likely winner: keep the payload, let the
two hooks write the changed object's name beside it, and recheck only those names on read. An old row then stays usable during and
after a write. Both hooks already know the object, so the hooks and their tests are the same work either way. M1 and M2 need no cache table:
M1 times `lookup` as it is, M2 counts what the hooks' rule would drop, so both can run first.

''')
# steps
cut('1. **Bitmap API, no cache (TK-318).**','2. **Tables and hooks.**','''1. **Bitmap API, no cache (TK-318).** Files: `store/_store.py`, `graphindex/wildcard.py` (new read function only), `setengine/engine.py`,
   `src/zanzibar/__init__.py`; the types and the SQL helper come from the build plan's stage S1. Tests: new `tests/test_tk318_lookup_bitmap.py`: both
   calls equal `lookup()` / `lookup_reverse()` mapped through the ids, on the matrix schemas, both backends, against the oracle grid; id refusals; `unmapped`;
   the `[group:*#member]` world of § 3.2. **S1:** drop `excluded` in `lookup_reverse_bitmap`, each backend; red on `[user:*] but not blocked`
   (the forward call has no case that could turn red, fact 6; its conversion gets one hand-built result). **S2:** skip `neg` in the new
   read; red. **S2b:** let either marker variant set `covers_all`; red.
''')
sub('''after each write every surviving row must equal the oracle's answer. **S3:** remove the residue hook. **S4:** treat `*` as an ordinary name. **S5:**
   skip the drop in `rebuild_index`. **S6:**''','''after each write every surviving row must equal the oracle's answer. **S3:** remove the residue hook. **S4:** treat `*` as an ordinary name. **S5:**
   skip the drop in `rebuild_index`. The random walk stays green there, since rebuilding a healthy index changes no answer (RUN), so S5
   has two tests of its own: an async store with a pending revoke, and an index with one edge deleted by hand, cursor unchanged; plant a ready
   row from the wrong index, rebuild, and the row must be gone. **S6:**''')
sub('''hit, miss, dead claim, unmapped not
   cached, usersets not cached, stalled index refuses although a ready row exists, `at_least`, an unclean session refused. **S7:**''','''hit, miss, dead claim, usersets
   not cached, stalled index refuses although a ready row exists, `at_least`; an unmapped name gains an id and appears with no write; a flushed app
   row, a miss, then a rollback: the row is gone; SQLite writer holding the lock: a miss returns within about 1 s; two instances with
   `expire_on_commit=False`: a write by A costs B only the affected subjects. **S7:**''')
sub('''serves a stale ALLOW. **S8:**''','''serves a stale ALLOW. **S7b:** compare `Store.cursor` instead of the database value; the two-instance test goes red. **S8:**''')
sub('''Every op of the ParityEngine fills the cache for its grid subjects,
   so each later op checks invalidation. S3 again, here; red.''','''Every op of the ParityEngine plants the cache rows of a bounded sample of its
   grid subjects inside the op's own transaction, so each later op checks invalidation without two guarded commits per fill. It drives the cache module
   directly: the graph side there has no `Store` and no cursor. A `Store`-level version goes through `ConnectedBackend` in the matrix. Record the suite time before
   and after. S3 again, here; red.''')
sub('''Two sessions, stopped at
   each point of § 3.4:''','''Two sessions, stopped at
   each point of § 3.4, and the three-session schedule of its token paragraph (S9's test, also with an aged claim):''')
cut('6. **SQL helper.**','7. **Records.**','''6. **SQL helper against this backend.** Files: `tests/test_tk318_bitmap_sql.py` (the helper is stage S1's). Same rows as `check` one by one,
   `covers_all` and `excluded` included, both directions. **S11:** ignore `covers_all`. The extension leg is opt-in, and a hard error when required and absent.
''')
cut('8. **Measure M1 and M2**','9. **TK-345','''8. **Measure M1 and M2** in `benchmarks/`: **before step 3**, which they decide (§ 3.7).
''')
sub('''| M1 | Cold fill of `ticket#can_view` for the widest and the median user, at the largest worlds that build |''','''| M1 | Cold fill of `ticket#can_view` for the widest and the median user, at the largest worlds that build, with `paranoia` off AND at `residue` |''')
sub('''| M2 | Rows dropped per write kind, and the hit rate over a mixed read and write trace | Hit rate under 50% with M1 over 0.1 s: replace delete by "keep payload, recheck changed objects" |''','''| M2 | Rows dropped per write kind, and the hit rate of one writer beside several readers, at writer busy shares of 1%, 10% and 50% | Hit rate under 50% at the 10% share, with M1 over 0.1 s: build "keep payload, recheck changed objects" instead of delete |''')
sub('''| M3 | Statements and time the hooks add to a write with every user cached |''','''| M3 | Statements and time the hooks add to a write with every user cached; stored bytes and dead rows |''')
sub('''- Pre-filling after a write, and eviction. Rows are small; a manual "clear the cache for this store" function is enough for v1.''','''- Pre-filling after a write. **Eviction is in, and simple:** a claim first deletes the oldest rows above a cap per store (10,000, PROVISIONAL, a
  `Store` argument), because one row can reach 125 KB (1,000,000 tickets), rows for any name can be created by reads, and an open tenant rewrites them.
  A subject with no node and an empty answer gets no row. Deleting a row is always safe.''')
t=t.rstrip('\n')+'''
- **Reconciliation (2026-12-23).** `attack-index/{p,q,r}.py` in the session scratchpad `roar/` were run again with the same results; they are the RUN labels
  dated to the review above. Timings there are single samples on a shared machine: orders of magnitude, not evidence for M1.

## 9. The attack round, and what became of each finding (2026-12-23)

| # | finding | checked | outcome |
|---|---|---|---|
| 1 | Which cursor value the older-writer check compares | RUN | § 3.3: database values, one statement |
| 2 | S9 stays green with two sessions | REASONED | § 3.4 names the three-session schedule; step 5 |
| 3 | S5 stays green | RUN | step 2: two tests of its own |
| 4 | S1 stays green | RUN | Right. But the proposed remedy, a set-engine-only schema (`_OWC_BOOL_SHAPES`), no longer exists: the set engine refuses it too, and `tests/test_lookup_oracle.py` now pins that refusal. S1 moved to the new `lookup_reverse_bitmap` |
| 5 | The read commits the caller's transaction | RUN | § 3.4: own session |
| 6 | No fill while a write runs, and the commit drops everyone | READ, REASONED | § 3.7: M2 runs first and picks D3 |
| 7 | Two guarded commits per fill | RUN | § 3.4: no guard on that session; M1 at both tiers |
| 8 | SQLite waits 40 s | RUN | § 3.4: `try_row_write_lock` |
| 9 | One unmapped name disables caching | REASONED | § 3.2: the list is cached and resolved again |
| 10 | Marker variant `any` read as "all" | RUN | § 3.2, S2b |
| 11 | The subject's node id outside the statement | READ, REASONED | § 3.5 |
| 12 | The parity engine has no cursor | READ | § 3.3, step 4 |
| 13 | Unbounded growth | REASONED | § 7: a cap |
| 14 | Wrong path in D4 | READ | fixed |
'''
open(p,'w',encoding='utf-8').write(t)
