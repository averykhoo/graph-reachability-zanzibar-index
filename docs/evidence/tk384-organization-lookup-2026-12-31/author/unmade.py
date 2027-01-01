import warnings; warnings.simplefilter('ignore')
from sqlmodel import SQLModel, Session, create_engine
from zanzibar import Store
from zanzibar.graphindex import pairreads
import tests.test_tk384_self_sets as m
real = pairreads.ids_of_names
def f(s, st, names, t, rel):
    ids, unmade = real(s, st, names, t, rel)
    if names: print('   ', t, rel, sorted(names), 'unmade', sorted(unmade))
    return ids, unmade
pairreads.ids_of_names = f
for name, (text, tuples, *_r) in m.CASES.items():
    e = create_engine('sqlite://'); SQLModel.metadata.create_all(e)
    with Session(e) as s:
        st = Store(s, 'x', schema=text)
        for t in tuples:
            try: st.add_tuple(*t)
            except Exception as x: print('refused', t, x)
        s.commit()
        print(name)
        st.lookup('member', 'team' if name == 'own-object-of-an-ordinary-target' else 'org', '1')
