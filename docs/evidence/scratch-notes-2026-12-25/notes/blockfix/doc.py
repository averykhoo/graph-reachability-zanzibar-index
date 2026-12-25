p='/tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/tk349-fastest-glue-plan-2026-12-25.md'; s=open(p).read()
def sub(a,b):
    global s; assert s.count(a)==1,(s.count(a),a); s=s.replace(a,b)
sub('''**Section 13**, with the order to build it in.
''','''**Section 13**, with the order to build it in.
> **2026-12-25, correction to section 13: a third check found a stale ALLOW, committed, at the default bound,** in every prototype since the buffer bound (section 11), when edges and cascade are separate calls, as `Store` sends them. Repaired, with two smaller faults found on the way: **section 13, "Correction"**.
''')
sub('''### Verdict

**B lives, with a thin margin.**''','''### Correction (2026-12-25, after an independent check of this section)

Everything here is **RUN** by this note unless marked. "Before" is the prototype as committed at `da09b01`. The verdict stands (B lives, thinly); the statement that the answers are right did not hold for one way of calling, and the checks of sections 10 to 13 had not used it.

**1. The fault: a stale ALLOW.** A caller may add or remove its edges first and then call `run_cascade(watermark)`. `Store` does (`src/zanzibar/store/apply.py::advance_index`), and so do the test worlds.
When such a cascade flipped more than four times the bound (200,000 pairs at the default), the flips it had already sent were dropped from memory **and not read back** in later rounds. Relations further down kept their old answers. `glue.write`, one call for everything, was right.

| world | before | now |
|---|---|---|
| **default bound**, ONE tuple removed: a group of 900 people out of a group granted on 500 documents (fan-out limit off to build it) | 421,200 of 450,000 pairs of `see` left | 0, on SQLite and PostgreSQL |
| bound 100, one person leaves 3,000 documents | 2,600 left; after the join 2,600 missing | 0; 0 |
| the real `Store` with the prototype installed, bound 20, one person leaves 300 documents | `Store.check` said yes for 260 | 0 |

- **Repair:** `seam.py::Since`. Asked for everything above an outbox id, the seam now gives the earlier calls' rows and the spilt rows, both read from the outbox in stretches, and then the blocks still in memory. The same large removal takes 22 s of CPU now against 59 with the rule broken, since rows read back come as blocks (on PostgreSQL 45 against 52, the client alone).
- **Why it was missed:** every fuzz run and, by `runs.txt`, every run of the repo's tests used the one-call form (`GLUE_WHOLE=1`). **The repo's own tests do not see it either:** 109 tests of `Store`, parity, hypothesis and the matrix, sent the public way at a bound of 5, pass with the fault and without it. Their worlds are too small to spill.

**2. The same question asked elsewhere** (an older watermark, several cascades in one transaction: the check had left these open). `routes.py` names five ways to send a write; all three generators now draw one for each write. That found two more faults, both repaired:
- *Edges after a cascade inside ONE open call* used the stored grants the first cascade had kept: 3 stale ALLOW in the fuzz. No public caller opens such a call (REASONED from `advance_index`); a batching caller could. `seam.py::Overlay.edges` now drops them.
- *A person whose last edge goes while a data cycle is being cleared* stopped a legal write with an `AttributeError`, in the one-call form too. Not a wrong answer: the write was refused. `glue.py::cycle` now starts that cycle again for everyone.

**3. Many different edges in one write** sent statements in proportion to the edges. Small rectangles are now read as one that covers them (at most 1,024 pairs, fewer at a small bound), lone pairs are deleted by key in one batch, and SQLite's new nodes are inserted in one batch.

| bans of N people on N documents, one write; undo | before | now |
|---|---|---|
| N = 400, documents granted to a group: statements | 1,218; 820 | 22; 40 |
| CPU ms, SQLite, the check's script | 89; 140 | 87; 87 |
| N = 400, documents open to everyone: statements | 2,023; 1,227 | 75; 48 |
| CPU ms | 176; 232 | 140; 133 |

On PostgreSQL a batch by key is still one round trip a row inside the driver (REASONED), so its count of statements flatters it there. `limits.py batch` holds the case on both databases.

**4. The base.** The prototype was only ever run on `c1128f0`. On this branch's own `src/`, which has step 3a since, clearing a data cycle for everyone reached 3a's own SQL and stopped with an error. One line in `glue.py::reads` closes that; both versions of `src/` now pass the fuzz.

**Speed, measured again.** Nothing got slower beyond noise.
- **The kill line, widest join at 1,000 issues on SQLite** (rule written down first: 8 alternating pairs of processes, 5 repeats, the median of the 8, no second run): **140 ms; undo 133**, against 131; 135 before the repair. Under 150.
  **These are scaled figures. Unscaled, on a machine at a load of about 9, the write's median was 165, and the check measured 163 to 206.** So the limit is met only on the plan's scale, and B's claim is "1.8 times as fast as before", not "safely under 150".
- The 9 ms more on the write are noise: the number of Python calls, which does not depend on load, went from 429,578 to 429,658. Over all writes at 300 issues and Confluence it moved between -1.5% and +3.1%.
- All nine writes, 3 alternating rounds of 3, CPU ms, write; undo. Median ratio after to before: 1.02 on SQLite, 1.00 on PostgreSQL.

| write | SQLite before | SQLite now | statements | PostgreSQL before | PostgreSQL now | statements |
|---|---|---|---|---|---|---|
@@TABLE@@

- `limits.py` holds the same most-pairs figures as before the repair, on SQLite.

**Answers, on the repaired code.** 0 wrong in 1.95 million oracle facts and 7.2 million facts of two other evaluators, over about 900 random schemas; rows equal to shipped code's after each of 5,281 states.
Of the oracle facts 357,000 are on PostgreSQL, 399,000 by reference and 283,000 with object wildcards. The one failure in these runs was the refused write of item 2, and most of them ran just before that repair; 2.7 million facts of the second evaluator ran after it, on both databases and by reference.
Digests of all rows and of the outbox equal `da09b01`'s after all 18 states (300 issues and Confluence, SQLite).

**Sabotage** (new switches; `witness.py`, `limits.py`): `spiltlost`, spilt flips not read back: 42 stale ALLOW of 60 through the real `Store`, 421,200 pairs at the default bound. `oldmemo`: 2 stale ALLOW. `midway`: the write is refused.
In the fuzz `fuzz.py` sees neither `spiltlost` nor `oldmemo` (3 objects a type); `fuzz2.py` sees them rarely (1 and 3 cases); **`fuzz3.py`, the check's own generator, now tracked here, sees them in 10 and 5 of about 50 schemas.** It is the one to make permanent.

**What this adds to the build order below.** Step 3 owes: the answer to "what flipped since" for BOTH kinds of cursor; the five routes as a permanent dimension of the fuzz, with worlds big enough to spill and a small bound; the `Store` world and the 900 by 500 world as tests; and the rule that an edge drops what a cascade of the same call kept.
Better still, let `advance_index` send edges and cascade as one call, but keep the separate form right, since it is public.
**Lean:** the model hands every round all rows above its cursor (`frontierRows`); the fault was code that did less. No definition changes (REASONED). The note owed at that anchor should say that the rows may come from the outbox or from memory, and that together they must be all of them.

**Two writers on PostgreSQL**, each write by a random one of the five routes: 275 calls, no error, rows equal to a fresh store, at bounds of 50,000 and 5; without the lock it fails, as it must.

**Still not done:** rows at 1,000 issues were not compared again; by reference was not timed; `limits.py pages` was not run again; a call refused half way through a wide edge, whose caller then commits, is still not refused (section 11).

### Verdict

**B lives, with a thin margin.**''')
sub("### Are the answers right?\n\n**0 wrong in 2,336,480","### Are the answers right?\n\n> Corrected above: these runs all sent a write as one call. Sent as `Store` sends it, large writes gave stale ALLOWs.\n\n**0 wrong in 2,336,480")
sub('`witness.py` has 16 worlds, all green as built','`witness.py` has 16 worlds (24 since the correction above), all green as built')
import subprocess
rows=[l for l in subprocess.run(['/tmp/claude-0/s/625499367457/scratchpad/v313/bin/python','/tmp/claude-0/s/625499367457/scratchpad/notes/blockfix/show.py'],capture_output=True,text=True).stdout.splitlines() if l.startswith('|')]
N=dict(new_issue='new issue',level='security level',widest='widest join',narrow='narrow join',site_join='site join',restrict='restrict a page',new_page='new page',move_page='page moved'); H={'300i':'**300 issues:** ','1000i':'**1,000 issues:** ','conf':'**Confluence:** '}; last=None; out=[]
for l in rows:
    w,k=l.split('|')[1].split(); out.append('| '+(H[w] if w!=last else '')+N[k]+' |'+l.split('|',2)[2]); last=w
sub('@@TABLE@@','\n'.join(out)); open(p,'w').write(s)
