import tests.test_tk28_streaming_build as T, random, warnings, sys
from sqlmodel import *
from zanzibar.store import Store,build_index
warnings.simplefilter('ignore')
bad={True:0,False:0}
for bulk in (True,False):
  for seed in range(1,40,2):
    e=create_engine('sqlite://'); SQLModel.metadata.create_all(e); text,owc,facts=T.page_graph(seed); r=random.Random(seed)
    with Session(e) as s:
        have={tuple(t) for t in T.seeded(s,text,owc,facts)}; build_index(s,'src',bulk=bulk); st=Store(s,'src',paranoia='full')
        for _ in range(12):
            t=r.choice(facts)
            try:
                if t in have: st.remove_tuple(*t); have.remove(t)
                else: st.add_tuple(*t); have.add(t)
            except Exception as x: bad[bulk]+=1; print(bulk,seed,type(x).__name__,str(x)[:120]); break
print(bad)
