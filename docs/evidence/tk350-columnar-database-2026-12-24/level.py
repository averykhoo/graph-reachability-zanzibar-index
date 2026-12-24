import shutil
from pathlib import Path
from benchmarks import columnar_db_probe as c
import time
base=Path('/tmp/claude-0/s/625499367457/scratchpad/columnar/scoped-1000u-300i/base.sqlite'); p=Path('/var/tmp/duckw/lev.sqlite'); shutil.copyfile(base,p)
w,s,e=c.shipped_writer(p,c.jira_rules(),'FULL')
plan=c.write_plan(base); c.write_plan=lambda b: [x for x in plan if x[0]=='set_level'][:1]
c.run_writes(w.apply,time.process_time,lambda:c.SetIndex.io_mark(None),lambda:None,base,reps=5)
