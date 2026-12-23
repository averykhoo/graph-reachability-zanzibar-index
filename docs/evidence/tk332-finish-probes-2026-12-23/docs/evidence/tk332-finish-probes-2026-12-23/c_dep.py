"""Is a bare subject's cached answer for (object type, relation) dropped by the exact-key rule?
Random writes on a boolean + star + TTU + chained schema; before each write every (subject, t, r) answer is
snapshotted; after it, compare changed answers with what each rule would drop."""
import sys, random, json, warnings
warnings.simplefilter('ignore')
sys.path.insert(0,'/tmp/claude-0/s/625499367457/scratchpad/wtroar/src')
from sqlmodel import SQLModel, Session, create_engine
from zanzibar.store import Store
from zanzibar.graphindex.core import ReachabilityIndex as RI
from zanzibar.graphindex.processor import DeltaProcessor as DP
from zanzibar.graphindex.models import Node
from zanzibar.schema import AdmissionRejected
S='''model
  schema 1.1
type user
type group
  relations
    define member: [user, user:*, group#member]
type folder
  relations
    define parent: [folder]
    define banned: [user, group#member]
    define base: [user, user:*, group#member]
    define viewer: base but not banned
    define open: base or open from parent
type doc
  relations
    define parent: [folder]
    define blocked: [user, user:*]
    define extra: [user, folder#viewer]
    define a: viewer from parent
    define viewer: (a or extra) but not blocked
    define plain: open from parent
    define both: viewer and plain
'''
REL=[('folder',r) for r in ('banned','base','viewer','open')]+[('doc',r) for r in ('blocked','extra','a','viewer','plain','both')]+[('group','member')]
flips=[];res=[]
o=RI._flush_outbox
def fo(self):
    flips.extend(dict(r) for r in self._outbox_buffer); return o(self)
RI._flush_outbox=fo
p=DP._store_residue
def sr(self,t,rel,n,stars,neg,upos):
    os,on,ou=self.widx._residue_state(rel,t,n); on=set(on);ou=set(ou);os=set(os)
    p(self,t,rel,n,stars,neg,upos)
    ids=(on^set(neg))|(ou^set(upos)); sub=set()
    for i in ids:
        k=self.session.get(Node,i); sub.add(('?','?') if k is None else (k.type,k.name) if k.predicate=='...' else ('-','-'))
    res.append((t,rel,{(a,b) for a,b in os^set(stars)},sub))
DP._store_residue=sr
miss={'outbox subject only':0,'outbox + star shape':0,'exact key + residue hook':0}; writes=changed=0; ex={}
dropE=dropS=cached=unres=0
for seed in range(int(sys.argv[1])):
    r=random.Random(seed); e=create_engine('sqlite://'); SQLModel.metadata.create_all(e); s=Session(e); st=Store(s,'t',schema=S)
    U=['u1','u2','u3','*','ghost']; have=[]
    def snap():
        out={}
        for u in U:
            q=st.widx.lookup('...','user',u)
            ks=st.result_keys(q)
            for (t,rel) in REL: out[(u,t,rel)]=(frozenset(k for k in ks if k[0]==t and k[2]==rel),frozenset(m for m in q.markers if m[0]==t and m[1]==rel))
        return out
    B=snap()
    for i in range(int(sys.argv[2])):
        if have and r.random()<.42: op=('r',have.pop(r.randrange(len(have))))
        else:
            u='user:'+r.choice(['u1','u2','u3']); star='user:*'; g='group:'+r.choice('gh')+'#member'; f='folder:'+r.choice('fk'); d='doc:'+r.choice('de')
            t=r.choice([(u,'member','group:g'),(star,'member','group:h'),('group:h#member','member','group:g'),(f,'parent','folder:z'),('folder:z','parent',f),(r.choice([u,g]),'banned',f),(r.choice([u,g,star]),'base',f),(f,'parent',d),(r.choice([u,star]),'blocked',d),(r.choice([u,f+'#viewer']),'extra',d)])
            op=('a',t)
        flips.clear();res.clear()
        try: (st.add_tuple if op[0]=='a' else st.remove_tuple)(*op[1])
        except (AdmissionRejected,ValueError): continue
        if op[0]=='a' and op[1] not in have: have.append(op[1])
        writes+=1; A=snap()
        S1={x['subject_name'] for x in flips if x['subject_type']=='user' and x['subject_predicate']=='...'}
        S2=set(U) if '*' in S1 else S1
        for k in B:
            u,t,rel=k
            exact=any(x['subject_type']=='user' and x['subject_predicate']=='...' and x['subject_name'] in (u,'*') and (x['object_type'],x['object_predicate'])==(t,rel) for x in flips) \
              or any((rt,rr)==(t,rel) and (('user','...') in sh or ('user',u) in sub or ('?','?') in sub) for rt,rr,sh,sub in res)
            cached+=1; dropE+=exact; dropS+=u in S2
            unres+=0
            if A[k]!=B[k]:
                changed+=1
                for nm,okk in (('outbox subject only',u in S1),('outbox + star shape',u in S2),('exact key + residue hook',exact)):
                    if not okk: miss[nm]+=1; ex.setdefault(nm,(seed,op,k,len(B[k][0]),len(A[k][0])))
        unres+=sum(('?','?') in sub for *_,sub in res)
        B=A
print('writes',writes,'changed answers',changed,'MISSED by rule',miss); print('first miss',ex)
print('answers kept per write: total',cached,'dropped exact',dropE,'dropped by subject',dropS,'unresolvable residue ids',unres)
