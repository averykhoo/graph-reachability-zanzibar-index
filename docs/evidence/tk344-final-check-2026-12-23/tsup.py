import sys,warnings,logging,os; warnings.simplefilter("ignore"); logging.disable(50)
from sqlmodel import *; import zanzibar; from zanzibar.store import *
S="type user\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user] but not banned\n"; e=create_engine("sqlite:///tsup.db"); s=Session(e)
Q=("user:bob","viewer","doc:1"); B=("user:bob","banned","doc:1")
if sys.argv[1]=="old":
    SQLModel.metadata.create_all(e); st=Store(s,"a",schema=S,sync=False); st.add_tuple(*Q); st.catch_up(); src=TupleSource(s,"a")
    real=TupleSource._append
    def cut(*a,**k): raise KeyboardInterrupt         # Ctrl-C lands here, once
    TupleSource._append=cut
    try: src.add(*B)
    except KeyboardInterrupt: pass
    TupleSource._append=real; src.add(*B); s.commit(); st.catch_up(); print(zanzibar.__version__,"bob allowed:",st.check(*Q),"lag",st.lag())
else:
    st=Store(s,"a",sync=False); st.catch_up(); print(zanzibar.__version__,"only upgraded: bob allowed:",st.check(*Q),"lag",st.lag(),"| set engine:",st.source.check(*Q)); st.add_tuple(*B); st.catch_up(); print("  written again:",st.check(*Q)); s.commit(); rebuild_index(s,"a"); print("  rebuilt:",Store(Session(e),"a",sync=False).check(*Q))
