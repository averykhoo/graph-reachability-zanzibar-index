import subprocess,os,sys,shutil
from pathlib import Path
N=Path(os.environ['N']); R=Path('/tmp/claude-0/s/625499367457/scratchpad/vE9m')
F=R/'benchmarks/atlassian_scale_bench.py'; src=F.read_text()
M=[
('load_max is only the load now',"dict(load=now, load_max=None if now is None else top","dict(load=now, load_max=now",'cell or verdict or load'),
('second page ignores the cursor',"page(first.cursor))[0]","page(None))[0]",'cell_measures'),
('p50 is the minimum',"p50_s=round(statistics.median(times), 5)","p50_s=round(min(times), 5)",'cell_measures or controls_pass'),
('settle_db does nothing',"    with eng.connect().execution_options(isolation_level='AUTOCOMMIT') as c:\n        if eng","    with contextlib.nullcontext() as c:\n        return 0.0\n        if eng",'cell_measures'),
('idle never waits',"while (load1() or 0.0) > MAX_LOAD and","while False and",'not controls_pass'),
('free disk floor ignored',"elif self.disk_floor_mb and","elif False and",'not controls_pass'),
('user:* family write skipped',"timed_ops('one tuple of a user:* family', lambda i: writer.apply([(ops[0], raw(i))])","timed_ops('one tuple of a user:* family', lambda i: writer.apply([])",'cell_measures'),
('bitmap Writer applies nothing in phase_writes',"            phase_writes(writer, w, self.log","            writer.be = type('X', (), dict(add_tuple=lambda s, *a: 10**9, remove_tuple=lambda s, *a: 10**9, watermark=lambda s: 0))()\n            phase_writes(writer, w, self.log",'cell_measures or controls_pass'),
('clock starts after the call',"        n0, t0 = self.stmts.n, time.perf_counter()\n        got = fn()","        n0 = self.stmts.n\n        got = fn()\n        t0 = time.perf_counter()",'controls_pass'),
('translate includes the app part',"plain['p50_s'] - resolve_s, 5)","plain['p50_s'], 5)",'cell_measures'),
]
for name,a,b,k in M:
    assert src.count(a)==1,(name,src.count(a)); F.write_text(src.replace(a,b))
    e=dict(os.environ,PYTHONPATH=f'{R}:{R}/src')
    r=subprocess.run([sys.executable,'-m','pytest','-c','pytest.ini','tests/test_tk334_bitmap_bench.py','-q','-x','-p','no:cacheprovider','-k',f'({k})','--basetemp',str(N/'btm')],cwd=R,env=e,capture_output=True,text=True)
    es=[l for l in r.stdout.splitlines() if l.startswith('E  ')][:1]
    print(name,'rc',r.returncode,(r.stdout.splitlines() or [r.stderr[-300:]])[-1],es,flush=True)
F.write_text(src)
