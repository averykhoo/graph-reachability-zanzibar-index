import os,sys,warnings; warnings.simplefilter('ignore')
T=os.getcwd()+'/docs/evidence/tk349-fastest-glue-2026-12-25'; sys.path[:0]=[T,os.getcwd()]
import seam,glue; glue.install()
from tests import cascade_world as W
from tests.test_tk349_set_evaluation import *
from tests import test_tk349_set_evaluation as M
from zanzibar.graphindex import core
crowd=[f'p{i:02}' for i in range(20)]; folders=[f'f{i:02}' for i in range(15)]
before=[*[('...','folder',f,'parent','doc','d') for f in folders],*[('viewer','folder',f,'shared','doc','d') for f in folders],*[bare(p,'viewer',f'folder:{folders[i%15]}') for i,p in enumerate(crowd)],*[bare('*','viewer',f'folder:{f}') for f in folders[13:]],*[bare(p,'blocked',f'folder:{f}') for p in crowd[:15] for f in folders[13:]]]
batches=[adds(*before),adds(*[bare(p,'hidden','doc:d') for p in crowd[5:]]),removes(('...','folder','f14','parent','doc','d')),removes(*[bare(p,'hidden','doc:d') for p in crowd[5:]],*[bare('*','viewer',f'folder:{f}') for f in folders[13:]])]
grid=[('...','user',p,r,'doc','d') for p in (*crowd,'ghost','*') for r in ('viewer','alias','shared')]
for lim in (None,12):
    if lim: core.IDS_PER_STATEMENT=12
    for watch in (0,1):
        e=W._memory_engine(None); a=W.World(e,M.SCHEMA,store_id='a'); b=W.World(e,M.SCHEMA,store_id='b'); c=W.World(e,M.SCHEMA,store_id='c',processor=M.OneAtATime); b.widx.idx._plain=True
        for k,ops in enumerate(batches):
            for w in (a,b,c):
                if watch: M._flags(w.proc)
                w.run(*ops)
                if watch: del w.proc.reconcile,w.proc.reconcile_subjects
            print('limit',lim,'watched',watch,'batch',k,'proto diffs',[len(x) for x in a.diffs(grid)],'proto==shipped',a.rows()==b.rows(),'proto==OneAtATime-on-proto',a.rows()==c.rows(),'shipped==that',b.rows()==c.rows())
            if c.rows()!=b.rows():
                x,y=c.rows(),b.rows(); print('   c diffs',c.diffs(grid)); print('   only c',list((x[0]-y[0]).items())[:4],list((x[1]-y[1]).items())[:4],'only shipped',list((y[0]-x[0]).items())[:4],list((y[1]-x[1]).items())[:4],{k:(v,y[2].get(k)) for k,v in x[2].items() if y[2].get(k)!=v},[k for k in y[2] if k not in x[2]])
            if a.rows()!=b.rows():
                x,y=a.rows(),b.rows(); print('   only proto',list((x[0]-y[0]).items())[:4],list((x[1]-y[1]).items())[:4],'only shipped',list((y[0]-x[0]).items())[:4],list((y[1]-x[1]).items())[:4], {k:(v,y[2].get(k)) for k,v in x[2].items() if y[2].get(k)!=v}, [k for k in y[2] if k not in x[2]])
