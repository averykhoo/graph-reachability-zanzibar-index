"""inst.py WORLD [KINDS]: counts, per write, on the seam prototype (private, reads only the prototype; SQLite copy in this folder).
What one write evaluates twice, reads twice, and how many objects share one change."""
import sys, os, json
from collections import Counter, defaultdict
from pathlib import Path
D = Path('/tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25'); sys.path.insert(0, str(D))
import bench
bench.H = Path(__file__).resolve().parent
world = sys.argv[1]; only = sys.argv[2].split(',') if len(sys.argv) > 2 else None
w = bench.World('fast', world, 'sqlite'); seam, glue = w.seam, w.glue; import step3
DP = glue.DP; C = Counter(); ev = Counter(); evn = Counter(); pairs_read = Counter(); jobs_all = []; flips = []; mem = Counter(); cr = Counter()
def wrap(cls, name, f):
    real = getattr(cls, name); setattr(cls, name, lambda self, *a, **k: f(real, self, *a, **k))
def rec(real, self, t, rel, n, *a):
    ev[t, rel, n] += 1; C['eval_everyone'] += 1; return real(self, t, rel, n, *a)
def recs(real, self, t, rel, n, subjects, *a):
    ev[t, rel, n] += 1; C['eval_named'] += 1
    for s in subjects: evn[(t, rel, n), s] += 1
    return real(self, t, rel, n, subjects, *a)
wrap(DP, '_reconcile', rec); wrap(DP, '_reconcile_subjects', recs)
for name in ('into', 'out', 'rect'):
    def rd(real, self, *a, name=name, **k):
        rows = real(self, *a, **k); C['db_read_calls'] += 1; C['db_rows_' + name] += len(rows)
        for r in rows: pairs_read[r[0], r[1]] += 1
        return rows
    wrap(seam.Rows, name, rd)
def member(real, self, t, r, n, s): mem[t, r, n, s] += 1; return real(self, t, r, n, s)
wrap(glue.Lean, 'member', member)
def crow(real, self, objs, subs):
    rows = real(self, objs, subs); C['closure_rows_calls'] += 1; C['closure_rows_returned'] += len(rows)
    for o in objs: cr[o, None if subs is None else frozenset(subs)] += 1
    return rows
wrap(glue.RI, '_closure_rows', crow)
fin = step3.finish
def finish(proc, jobs, how):
    jobs_all.append([(k, tuple(sorted(es))) for k, es, _ in jobs]); return fin(proc, jobs, how)
step3.finish = finish
send = seam.Overlay.send
def snd(self, last=False):
    C['rows_dirty'] += len(self.dirty); C['rows_net'] += sum(1 for r in self.dirty.values() if (r.d, r.n, r.v) != (r.d0, r.n0, r.v0)); flips.extend((f.subject_node_id, f.object_node_id, f.action) for f in self.flips[self.sent:]); return send(self, last)
seam.Overlay.send = snd
for kind, ops in bench.writes(world).items():
    if only and kind not in only: continue
    for step, todo in (('do', ops), ('undo', bench.back(ops))):
        for x in (C, ev, evn, pairs_read, mem, cr): x.clear()
        jobs_all.clear(); flips.clear(); w.count = 0; seam.STAT.clear(); w.write(todo)
        fp = Counter((a, b) for a, b, _ in flips); js = [j for b in jobs_all for j in b]
        changes = Counter(es for _, es in js); bykind = Counter((k[0], k[1], es) for k, es in js)
        # the same change by relation: how many objects carry an identical named change
        top = sorted(changes.values(), reverse=True)[:5]
        by_o = defaultdict(set)
        for a, b, _ in flips: by_o[b].add(a)
        aud = Counter(frozenset(v) for v in by_o.values())
        out = dict(world=world, closure_objects=len(by_o), closure_distinct_subject_sets=len(aud), closure_largest_sets=sorted((len(k) for k in aud), reverse=True)[:4], kind=kind, step=step, statements=w.count,
                   keys_evaluated=len(ev), evaluations=sum(ev.values()), keys_twice=sum(1 for v in ev.values() if v > 1),
                   named_answers=sum(evn.values()), named_answers_distinct=len(evn),
                   operand_answers=sum(mem.values()), operand_answers_distinct=len(mem),
                   closure_asks=sum(cr.values()), closure_asks_distinct=len(cr),
                   db_rows=sum(pairs_read.values()), db_rows_distinct=len(pairs_read), rows_dirty=C['rows_dirty'], rows_net=C['rows_net'],
                   flips=len(flips), flips_pairs=len(fp), flips_that_cancel=sum(1 for v in fp.values() if v > 1),
                   batches=len(jobs_all), objects_changed=len(js), derived_pairs=sum(len(es) for _, es in js), distinct_changes=len(changes), largest_groups=top,
                   distinct_changes_per_relation=len(bykind), relations=len({(k[0], k[1]) for k, _ in js}), stat={k: v for k, v in seam.STAT.items()})
        print(json.dumps(out)); sys.stdout.flush()
w.close()
