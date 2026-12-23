# REAL signals (KeyboardInterrupt) at random moments inside the write; retry without session.rollback()
import warnings,logging,random,signal,collections,tempfile,time; warnings.simplefilter("ignore"); logging.disable(50); signal.signal(signal.SIGALRM,signal.default_int_handler)
from sqlmodel import *; import zanzibar; from zanzibar import Store
S="type user\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user] but not banned\n"
C=collections.Counter(); random.seed(5); d=tempfile.mkdtemp(dir=".")
for i in range(150):
    e=create_engine(f"sqlite:///{d}/{i}.db",connect_args={"timeout":.2}); SQLModel.metadata.create_all(e)
    s=Session(e); st=Store(s,"s",schema=S); st.add_tuple("user:bob","viewer","doc:1"); hit=False
    try: signal.setitimer(signal.ITIMER_REAL,random.uniform(.0002,.02)); st.add_tuple("user:bob","banned","doc:1"); signal.setitimer(signal.ITIMER_REAL,0)
    except BaseException: hit=True
    if not hit: C["no hit"]+=1; continue
    try: st.add_tuple("user:bob","banned","doc:1"); r="retry ok"
    except Exception as x: r=type(x).__name__
    try: s.close()
    except Exception: pass
    s.invalidate(); e.dispose()
    try: C[r,"bob ALLOWED" if Store(Session(e),"s").check("user:bob","viewer","doc:1") else "denied"]+=1
    except Exception as x: C["reopen "+type(x).__name__]+=1
print(zanzibar.__version__,dict(C))
