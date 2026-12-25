"""my breakages: run the repo's own tests for the builder"""
import subprocess,sys,os
W='/tmp/claude-0/s/625499367457/scratchpad/wtchkstream-base'; G=W+'/src/zanzibar/graphindex/'
S=[('A stratum order reversed (order bug itself, other way)','closure_stream.py',"for t, relation in stratum:","for t, relation in reversed(stratum):"),
('B cycle: reader told only if not first','closure_stream.py',"if new == old:\n                continue","if new == old or (state[v][1] and new[0] == old[0]):\n                continue"),
('C ALL bridge omitted when no tuple names relation','closure_stream.py',"if p in direct or self.base[type_name, p] + obj.place in self.exists:","if p in direct:"),
('D add_planes: disjoint shortcut wrong for longer y','closure_stream.py',"if len(x) == 1 and len(y) == 1 and x[0].isdisjoint(y[0]):","if x[0].isdisjoint(y[0]) and len(x) == 1:"),
('E path bound off by a power','closure_stream.py',"if (1 << len(planes)) - 1 <= core.MAX_PATH_COUNT:","if (1 << len(planes)) - 1 <= 2 * core.MAX_PATH_COUNT + 1:"),
('F no note to guard','bulk_build.py',"    note_bulk_load(session, index_store_id)","    pass"),
('G snapshot marker missing','bulk_build.py',"    write_snapshot_marker(session, index_store_id)","    pass"),
('H spread cache keyed by len','closure_stream.py',"got = self.spread.get(id(reached))","got = self.spread.get(len(reached))"),
('I references of derived edges flushed late: lose clear','closure_stream.py',"if seen is None and len(self.counted) >= 4096:\n                self._count_references()","if seen is None and len(self.counted) >= 4096:\n                self.counted.clear()"),
('J undeclared object star admitted','closure_stream.py',"if o_name == '*' and (o_type, rel) not in self.info.object_wildcard_shapes:","if False:"),
('K ids ignore sqlite_sequence','core.py',"if conn.exec_driver_sql(\"select 1 from sqlite_master where name = 'sqlite_sequence'\").first():","if False:"),
('L copy does not escape backslash','core.py',"{'\\\\': r'\\\\', ","{"),
('M spread clear at 4096 dropped / forget wrong','closure_stream.py',"if v < len(self.names) and left[v] == 0:\n            self._forget(v)","if v < len(self.names):\n            self._forget(v)"),
('N times loses shift','closure_stream.py',"(nobody,) * shift + x","(nobody,) * min(shift, 1) + x"),
]
T='tests/test_tk28_streaming_build.py tests/test_bulk_build.py tests/test_reg_tk92_bulk_rel_term.py tests/test_tk111_path_count_bound.py tests/test_outbox_snapshot.py tests/test_tk312_scc_cascade.py'.split()
env=dict(os.environ,PYTHONPATH=f'{W}:{W}/src',PYTHONDONTWRITEBYTECODE='1')
for n,f,o,w in S:
    if len(sys.argv)>1 and n[0] not in sys.argv[1]: continue
    s=open(G+f).read(); assert s.count(o)==1,(n,s.count(o))
    open(G+f,'w').write(s.replace(o,w))
    try:
        # exclude the file's own sabotage tests: they would go red on any edited line
        p=subprocess.run([sys.executable,'-m','pytest','-c','pytest.ini',*T,'-q','-x','-p','no:cacheprovider','-k','not sabotage'],cwd=W,env=env,capture_output=True,text=True)
        l=[x for x in p.stdout.splitlines() if x.startswith('FAILED') or x.startswith('ERROR') or ' passed' in x or 'no tests' in x]
        print(n,'->','RED' if p.returncode else 'GREEN',' | '.join(x[:150] for x in l),flush=True)
    finally: open(G+f,'w').write(s)
