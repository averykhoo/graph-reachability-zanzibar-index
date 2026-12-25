"""Which interrupts leave SQLite locked after (a) a rollback (b) close, with no garbage collection."""
import gc,sys,os,tempfile,warnings; warnings.simplefilter('ignore')
import tests.test_tk347_interrupted_write as t
from sqlalchemy import text
from sqlmodel import SQLModel, create_engine
from collections import Counter
d=tempfile.mkdtemp(dir=os.environ['TMPD'])
e=create_engine(f'sqlite:///{d}/x.db',connect_args={'timeout':0.05}); SQLModel.metadata.create_all(e)
import sqlite3
for w in ('block','unblock','file'):
    W=t.World(e); W.open(w); seen,_=W.hook.run(W.write); W.close(); out=Counter(); at_names=[]
    for how in ('rollback','close'):
        for at in range(1,len(seen)+1):
            W.ids=t.itertools.count(1000*at+(500000 if how=='close' else 0)+{'block':0,'unblock':10**7,'file':2*10**7}[w])
            gc.collect(); gc.disable()
            try:
                W.open(w); W.hook.run(W.write,at)
                (W.session.rollback if how=='rollback' else W.close)()
                c=sqlite3.connect(f'{d}/x.db',timeout=0.05)
                try: c.execute('begin immediate'); c.rollback()
                except sqlite3.OperationalError: out[how]+=1; at_names.append((how,seen[at-1]))
                c.close(); W.close()
            finally: gc.enable()
            gc.collect()
    print(w,len(seen),dict(out),Counter(at_names).most_common(6),flush=True)
