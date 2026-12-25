import subprocess, sys, os
R=os.environ['S']+'/recheck1-glue2-sab'; O=os.environ['S']+'/recheck1-glue2'; Z='src/zanzibar/'
P,C,W,K=(Z+x for x in ('graphindex/processor.py','graphindex/core.py','graphindex/wildcard.py','schema/compiler.py'))
last="            shape in stars and s_id not in neg for stars, neg in ops.starred)"
rem="                cache.setdefault((n.predicate, n.type, n.name, n.wildcard), n)"
X=[
('neg pooled',P,last,"            shape in stars for stars, neg in ops.starred) and not any(s_id in neg for stars, neg in ops.starred)"),
('stars and neg paired wrongly: any stars, not excluded by all',P,last,"            shape in stars for stars, _ in ops.starred) and any(s_id not in neg for _, neg in ops.starred)"),
('barrier off',P,"        if gone and (ctx.own[1] or ctx.own[2]) and self","        if False and self"),
('barrier for bare only',P,"        gone = [s for s, n in ctx.subjects.items() if n is None]","        gone = [s for s, n in ctx.subjects.items() if n is None and s[0] == '...']"),
('barrier for usersets only',P,"        gone = [s for s, n in ctx.subjects.items() if n is None]","        gone = [s for s, n in ctx.subjects.items() if n is None and s[0] != '...']"),
('barrier looks at neg only',P,"        if gone and (ctx.own[1] or ctx.own[2]) and","        if gone and ctx.own[1] and"),
('remember nodes off',C,rem,"                pass"),
('limit 10**6',C,"IDS_PER_STATEMENT = 900","IDS_PER_STATEMENT = 10**6"),
('limit 1100',C,"IDS_PER_STATEMENT = 900","IDS_PER_STATEMENT = 1100"),
('compiler TTU-target refusal off',K,"                    if (restr.type, ttu.target_rel) in shapes:","                    if False:"),
('compiler derived refusal off',K,"        if (t, r) in tainted:\n            # REFUSED SHAPE (decision-15 family): an object-wildcard","        if False:\n            # REFUSED SHAPE (decision-15 family): an object-wildcard"),
('own edge holders not listed',P,"        recorded = set(self.edge_holders)\n","        recorded = set()\n"),
('operand residue ids not listed',P,"                    recorded |= neg | upos\n","                    recorded |= neg\n"),
('star nodes not read for names',P,"if (*s, '') in ids} | star_ids.keys())","if (*s, '') in ids})"),
('userset found in operand edges',P,"(ops.edges if s[0] == '...' else ops.upos)","(ops.edges | ops.upos)"),
('covered person keeps the edge',P,"                want = should and not covered\n","                want = should\n"),
('residues: only first chunk',W,"        for i in range(0, len(ids), core.IDS_PER_STATEMENT):","        for i in range(0, min(1, len(ids)), core.IDS_PER_STATEMENT):"),
]
sel=[int(a) for a in sys.argv[1:]] or range(len(X))
env=dict(os.environ, PYTHONPATH=R+':'+R+'/src')
T=os.environ.get('TESTS','test_tk349_set_evaluation.py test_reg14_residue_gc_elision.py test_tk349_dead_node_barrier.py test_tk349_named_scopes.py test_tk349_scope_counts.py test_tk349_scope_fuzz.py test_processor.py').split()
for i in sel:
    n,f,a,b=X[i]; src=open(O+'/'+f).read()
    if src.count(a)!=1: print(i,n,'COUNT',src.count(a),flush=True); continue
    open(R+'/'+f,'w').write(src.replace(a,b))
    p=subprocess.run([*os.environ['PY'].split(),'-m','pytest','-c','pytest.ini','-q','-p','no:cacheprovider','--tb=line','-rf',*['tests/'+x for x in T]],cwd=R,env=env,capture_output=True,text=True)
    open(R+'/'+f,'w').write(src)
    L=p.stdout.splitlines(); fails=[l[7:] for l in L if l.startswith('FAILED')]
    print(i,n,'|',L[-1] if L else p.stderr[-200:],'|',' ; '.join(x.split('::',1)[-1][:170] for x in fails[:4]),flush=True)
