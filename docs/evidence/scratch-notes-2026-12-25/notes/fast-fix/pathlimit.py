import sys,os,warnings; warnings.simplefilter('ignore')
EV='/tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25'; sys.path[:0]=[EV,os.getcwd()]
import seam, glue; glue.install()
from zanzibar.graphindex import core
from tests import cascade_world as W
from sqlmodel import select, func
core.MAX_PATH_COUNT = 3
S='''model
  schema 1.1
type user
type group
  relations
    define member: [user]
type folder
  relations
    define e: [group#member]
    define no: [user]
    define view: e but not no
type doc
  relations
    define r: [folder#view]
'''
first=[('add',('member','group','g','e','folder',f'f{i}')) for i in range(4)]+[('add',('view','folder',f'f{i}','r','doc','d')) for i in range(4)]
for kind in ('shipped','prototype'):
    w=W.World(W._memory_engine(None),S,paranoia='off')
    if kind=='shipped': w.widx.idx._plain=True
    try:
        for ops in (first,[('add',W.bare('a','member','group:g'))]):
            if kind=='shipped': w.run(*ops)
            else: glue.write(w.widx,w.proc,w.rs,ops); w.session.commit()
        res='ACCEPTED'
    except Exception as e: res=type(e).__name__; w.session.rollback()
    print(kind,res,'largest stored path count',w.session.exec(select(func.max(core.Edge.indirect_edge_count))).one(),'limit',core.MAX_PATH_COUNT)
