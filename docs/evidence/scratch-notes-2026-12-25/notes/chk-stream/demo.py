from g import *
from tests.oracle import Oracle,OracleTuple
import itertools
db=sys.argv[1] if len(sys.argv)>1 else 'sqlite://'
def T_(a,b,wrap): return f'''type user
type page
  relations
    define parent: [page]
    define owner: [user]
    define banned: [user]
    define {a}: {b} from parent
    define {b}: (owner or {a}) but not banned
    define request_access: [user] but not {b}
'''
for a,b in itertools.permutations(('inherited','can_view','zview'),2):
    txt=T_(a,b,0); f=[('...','user','ann','owner','page','root'),('...','page','root','parent','page','child'),('...','user','ann','request_access','page','child')]
    e=create_engine(db); SQLModel.metadata.drop_all(e); SQLModel.metadata.create_all(e)
    with Session(e) as s:
        seed(s,'src',txt,frozenset(),f); rep=build_index(s,'src'); st=Store(s,'src')
        o=Oracle(txt,[OracleTuple(*t) for t in f])
        for rel in (a,b,'request_access'):
            print(db[:8],a,b,rep.constructor,rel,'index:',st.check('user:ann',rel,'page:child'),'oracle:',o.check('...','user','ann',rel,'page','child'))
        try: st.verify() if hasattr(st,'verify') else None
        except Exception as x: print(repr(x)[:200])
    e.dispose()
