import os,sys,warnings; warnings.simplefilter('ignore')
T=os.getcwd()+'/docs/evidence/tk349-fastest-glue-2026-12-25'; sys.path[:0]=[T,os.getcwd()]
import seam,glue,routes; glue.install()
from tests import cascade_world as W
S="""model
  schema 1.1
type user
type group
  relations
    define member: [user]
type folder
  relations
    define viewer: [group:*#member]
type doc
  relations
    define hidden: [user]
    define viewer: [user] but not hidden
"""
b=W.bare
for route in ('write','public','outer'):
    e=W._memory_engine(None); a=W.World(e,S,store_id='a',paranoia='full'); p=W.World(e,S,store_id='p'); p.widx.idx._plain=True
    for ops in ([('add',('member','group','*','viewer','folder','f')),*[('add',b(x,'viewer','doc:z')) for x in 'abc']],[('add',b(x,'member','group:g')) for x in 'abc'],[('remove',b(x,'member','group:g')) for x in 'abc']):
        routes.send(a,ops,route); a.session.commit(); p.run(*ops); print(route,'rows',a.rows()==p.rows(),'outbox',a.outbox()==p.outbox(),a.widx.check('...','user','a','viewer','folder','f'))
