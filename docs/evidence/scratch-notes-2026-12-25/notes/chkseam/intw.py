import sys,os,random,collections,threading,time
A1=int(sys.argv[1]);A2=int(sys.argv[2]); H=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,H); sys.argv=['fz','widx','0','0','/dev/null']
exec(open(H+'/fz.py').read())
def grab(name):
    s=open(H+'/brk.py').read(); i=s.index('def '+name); j=min([k for k in (s.find('\ndef ',i+5),s.find('\nfor ',i+5)) if k>0]); return s[i:j]
from sqlalchemy import event
from sqlalchemy.exc import OperationalError
for n in ('eng0','raw','build'): exec(grab(n))
from zanzibar.store.build import rebuild_index
from zanzibar.store.apply import advance_index
C=collections.Counter(); EX={}
def note(k,*x): C[k]+=1; EX.setdefault(k,x)
def looks(W,s,a):
    nm={i:(t,n,p,w) for i,t,n,p,w in s.connection().execute(select(Node.id,Node.type,Node.name,Node.predicate,Node.wildcard))}
    f=lambda q:(sorted(str(nm.get(i)) for i in q.node_ids),sorted(q.markers),sorted(str(nm.get(i)) for i in q.excluded_node_ids),sorted(q.implicit_keys),sorted(q.implicit_excluded_keys))
    return [f(W.lookup(rel,t,f'{t[0]}{i}')) for t,rel in a for i in (0,1)]+[f(W.lookup_reverse(rel,t,f'{t[0]}{i}')) for t,rel in a for i in (0,1)]+[f(W.lookup('...','user',f'u{i}')) for i in range(3)]
def one(seed):
    """uncommitted applies + lookups + a rebuild in the same transaction, sometimes in a savepoint"""
    a,txt,ow,rs,r=schema(seed); ps=pool(a,ow); ps=r.sample(ps,min(35,len(ps))); e=eng() if DSN else eng0(); s=Session(e); st=Store(s,'f',schema=txt,object_wildcard_shapes=ow,sync=False,paranoia=PAR); now=set(); past=[]
    for step in range(7):
        ops=pick(r,ps,now,past,r.choice([2,4,8]))
        for op,t in ops:
            try: (st.source.add if op=='add' else st.source.remove)(*t); (now.add if op=='add' else now.discard)(t)
            except AdmissionRejected: pass
        s.flush(); act=r.choice(['adv','adv','rebuild','adv+rebuild','foreign'])
        try:
            if 'adv' in act or act=='foreign':
                if act=='foreign':
                    from zanzibar.graphindex import core as co
                    with st.widx.idx._write_call() as m:
                        advance_index(s,st.cursor,st.widx,st.ruleset,st.proc,batch=1)
                        s.execute(text("update zanzibar_node set implicit=implicit where store_id='f'"))
                        while advance_index(s,st.cursor,st.widx,st.ruleset,st.proc,batch=2): pass
                else:
                    while advance_index(s,st.cursor,st.widx,st.ruleset,st.proc,batch=r.choice([None,1,3])): pass
                x=looks(st.widx,s,a)
            if 'rebuild' in act:
                rebuild_index(s,'f',bulk=r.random()<.8); st=Store(s,'f',object_wildcard_shapes=ow,sync=False,paranoia=PAR)
                if 'adv' in act and x!=looks(st.widx,s,a): note('LOOK rebuild',seed,step)
            s.commit()
            if 'adv' in act and x!=looks(st.widx,s,a): note('LOOK commit',seed,step)
        except Exception as ex: note('EXC '+act+' '+type(ex).__name__,seed,step,str(ex)[:300]); s.close(); return
        c=canon(s,'f'); note('steps '+act)
        if c!=build(rs,txt,ow,now): note('ROWS',seed,step,act); return
        b=bad(st.check,a,txt,ow,now,r)
        if b[0] or b[1]: note('WRONG',seed,step,act,b); return
        s.commit()
    s.close(); e.dispose(); DSN or os.unlink(e._f)
def beside(seed):
    """a writer, a rebuilder, a lookup reader, three sessions"""
    a,txt,ow,rs,r=schema(seed); ps=pool(a,ow); ps=r.sample(ps,min(35,len(ps))); e=eng() if DSN else eng0(); s=Session(e); Store(s,'f',schema=txt,object_wildcard_shapes=ow,paranoia=PAR); s.close(); stop=[]; bar=threading.Barrier(3)
    def retry(s,f):
        for _ in range(12):
            try: return f()
            except AdmissionRejected: return
            except OperationalError as x: s.rollback(); note('retry'); time.sleep(.01)
            except Exception as x: 
                s.rollback(); note('THREAD '+type(x).__name__,seed,str(x)[:300]); return
    def wr():
        s=Session(e); st=Store(s,'f',object_wildcard_shapes=ow,paranoia=PAR); s.rollback(); bar.wait(30); rr=random.Random(seed)
        for _ in range(25):
            t=rr.choice(ps); f=st.add_tuple if rr.random()<.6 else st.remove_tuple; retry(s,lambda: f(*t)); note('w')
        s.close(); stop.append(1)
    def rb():
        s=Session(e); bar.wait(30)
        while not stop: retry(s,lambda: (rebuild_index(s,'f'),s.commit(),note('rebuilt'))); time.sleep(.02)
        s.close()
    def rd():
        s=Session(e); st=Store(s,'f',object_wildcard_shapes=ow); s.rollback(); bar.wait(30); rr=random.Random(seed+1)
        while not stop:
            t,rel=rr.choice(list(a)); retry(s,lambda:(st.widx.lookup_reverse(rel,t,t[0]+'0'),st.widx.lookup(rel,t,t[0]+'0'),s.rollback(),note('read')))
        s.close()
    T=[threading.Thread(target=f) for f in (wr,rb,rd)]; [t.start() for t in T]; [t.join(150) for t in T]
    if any(t.is_alive() for t in T): note('HANG',seed); stop.append(1); return
    s=Session(e); st=Store(s,'f',object_wildcard_shapes=ow); s.rollback()
    now={tuple(x) for x in s.connection().execute(text("select subject_predicate,subject_type,subject_name,relation,object_type,object_name from zanzibar_relation_tuple where store_id='f'"))}
    note('beside')
    if canon(s,'f')!=build(rs,txt,ow,now): note('ROWS beside',seed)
    b=bad(st.check,a,txt,ow,now,r)
    if b[0] or b[1]: note('WRONG beside',seed,b)
    s.close(); e.dispose()
for i in range(A1,A1+A2): one(i); beside(i)
print(dict(C)); [print('  ',k,str(v)[:600]) for k,v in EX.items() if v]
