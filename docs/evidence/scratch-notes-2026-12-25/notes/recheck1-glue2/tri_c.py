import sys, collections, tri
from zanzibar.graphindex import processor as P
C=collections.Counter(); D=P.DeltaProcessor; real=D._reconcile_subjects; full=D._reconcile; inn=[0]
def rs(self,t,r,o,subs):
    if type(self) is not D: return real(self,t,r,o,subs)
    g=[s for s in subs if self._node(*s) is None]
    dead=bool(g) and self._residue_records_dead_id(t,r,o)
    C['named']+=1; C['named>1']+=len(subs)>1
    C['gone_userset']+=any(s[0]!='...' for s in g); C['gone_bare']+=any(s[0]=='...' for s in g)
    C['gone_userset_dead']+=dead and any(s[0]!='...' for s in g); C['gone_dead']+=dead
    if len(self._residue_now(t,r,o)) if False else False: pass
    return real(self,t,r,o,subs)
D._reconcile_subjects=rs
m=P._SetContext._member
def mem(self,ops,s):
    C['member']+=1; C['member_many_starred']+=len(ops.starred)>1
    if len(ops.starred)>1 and len({n for _,n in ops.starred})>1: C['member_pairs_differ']+=1
    return m(self,ops,s)
P._SetContext._member=mem
st=collections.Counter(); lo,hi=int(sys.argv[1]),int(sys.argv[2]); bad=0
for a in range(lo,hi,10):
    eng=tri._memory_engine(None); bad+=tri.go(a,min(hi,a+10),eng,st); eng.dispose()
print('TRI',lo,hi,'BAD',bad,dict(st),'\nPREMISES',dict(C),flush=True)
