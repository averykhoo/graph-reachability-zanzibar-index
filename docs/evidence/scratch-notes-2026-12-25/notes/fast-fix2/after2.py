"""a group of N people; one grant of it on a doc, alone in the write or after ONE other small edge. closure rows read into memory, peak memory"""
import sys,os,time,warnings,tracemalloc; warnings.simplefilter('ignore')
import seam, glue; glue.install()
from tests import cascade_world as W; from sqlalchemy import text,insert
from zanzibar.graphindex.models import Node,Edge
S='model\n  schema 1.1\ntype user\ntype group\n  relations\n    define member: [user]\ntype doc\n  relations\n    define e: [group#member]\n'
n=int(sys.argv[1]); w=W.World(W._memory_engine(None),S,paranoia='off'); s=w.session
glue.write(w.widx,w.proc,w.rs,[('add',W.bare('u','member','group:g')),('add',W.bare('u','member','group:k'))]); s.commit()
c=s.connection(); g=c.execute(text("select id from zanzibar_node where type='group' and name='g'")).scalar()
c.execute(insert(Node.__table__),[dict(store_id='g',predicate='...',type='user',name=f'p{i}',wildcard='',implicit=True,reference_count=1) for i in range(n)])
c.execute(text(f"insert into zanzibar_edge(store_id,subject_id,object_id,direct_edge_count,indirect_edge_count,derived) select 'g',id,{g},1,1,false from zanzibar_node where name like 'p%'")); c.execute(text(f'update zanzibar_node set reference_count=reference_count+{n} where id={g}')); s.commit()
rp=seam.Overlay.put; mx=[0]
def put(self,r): rp(self,r); mx[0]=max(mx[0],self.loaded)
seam.Overlay.put=put; G=lambda g,d:('member','group',g,'e','doc',d)
for bound in (2000,50000):
  for cap in (100000,0):
    for name,ops in (('alone',[('add',G('g','d'))]),('after one small edge',[('add',G('k','z')),('add',G('g','d'))])):
      for p in ((True,False) if bound==2000 else (False,)):
        if p and not cap: continue
        w.widx.idx._plain=p; seam.BOUND=bound; w.widx.idx.max_closure_fanout=cap; s.expunge_all(); mx[0]=0; seam.STAT.clear(); tracemalloc.start(); t=time.process_time()
        try: w.run(*ops) if p else glue.write(w.widx,w.proc,w.rs,ops); r='accepted'
        except Exception as e: r=type(e).__name__
        t=time.process_time()-t; m=tracemalloc.get_traced_memory()[1]; tracemalloc.stop(); s.rollback(); w.stored=set()
        print(n,'people','shipped' if p else f'prototype bound {bound}','limit',cap,name,r,'most rows held',mx[0],'peak MB',round(m/1e6,1),'CPU s (traced)',round(t,2),flush=True)
