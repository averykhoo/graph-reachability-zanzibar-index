"""hist.py DSN break OUT.json (0.1.3)  |  hist.py DSN repair OUT.json (0.1.4)"""
import sys, json, warnings
warnings.simplefilter('ignore')
import zanzibar
from sqlalchemy import event
from sqlmodel import SQLModel, Session, create_engine, select
from zanzibar import Store
from zanzibar.store import rebuild_index
from zanzibar.store.source import TupleSource
from zanzibar.setengine.models import RelationTuple
SC='''
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define blocked: [user, group#member]
    define viewer: [user, user:*, group#member] but not blocked
'''
BASE=[('user:al','member','group:a'),('group:a#member','member','group:b'),('user:*','viewer','doc:1'),('group:b#member','viewer','doc:2'),('user:bo','viewer','doc:2'),('user:bo','blocked','doc:1')]
OPS=[('add',('user:al','blocked','doc:1')),('add',('group:b#member','blocked','doc:1')),('remove',('user:bo','viewer','doc:2')),('remove',('group:a#member','member','group:b'))]
Q=[(u,'viewer',d) for u in('user:al','user:bo','user:zz') for d in('doc:1','doc:2')]
def expected(op,t):
    T=set(BASE); (T.add if op=='add' else T.discard)(t); T=set(T)
    def mem(u,g): return (u,'member',g) in T or any((h+'#member','member',g) in T and mem(u,h) for h in('group:a','group:b') if h!=g)
    def has(u,r,d): return (u,r,d) in T or ('user:*',r,d) in T or any((g+'#member',r,d) in T and mem(u,g) for g in('group:a','group:b'))
    return [has(u,'viewer',d) and not has(u,'blocked',d) for u,_,d in Q]
engine=create_engine(sys.argv[1]); 
class Cut(KeyboardInterrupt): pass
arm=[None]
STEP=int(sys.argv[4]) if len(sys.argv)>4 else 1
KINDS=sys.argv[5].split(',') if len(sys.argv)>5 else ('Store','TupleSource')
def tr(frame,ev,arg):
    if arm[0] is not None and '/zanzibar/' in frame.f_code.co_filename:
        arm[0]-=1
        if arm[0]<=0: arm[0]=None; sys.settrace(None); raise Cut
def call(o,kind,op,t):
    if kind=='Store': return getattr(o,op+'_tuple')(*t)
    from zanzibar.schema import parse_openfga_schema
    s,_,p=t[0].partition('#'); st,sn=s.split(':'); ot,on=t[2].split(':')
    return getattr(o,op)(p or '...',st,sn,t[1],ot,on)
def answers(sid):
    with Session(engine) as s:
        st=Store(s,sid); r=[st.check(*q) for q in Q]; return r
if sys.argv[2]=='break':
    SQLModel.metadata.create_all(engine); out=[]
    for kind in KINDS:
        for oi,(op,t) in enumerate(OPS):
            for undo in('rollback','none'):
                n=5-STEP
                while True:
                    n+=STEP; sid=f'{kind}-{oi}-{undo}-{n}'
                    with Session(engine) as s:
                        st=Store(s,sid,schema=SC)
                        for b in BASE: st.add_tuple(*b)
                    notes=[]
                    with Session(engine) as s:
                        st=Store(s,sid); o=st if kind=='Store' else st.source
                        s.commit()
                        arm[0]=n; sys.settrace(tr)
                        try: call(o,kind,op,t); done=True
                        except Cut: done=False
                        arm[0]=None; sys.settrace(None)
                        if done: s.commit(); break
                        if undo=='rollback': s.rollback()
                        for _ in(1,):
                            try: call(o,kind,op,t); notes.append('retry ok')
                            except Exception as x: notes.append('retry '+type(x).__name__)
                        try:
                            s.commit()
                            if kind!='Store': st.catch_up()
                        except Exception as x: notes.append('commit '+type(x).__name__); s.rollback()
                    try: a=answers(sid)
                    except Exception as x: a=type(x).__name__
                    out.append(dict(sid=sid,op=op,t=t,undo=undo,kind=kind,notes=notes,wrong=a!=expected(op,t),
                        allow=isinstance(a,list) and any(x and not y for x,y in zip(a,expected(op,t)))))
    json.dump(out,open(sys.argv[3],'w'))
    from collections import Counter
    for k,v in sorted(Counter((o['kind'],o['op'],o['undo'],tuple(o['notes']),'WRONG' if o['wrong'] else 'right','ALLOW' if o['allow'] else '') for o in out).items()): print(v,*k)
else:
    SQLModel.metadata.create_all(engine)
    from collections import Counter
    res=Counter(); ex={}
    for o in json.load(open(sys.argv[3])):
        sid,op,t=o['sid'],o['op'],tuple(o['t']); want=expected(op,t)
        def state():
            try: a=answers(sid)
            except Exception as x: return type(x).__name__
            return 'right' if a==want else 'WRONG'
        T=set(BASE); (T.add if op=='add' else T.discard)(t)
        steps=['before:'+state()]
        with Session(engine) as s: rebuild_index(s,sid)          # the procedure: rebuild every store
        steps.append('rebuilt:'+state())
        with Session(engine) as s:                              # then the exception: write again
            st=Store(s,sid)
            for b in sorted(T): st.add_tuple(*b)
        steps.append('added again:'+state())
        if op=='remove':                                        # and remove again
            with Session(engine) as s:
                try: Store(s,sid).remove_tuple(*t); steps.append('removal was still stored')
                except zanzibar.AdmissionRejected: steps.append('removal already gone')
        steps.append('end:'+state())
        with Session(engine) as s:
            stored={(f'{r.subject_type}:{r.subject_name}'+('' if r.subject_predicate=='...' else '#'+r.subject_predicate),r.relation,f'{r.object_type}:{r.object_name}') for r in s.exec(select(RelationTuple).where(RelationTuple.store_id==sid))}
            steps.append('tuples '+('ok' if stored==T else 'BAD'))
            try:
                st=Store(s,sid,paranoia='full')
                for b in sorted(T): st.remove_tuple(*b)
                steps.append('emptied, audits ok' if not any(st.check(*q) for q in Q) else 'emptied BAD')
            except Exception as x: steps.append('audit '+type(x).__name__)
        k=(o['kind'],op,o['undo'],'/'.join(o['notes']),*steps); res[k]+=1; ex[k]=sid
    for k,v in sorted(res.items()): print(v,*k,'| e.g.',ex[k])
