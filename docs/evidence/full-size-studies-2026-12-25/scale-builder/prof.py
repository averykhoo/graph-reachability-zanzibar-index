"""Where does the shipped bulk builder spend memory and CPU? A thread samples the running line and the process RSS."""
import sys, threading, time, resource, collections, gc
from cmpx import *
import atlassian_scale_gen as G
from zanzibar.graphindex import bulk_build as BB
w,f,prof=sys.argv[1],float(sys.argv[2]),sys.argv[3]
W_=G.make_world(w,f,profile=prof); rows=list(G.generate(W_))
en=create_engine('sqlite:////tmp/claude-0/s/625499367457/scratchpad/notes/scale-builder/data/prof.db'); SQLModel.metadata.drop_all(en); SQLModel.metadata.create_all(en)
def rss():
    return int(open('/proc/self/statm').read().split()[1])*4096/1e6
main=threading.main_thread().ident
import inspect
src,l0=inspect.getsourcelines(BB.bulk_build); marks=[]
lab=[('R route','Phase R'),('B bridges','Phase B:'),('D backfill','Phase D'),('ref+succ','Reference counts'),('C topo','Phase C'),('P path counts','Phase P'),('W nodes','Phase W'),('W sort pairs','Final edge pairs'),('W edges','(2) edges'),('W residues','(2b) residues')]
for i,l in enumerate(src):
    for n,t in lab:
        if t in l and ('# -- ' in l or l.strip().startswith('# (') or 'Final edge' in l): marks.append((l0+i,n))
marks.sort()
acc=collections.OrderedDict(); sub=collections.Counter(); stop=False
def samp():
    last=time.process_time()
    while not stop:
        time.sleep(.02); fr=sys._current_frames().get(main); now=time.process_time(); ln=None; inner=None
        while fr:
            if fr.f_code is BB.bulk_build.__wrapped__.__code__ if hasattr(BB.bulk_build,'__wrapped__') else fr.f_code.co_name=='bulk_build': ln=fr.f_lineno
            if fr.f_code.co_filename.endswith('bulk_backfill.py'): inner=fr.f_code.co_name if inner is None or fr.f_code.co_name in('_seed_reachability','_reconcile','__init__') else inner
            fr=fr.f_back
        if ln:
            n=[x for a,x in marks if a<=ln]; n=n[-1] if n else 'pre'
            a=acc.setdefault(n,[0,rss(),0,0]); a[0]+=now-last; a[2]=max(a[2],rss()); a[3]=rss()
            if inner: sub[inner]+=now-last
        last=now
with Session(en) as s:
    T.save_schema(s,'src',G.schema_text(w),frozenset()); s.commit()
    s.execute(insert(RelationTuple),[dict(store_id='src',subject_predicate=a,subject_type=b,subject_name=c,relation=d,object_type=e,object_name=f_) for a,b,c,d,e,f_ in rows]); s.commit()
    base=rss(); th=threading.Thread(target=samp,daemon=True); c0=time.process_time(); th.start()
    rep=build_index(s,'src',index_store_id='i'); stop=True; c1=time.process_time()
    from sqlalchemy import text
    n=s.execute(text('select count(*) from zanzibar_edge')).scalar()
pk=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1e3
print(w,f,prof,'pairs',n,'cpu',round(c1-c0,1),'base',round(base),'peak MB',round(pk),'bytes/pair',round((pk-base)*1e6/n))
for k,v in acc.items(): print(f'  {k:15s} cpu {v[0]:6.1f}  rss in {v[1]:6.0f} max {v[2]:6.0f} out {v[3]:6.0f}')
print(sub.most_common(8))
