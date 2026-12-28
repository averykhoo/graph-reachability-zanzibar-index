from common import *
import functools
from pathlib import Path
from zanzibar.store import build as sb
fs.load_models()
scale=float(sys.argv[1]); db=Path(D)/f'conf{sys.argv[1]}.db'
if db.exists(): db.unlink()
w=world(scale); eng=engine(db)
c=cpu()
n=base.seed(eng,fs.STORE,gen.schema_text('confluence'),gen.generate(w))
print('seeded',n,'cpu',cpu()-c,flush=True)
c=cpu()
with Session(eng) as s:
    print(fs.GraphSide.build(s,'sets'),flush=True)
    s.commit()
print('build cpu',cpu()-c,'rss',rss(),'db MB',db.stat().st_size/2**20,'small group',small_group(w)[::2],'form',fs.GraphSide.form_of(eng))
