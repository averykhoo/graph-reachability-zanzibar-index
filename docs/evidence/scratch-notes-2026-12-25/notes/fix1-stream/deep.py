import sys; sys.path.insert(0,'/tmp/claude-0/s/625499367457/scratchpad/notes/chk-stream')
from g import *
from tests.test_tk28_streaming_build import _helpers_schema,rows_of,differences
from zanzibar.store.schema_io import open_graph_index
class W:
    def __init__(self,s,i): self.widx=open_graph_index(s,i,ruleset=parse_openfga_schema(txt))[0]
n=int(sys.argv[1]); txt=_helpers_schema(('inherited','can_view'),'ask')
f=[('...','user','ann','owner','page','p0')]+[('...','page',f'p{i}','parent','page',f'p{i+1}') for i in range(n)]
from zanzibar.setengine.models import RelationTuple
e=create_engine('sqlite://'); SQLModel.metadata.create_all(e)
with Session(e) as s:
    save_schema(s,'src',txt,frozenset())
    for a,b,c,d,g,h in f: s.add(RelationTuple(store_id='src',subject_predicate=a,subject_type=b,subject_name=c,relation=d,object_type=g,object_name=h))
    s.commit(); out=[]
    for i,bulk in (('b',True),('i',False)):
        t=time.time(); build_index(s,'src',index_store_id=i,bulk=bulk); t=time.time()-t
        st=W(s,i)
        try: a=st.widx.check('can_view','page','p0','can_view','page',f'p{n}')
        except RecursionError as x: a='RecursionError'
        print(n,'bulk' if bulk else 'one by one',f'{t:.1f} s','userset at the top:',a,'ann:',st.widx.check('...','user','ann','can_view','page',f'p{n}'),flush=True); out.append(rows_of(s,i))
    print('different rows',len(differences(*out)))
