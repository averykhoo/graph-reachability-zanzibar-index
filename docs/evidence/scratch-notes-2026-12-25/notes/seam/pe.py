import os,sys; sys.path[:0]=[os.getcwd(),os.getcwd()+'/src']
from sqlmodel import *; from sqlalchemy import insert
from zanzibar.graphindex.models import Node, IndexStore
from sqlalchemy.pool import StaticPool
e=create_engine('sqlite://',poolclass=StaticPool); 
from sqlalchemy import event
@event.listens_for(e,'connect')
def c(d,_): d.isolation_level=None
@event.listens_for(e,'begin')
def b(c): c.exec_driver_sql('BEGIN')
SQLModel.metadata.create_all(e)
for pe in (True,False):
    with Session(e) as s:
        s.execute(insert(IndexStore),[{'id':f's{pe}'}]); held=[]
        for n in 'ab':
            sp=s.begin_nested()
            o=s.execute(insert(Node).returning(Node,sort_by_parameter_order=True).execution_options(populate_existing=pe),[{'store_id':f's{pe}','predicate':'x','type':'t','name':n,'wildcard':'','implicit':True}]).scalars().one()
            held.append(o); print(pe,n,o.id,o.name)
            if n=='a': sp.rollback()
