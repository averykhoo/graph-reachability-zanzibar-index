import json, shutil, sys, time
from pathlib import Path
from benchmarks import tk345_closure_blobs as tk
d=Path('/var/tmp/duckf/open200'); d.mkdir(exist_ok=True)
tk.EXTRA_WORLDS['open-200i']=('open',2e-4,1000,None)
w,tuples,base,rs=tk.build_world('open-200i',d)
plan=[j for j in tk.write_plan(w,tuples) if j[0] in ('add_ordinary_issue','add_team_member')]
json.dump(dict(writes=[dict(kind=k,ops=o) for k,i,o,_ in plan if k=='add_team_member']+[dict(kind=k,ops=o) for k,i,o,_ in plan if k=='add_ordinary_issue'][:1]),open(d/'build.json','w'))
print('built',w.counts)
