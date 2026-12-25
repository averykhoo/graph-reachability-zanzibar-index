import sys,os; R=os.getcwd()
from sqlalchemy import text, Index, inspect as I, __version__
from sqlmodel import SQLModel, create_engine
from benchmarks.closure_sets_check import engine
from zanzibar.graphindex.models import Residue
print('sqlalchemy',__version__)
for url in [None]+sys.argv[1:]:
    e=engine(url,'a')               # a published store's database
    ix=Index('ix_zanzibar_residue_star',Residue.__table__.c.store_id,Residue.__table__.c.relation,sqlite_where=text("stars<>'[]'"),postgresql_where=text("stars<>'[]'"))
    SQLModel.metadata.create_all(e)     # the upgrade step as written
    print(e.dialect.name,'indexes after create_all:',[x['name'] for x in I(e).get_indexes('zanzibar_residue')])
    Residue.__table__.indexes.discard(ix)
