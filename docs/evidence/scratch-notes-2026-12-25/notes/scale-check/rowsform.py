import sys,os,time,resource,warnings; warnings.simplefilter('ignore')
R=os.getcwd(); sys.path[:0]=[R,R+'/tests',R+'/benchmarks']
from benchmarks import closure_sets as C, closure_sets_check as K, closure_sets_scale as Z
import atlassian_scale_gen as G
from sqlmodel import SQLModel, Session, create_engine
w,f,mode=sys.argv[1:4]; url=sys.argv[4]; rows=list(dict.fromkeys(G.generate(G.make_world(w,float(f)))))
if '://' in url: en=K.engine(url,'c')
else:
    if os.path.exists(url): os.remove(url)
    en=Z.open_db(url); SQLModel.metadata.create_all(en)
b0=Z.rss(); t=time.process_time()
if mode=='stream': rs,sk,b=K.build_sets(en,G.schema_text(w),frozenset(),rows,edges=True); print(w,f,'rows form by stream: pairs',sk.st['pairs'],'facts',len(rows),'cpu %.1f'%(time.process_time()-t),'peak MB',Z.rss(),'start',b0)
