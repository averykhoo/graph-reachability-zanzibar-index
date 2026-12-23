import sys,subprocess,warnings,time
warnings.simplefilter("ignore")
from sqlmodel import *; from sqlalchemy import event
import zanzibar; from zanzibar import Store
D=sys.argv[1]; pg=lambda *a: subprocess.run(["su","postgres","-c",f"/usr/lib/postgresql/16/bin/pg_ctl -D {D}/d -l {D}/log -w "+" ".join(a)],stdout=subprocess.DEVNULL)
e=create_engine("postgresql+psycopg2://postgres@127.0.0.1:55442/up"); SQLModel.metadata.create_all(e)
sid="fo"+zanzibar.__version__+str(time.time())
st=Store(Session(e),sid,schema="model\n  schema 1.1\ntype user\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user] but not banned\n")
st.add_tuple("user:bob","viewer","doc:1")
armed=[1]
@event.listens_for(e,"commit")
def _c(conn):
    if armed: armed.clear(); pg("stop","-m","immediate")
try: st.add_tuple("user:bob","banned","doc:1")
except Exception as x: print("block failed:",type(x).__name__)
pg("start")
for i in range(3):
    try: print("retry ->",st.add_tuple("user:bob","banned","doc:1")); break
    except Exception as x: print("retry failed:",type(x).__name__)
print(zanzibar.__version__,"live store, bob:",st.check("user:bob","viewer","doc:1"),"set engine:",st.source.check("user:bob","viewer","doc:1"))
print("reopened, bob:",Store(Session(e),sid).check("user:bob","viewer","doc:1"))
