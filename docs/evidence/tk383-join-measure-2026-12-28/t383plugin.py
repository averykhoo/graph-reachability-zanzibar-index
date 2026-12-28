# pytest plugin: run the repo's tests with the depth-level solve (prototype) in place of the shipped one
import collections, os
from collections import deque
from zanzibar.graphindex import processor as P, blocks as B
P_=P.DeltaProcessor
C=collections.Counter()
import os
MODE=os.environ.get('T383_SCOPE','named')
def _scope(s):
    if MODE=='all': return None
    if MODE=='bare' and s is not None and any(x[0]!='...' for x in s): return None
    return s
park0=P_._park_scc_keys
def park(self,keys,parked,settled):
    st=self.__dict__.setdefault('_t383_scope',{})
    for k,s in keys.items():
        if self.compiled.plans[(k[0],k[1])].scc is not None:
            self._schedule(st,k,s)
    return park0(self,keys,parked,settled)
changed={}
w0=B._write
def wr(proc,m,changes):
    def rec(c):
        t,rel,name=c.key
        obj=m.find(((rel,t,name,''),)).get((rel,t,name,''))
        r=None if obj is None else m.record(obj.id)
        return (frozenset(),frozenset(),frozenset()) if r is None else (r.stars,frozenset(r.neg),frozenset(r.upos))
    before={c.key:rec(c) for c in changes}
    out=w0(proc,m,changes)
    for c in changes:
        if c.add or c.remove or c.add_gone or rec(c)!=before[c.key]: changed[c.key]=c.whole
    return out
B._write=wr
def solve(self,sid,scheduled):
    scopes=self.__dict__.pop('_t383_scope',{})
    waiting={k:scopes.get(k) for k in scheduled}
    known={}; read=set()
    with self.idx._write_call() as m, self._stored_cache_scope():
        while waiting:
            found={}; queue=deque(sorted(waiting))
            while queue:
                k=queue.popleft()
                if k not in found:
                    if k not in read:
                        level=[i for i in (k,*queue) if i not in read]
                        self._read_structure(self._overlay(),level); read.update(level)
                    found[k]=self._scc_inputs(k,sid)
                    queue.extend(i for i in found[k] if i not in known)
            known.update(found)
            self._reach_dependents(m,sorted(found))
            depth={}; levels=collections.defaultdict(list)
            for part,cyc in self._scc_parts(found):
                d=1+max((depth[i] for k in part for i in found[k] if i in depth and i not in part),default=-1)
                for k in part: depth[k]=d
                levels[d].append((part,cyc))
            for d in sorted(levels):
                batch={}
                for part,cyc in levels[d]:
                    if waiting.keys().isdisjoint(part): continue
                    if cyc:
                        C['cycles']+=1
                        for k in part: waiting.pop(k,None)
                        readers={k:self._scc_dependents(k,sid) for k in part}
                        self._solve_cycle(sid,part,readers)
                        for k,rs in readers.items():
                            for r in rs:
                                if r not in part: self._schedule(waiting,r,None)
                    else:
                        batch[part[0]]=_scope(waiting.pop(part[0]))
                if batch:
                    m.breathe(); C['levels']+=1; C['keys']+=len(batch)
                    changed.clear(); self._evaluate_stratum(batch)
                    for k in sorted(changed) if os.environ.get('T383_SAB')!='nopass' else ():
                        for r in self._scc_dependents(k,sid): self._schedule(waiting,r,None if changed[k] else batch[k])

for _n in ('reconcile','reconcile_subjects'):
    def _mk(f):
        def g(self,t,r,n,*a):
            out=f(self,t,r,n,*a)
            if out: changed[(t,r,n)]=a==()
            return out
        return g
    setattr(P_,_n,_mk(getattr(P_,_n)))
OLD_SOLVE, OLD_PARK = P_._solve_scc, park0
P_._solve_scc=solve; P_._park_scc_keys=park
def pytest_sessionfinish(session):
    print('\nt383 plugin: depth-level solve used:',dict(C))
