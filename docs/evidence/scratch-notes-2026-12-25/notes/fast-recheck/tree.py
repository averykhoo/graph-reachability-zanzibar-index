"""the bound on a page tree: a person joins the site, n pages in a tree. most pairs pending / read at once, inputs held"""
import sys,os,time,warnings,tracemalloc; warnings.simplefilter('ignore')
import seam, glue; glue.install()
from tests import cascade_world as W; b=W.bare
S='''model
  schema 1.1
type user
type group
  relations
    define member: [user]
type page
  relations
    define up: [page]
    define e: [group#member]
    define no: [user]
    define view: (e or view from up) but not no
'''
for n in map(int,sys.argv[1:]):
  for every in (True,False):
    w=W.World(W._memory_engine(None),S,paranoia='off'); seam.BOUND=50000
    f=[('member','group','g','e','page',f'p{i}') for i in range(n if every else 1)]+[('...','page',f'p{(i-1)//3}','up','page',f'p{i}') for i in range(1,n)]
    for i in range(0,len(f),500): glue.write(w.widx,w.proc,w.rs,[('add',x) for x in f[i:i+500]]); w.session.commit()
    for bd in (100,50000):
        for op in ('add','remove'):
            w.session.expunge_all(); seam.BOUND=bd; seam.STAT.clear(); t=time.process_time(); glue.write(w.widx,w.proc,w.rs,[(op,b('a','member','group:g'))]); w.session.commit()
            print(n,'pages, every page granted' if every else 'pages, root granted','bound',bd,op,'pending',seam.STAT['peak_pending'],'read',seam.STAT['peak_read'],'statements',seam.STAT['ex'],'CPU s',round(time.process_time()-t,2),flush=True)
    w.close()
