# Repro: a sync Store write cut off by Ctrl-C inside the index update, retried WITHOUT session.rollback().
# The retry returns a token and COMMITS a half-updated index: the blocked user is allowed, permanently.
import warnings,logging; warnings.simplefilter("ignore"); logging.disable(50)
from sqlmodel import *; import zanzibar,sys; from unittest import mock; from zanzibar import Store; from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.core import ReachabilityIndex; from zanzibar.store import rebuild_index; from zanzibar.setengine import RelationTuple
S="type user\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user] but not banned\n"
url=sys.argv[1] if len(sys.argv)>1 else "sqlite://"
from sqlalchemy.pool import StaticPool
e=create_engine(url,**({"poolclass":StaticPool} if url=="sqlite://" else {})); SQLModel.metadata.create_all(e); sid="nr"+zanzibar.__version__
s=Session(e); st=Store(s,sid,schema=S); st.add_tuple("user:bob","viewer","doc:1")
with mock.patch.object(DeltaProcessor,"run_cascade",side_effect=KeyboardInterrupt):      # Ctrl-C lands here
    try: st.add_tuple("user:bob","banned","doc:1")
    except KeyboardInterrupt: print("^C")
try: print("retry ->",st.add_tuple("user:bob","banned","doc:1"))
except Exception as x: print("retry raised",type(x).__name__,x)
print(zanzibar.__version__,"live allows bob:",st.check("user:bob","viewer","doc:1")); s.close()
z=Store(Session(e),sid); print("tuples stored:",len(z.session.exec(select(RelationTuple).where(RelationTuple.store_id==sid)).all()),"| reopened allows bob:",z.check("user:bob","viewer","doc:1"),"| lag",z.lag(),"| set engine:",z.source.check("user:bob","viewer","doc:1"))
z.session.close(); 
with Session(e) as q: rebuild_index(q,sid)
print("after rebuild_index:",Store(Session(e),sid).check("user:bob","viewer","doc:1"))
