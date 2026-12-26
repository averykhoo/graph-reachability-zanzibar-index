import sys,os,random,collections,threading,time
A1=int(sys.argv[1]);A2=int(sys.argv[2]); sys.argv=['fz','widx','0','0','/dev/null']
H=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,H); src=open(H+'/brk.py').read().split('\nfor i in range(A1')[0].split("exec(open")[1]
exec(open(H+'/fz.py').read()); 
def grab(name):
    s=open(H+'/brk.py').read(); i=s.index('def '+name); j=min([k for k in (s.find('\ndef ',i+5),s.find('\nfor ',i+5)) if k>0]); return s[i:j]
from sqlalchemy import event
from sqlalchemy.exc import OperationalError,IntegrityError
for n in ('eng0','raw','build'): exec(grab(n))
C=collections.Counter(); EX={}
def note(k,*x): C[k]+=1; EX.setdefault(k,x)
def threads(seed,kind):
    a,txt,ow,rs,r=schema(seed); ps=pool(a,ow); ps=r.sample(ps,min(40,len(ps))); e=eng() if DSN else eng0(); sid='t'
    s0=Session(e); Store(s0,sid,schema=txt,object_wildcard_shapes=ow,sync=True,paranoia=PAR); s0.close()
    log=[]; barrier=threading.Barrier(2)
    def work(k):
        rr=random.Random(seed*10+k); s=Session(e)
        try:
            st=Store(s,sid,sync=not(kind=='mix' and k==1),object_wildcard_shapes=ow,paranoia=PAR); s.rollback(); barrier.wait(30)
            for _ in range(25):
                t=rr.choice(ps)
                for att in range(8):
                    try: (st.add_tuple if rr.random()<.55 else st.remove_tuple)(*t); note('acc'); break
                    except AdmissionRejected: note('rej'); break
                    except (OperationalError,IntegrityError) as x: s.rollback(); note('retry '+type(x.orig).__name__); time.sleep(.005)
                if kind=='mix' and k==1 and rr.random()<.4:
                    try: st.catch_up(batch=rr.choice([None,2]))
                    except (OperationalError,IntegrityError) as x: s.rollback(); note('cretry '+type(x.orig).__name__)
        except Exception as x: note('THREAD '+type(x).__name__,seed,kind,str(x)[:400])
        finally: s.close()
    T=[threading.Thread(target=work,args=(k,)) for k in (0,1)]; [t.start() for t in T]; [t.join(120) for t in T]
    if any(t.is_alive() for t in T): note('HANG',seed); return
    s=Session(e); st=Store(s,sid,sync=False,object_wildcard_shapes=ow); st.catch_up()
    now={tuple(x) for x in s.connection().execute(text('select subject_predicate,subject_type,subject_name,relation,object_type,object_name from zanzibar_relation_tuple where store_id=:s'),{'s':sid})}
    c=canon(s,sid)
    if c!=(f:=build(rs,txt,ow,now)): note('ROWS',seed,kind,[ (set(map(str,x))-set(map(str,y)),set(map(str,y))-set(map(str,x))) for x,y in zip(c,f)])
    b=bad(st.check,a,txt,ow,now,r); note('checked '+kind)
    if b[0] or b[1]: note('WRONG',seed,b)
    s.close(); e.dispose()
def two(seed):
    """two stores with different schemas in one session and one transaction, some undone."""
    e=eng() if DSN else eng0(); s=Session(e); W=[]
    for k in (0,1):
        a,txt,ow,rs,r=schema(seed+k*50); sid=f'k{k}'; s.add(IndexStore(id=sid)); s.commit(); install_paranoia(s,sid,rs.schema_info,level=PAR)
        wx=WildcardIndex(ReachabilityIndex(s,store_id=sid),rs.schema_info); W.append([a,txt,ow,rs,r,wx,DeltaProcessor(wx,rs.compiled),set(),pool(a,ow),[]])
    r=random.Random(seed)
    for step in range(8):
        tr=[set(w[7]) for w in W]; wm=[outbox_watermark(s,f'k{k}') for k in (0,1)]; fail=False
        try:
            plan=[(k,o) for k in (0,1) for o in pick(r,W[k][8],W[k][7],W[k][9],r.choice([1,3,5]))]
            order=sorted(range(len(plan)),key=lambda i:r.random()); 
            for k in (0,1):
                idx=[i for i in order if plan[i][0]==k]; 
                for i,j in zip(idx,sorted(idx)): order[order.index(i)]=-1-j
            for j in order:
                k,(op,t)=plan[-1-j]; print(step,k,op,t,j,order); raw(W[k][5],W[k][3],op,t); (tr[k].add if op=='add' else tr[k].discard)(t)
                if r.random()<.2: W[1-k][6].run_cascade(wm[1-k])
            for k in (0,1): W[k][6].run_cascade(wm[k])
            if r.random()<.2: raise AdmissionRejected('undo')
            s.commit(); print('commit',tr)
            for k in (0,1): W[k][7]=tr[k]
        except AdmissionRejected: print('undo'); s.rollback(); [w[6]._bumped.clear() for w in W]
        except Exception as x: note('TWO '+type(x).__name__,seed,step,str(x)[:300]); s.rollback(); break
        for k,w in enumerate(W):
            c=canon(s,f'k{k}'); note('two steps')
            if c!=build(w[3],w[1],w[2],w[7]): note('TWO ROWS',seed,step,k,plan,w[1],sorted(w[7]),[set(map(str,x))^set(map(str,y)) for x,y in zip(c,build(w[3],w[1],w[2],w[7]))])
            b=bad(w[5].check,w[0],w[1],w[2],w[7],r); 
            if b[0] or b[1]: note('TWO WRONG',seed,b)
        s.commit()
    s.close(); e.dispose()
for i in range(A1,A1+A2):
    if os.environ.get('ONLY2'): two(i); continue
    threads(i,'sync'); threads(i,'mix'); two(i)
print(dict(C)); [print('  ',k,str(v)[:3000]) for k,v in EX.items() if v]
