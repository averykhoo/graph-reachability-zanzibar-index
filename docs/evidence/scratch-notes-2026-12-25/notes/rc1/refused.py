"""a public add_tuple refused, the caller goes on and commits (no rollback), as shipped code allows"""
import os,sys,warnings; warnings.simplefilter('ignore')
T=os.getcwd()+'/docs/evidence/tk349-fastest-glue-2026-12-25'; sys.path[:0]=[T,os.getcwd()]
import seam,glue; glue.install()
from tests import cascade_world as W
S='model\n  schema 1.1\ntype user\ntype group\n  relations\n    define member: [user, group#member]\ntype doc\n  relations\n    define a: [user]\n    define ban: [group:*#member]\n    define view: a but not ban\n'
b=W.bare
for plain in (1,0):
    w=W.World(W._memory_engine(None),S,paranoia='off'); w.widx.idx._plain=bool(plain)
    first=[b('u','a','doc:d'),('member','group','*','ban','doc','d'),b('z','member','group:other')]; w.run(*[('add',x) for x in first])
    try: w.widx.add_tuple('member','group','g','member','group','g')
    except Exception as e: print(' refused:',type(e).__name__)
    w.proc.run_cascade(0); w.session.commit()
    w.run(('add',b('u','member','group:g')))
    print('shipped ' if plain else 'prototype','u view d:',w.widx.check('...','user','u','view','doc','d'),'(oracle wants False)  diffs',w.diffs([('...','user','u',r,'doc','d') for r in ('ban','view')]))
