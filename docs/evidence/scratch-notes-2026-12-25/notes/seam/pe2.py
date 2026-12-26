import os,sys; sys.path[:0]=[os.getcwd(),os.getcwd()+'/src']
from sqlalchemy import inspect
from tests.cascade_world import World,_memory_engine
from tests.test_tk349_overlay import HEAD
w=World(_memory_engine(None),HEAD,paranoia='off')
sp=w.session.begin_nested(); n=w.widx.idx.node('...','user','a',create_if_missing=True); print(inspect(n).modified,n.name,n.id); sp.rollback(); print(inspect(n).expired, inspect(n).persistent, inspect(n).detached, n.__dict__.get('name'))
