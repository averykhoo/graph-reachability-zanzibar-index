from common import *; from common import _build,_seed_source,_PairSetsNotWritable,_keys
import threading,time,itertools
from collections import Counter
from tests.oracle import Oracle
from zanzibar.schema import parse_openfga_schema
from zanzibar.schema.errors import ZanzibarError
url=PG+'t2'; forms=sys.argv[1]; secs=float(sys.argv[2])   # 'flip' or 'rows' or 'sets'
import os
e0=fresh(url); e0.dispose(); e=create_engine(url,pool_size=20)
with Session(e) as s:
    stored=_seed_source(s,'src',DOCS,frozenset(),FACTS); _build(s,'src','src',sets=forms!='rows'); s.commit()
rs=parse_openfga_schema(DOCS)
oc=Oracle(DOCS,stored).check
subj=[('...','user',u) for u in('al','bo','cy','*')]+[('member','group',g) for g in 'ab']
obj=[(r,'doc',d) for r in('can_view','viewer','banned') for d in '123']+[('viewer','folder','f'),('member','group','a'),('member','group','b')]
truth={(q,o):oc(*q,*o) for q in subj for o in obj}
c=Counter(); stop=False; errs=Counter()
FA=[]
def keys(w,res):
    n=w.idx._load_nodes(res.node_ids|res.excluded_node_ids); return n
def reader(k):
    r=random.Random(k)
    with Session(e) as s:
        w=WildcardIndex(ReachabilityIndex(s,store_id='src'),rs.schema_info)
        DeltaProcessor(w,rs.compiled)
        while not stop:
            q=r.choice(subj); o=r.choice(obj); x=r.random()
            try:
                if x<.5:
                    g=w.check(*q,*o); t=truth[q,o]; c['check']+=1
                    if g and not t: FA.append(('check',q,o))
                    if t and not g: c['false deny check']+=1
                elif x<.7:
                    names,ev=w._forward_names(*q,o[1],o[0]); c['fwd']+=1
                    for (q2,o2),t in truth.items():
                        if q2==q and o2[:2]==o[:2]:
                            g=ev or o2[2] in names
                            if g and not t: FA.append(('fwd',q,o2))
                            if t and not g: c['false deny fwd']+=1
                elif x<.9:
                    names,ev,ex=w._reverse_names(*o,q[1],q[0]); c['rev']+=1
                    for (q2,o2),t in truth.items():
                        if o2==o and q2[:2]==q[:2] and q2[2]!='*':
                            g=q2[2] in names or (ev and q2[2] not in ex)
                            if g and not t: FA.append(('rev',q2,o))
                            if t and not g: c['false deny rev']+=1
                else:
                    res=w.lookup(*q); c['lookup']+=1
                    res=w.lookup_reverse(*o); c['lookup_reverse']+=1
            except Exception as ex_: errs['reader '+type(ex_).__name__+str(ex_)[:90]]+=1; s.rollback()
            if r.random()<.3: s.rollback()
def writer(k):
    r=random.Random(k)
    n=0
    with Session(e) as s:
        st=Store(s,'src',paranoia=0)
        while not stop:
            n+=1; t=('...','user',f'w{k}','viewer','folder','g')
            try:
                (st.add_tuple if n%2 else st.remove_tuple)(*t); c['written']+=1
            except _PairSetsNotWritable: c['refused']+=1; s.rollback(); n-=1
            except Exception as ex_: errs['writer '+type(ex_).__name__+str(ex_)[:90]]+=1; s.rollback(); n-=1; 
            time.sleep(.005)
def flip():
    with Session(e) as s:
        f=forms!='rows'; 
        while not stop:
            if forms=='flip': f=not f
            try: _build(s,'src','src',sets=f,how=rebuild_index); c['rebuilt']+=1
            except Exception as ex_: errs['rebuild '+type(ex_).__name__+str(ex_)[:90]]+=1; s.rollback()
            time.sleep(.03)
T=[threading.Thread(target=reader,args=(i,)) for i in range(4)]+[threading.Thread(target=writer,args=(i,)) for i in range(2)]+[threading.Thread(target=flip)]
[t.start() for t in T]; time.sleep(secs); stop=True; [t.join(60) for t in T]
print(forms,dict(c),'FALSE ALLOW',len(FA),FA[:5]); print(dict(errs))
with Session(e) as s:
    from zanzibar.setengine.models import RelationTuple
    if s.get(IndexStore,'src').description!=SETS_FORM:
        invariants.check_invariants(s,'src',rs.schema_info); print('invariants ok before final')
    from tests.oracle import OracleTuple
    fin=[OracleTuple(r.subject_predicate,r.subject_type,r.subject_name,r.relation,r.object_type,r.object_name) for r in s.exec(select(RelationTuple))]
    w=Store(s,'src'); o2=Oracle(DOCS,fin); bad=0
    for q in subj+[('...','user','w0'),('...','user','w1')] if False else [('...','user',u) for u in('al','bo','w4','w5','w0','w1')]+subj[4:]:
        for o in obj+[('viewer','folder','g')]: bad+= w.widx.check(*q,*o)!=o2.check(*q,*o)
    print('final form',s.get(IndexStore,'src').description,'wrong',bad)
