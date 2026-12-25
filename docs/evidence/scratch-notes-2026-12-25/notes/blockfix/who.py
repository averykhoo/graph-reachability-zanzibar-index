import os,sys; sys.argv=['x','0','0']; sys.path[:0]=[os.environ['F'],os.getcwd()]; import runpy
import routes; real=routes.send
def send(w,ops,r): print(w.store_id,r,ops if len(ops)<6 else len(ops)); return real(w,ops,r)
routes.send=send; import fuzz
i=int(os.environ['I']); w=fuzz.W._memory_engine(None); R=fuzz.W.World.rows
def rows(self):
    x=R(self); self.last=x; return x
try: fuzz.case(i,w)
except BaseException as e: print(type(e).__name__,str(e)[:1500])
