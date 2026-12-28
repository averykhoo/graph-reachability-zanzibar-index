# TRIAL of the memory cut: the cascade reads the outbox back as plain tuples, a bounded chunk at a time, maps each
# chunk to keys, and keeps ONE shared object per distinct scope. Patched in from outside; import before the write.
from collections import namedtuple
from sqlalchemy import text
from zanzibar.graphindex import overlay as O, processor as P
import os
CHUNK=int(os.environ.get('T383_CHUNK',5000))
SAB=os.environ.get('T383_SAB','')
Row=namedtuple('Row','id action subject_node_id object_node_id subject_predicate subject_type subject_name object_predicate object_type object_name')
class Rows:
    def __init__(self,m,after,mem): self.m,self.after,self.mem=m,after,mem
def hear(self):
    after=None
    if self.unheard_rows:
        after=self.heard_id
        with self.ours():
            self.heard_id=max(after or 0, self.session.connection().execute(text('select coalesce(max(id),0) from zanzibar_delta_outbox where store_id=:s'),{'s':self.store_id}).scalar())
        self.unheard_rows=False
    new=self.flips[self.heard:]
    self.know(i for s,o,_ in new for i in (s,o))
    mem=[self._flip(*f) for f in new]
    self.heard=len(self.flips)
    return Rows(self,after,mem)
HEAR0=O.Overlay.hear
O.Overlay.hear=hear
md0=P.DeltaProcessor._map_deltas_to_keys
def md(self,rows):
    if not isinstance(rows,Rows): return md0(self,rows)
    keys={}; shared={}
    def merge(got):
        for k,s in got.items():
            if s is None: keys[k]=None; continue
            have=keys.get(k,frozenset())
            if have is None: continue
            u=frozenset(s if SAB=='nounion' else have|s); keys[k]=shared.setdefault(u,u)
    m=rows.m
    if rows.after is not None:
        at,hi=rows.after,m.heard_id
        while True:
            with m.ours():
                got=[Row(*r) for r in m.session.connection().execute(text(
                    f"select {','.join(Row._fields)} from zanzibar_delta_outbox where store_id=:s and id>:a and id<=:h order by id limit {CHUNK}"),
                    {'s':m.store_id,'a':at,'h':hi})]
            if not got: break
            at=got[-1].id; merge(md0(self,got))
            m.breathe()
    for i in range(0,len(rows.mem),CHUNK): merge(md0(self,rows.mem[i:i+CHUNK]))
    return {k:(None if s is None else set(s)) if len(keys)<200 else s for k,s in keys.items()}
P.DeltaProcessor._map_deltas_to_keys=md
