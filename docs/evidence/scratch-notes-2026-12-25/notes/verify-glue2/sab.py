import subprocess, sys, os
R=os.environ['S']+'/vglue2sab'; G=R+'/src/zanzibar/graphindex/'
SRC={f:open(os.environ['S']+'/vglue2/src/zanzibar/graphindex/'+f).read() for f in ('processor.py','core.py','wildcard.py')}
X=[
('upos of operands not lifted into the subjects','processor.py',"                    recorded |= neg | upos\n","                    recorded |= neg\n"),
('own recorded subjects not listed','processor.py',"            recorded |= self.own[1] | self.own[2]\n","            pass\n"),
('own edge holders not listed','processor.py',"        recorded = set(self.edge_holders)\n","        recorded = set()\n"),
('neg pooled over parents (excluded by one = excluded by all)','processor.py',"            shape in stars and s_id not in neg for stars, neg in ops.starred)","            shape in stars for stars, neg in ops.starred) and not any(s_id in neg for stars, neg in ops.starred)"),
('star wildcard node of the shape not read for names','processor.py',"            {ids[(*s, '')] for s in names if (*s, '') in ids} | star_ids.keys())","            {ids[(*s, '')] for s in names if (*s, '') in ids})"),
('star parent shape rule dropped','processor.py',"(s[1] in ops.star_types or (s[1], s[2]) in ops.names)","((s[1], s[2]) in ops.names)"),
('star parent shape missing from stars','processor.py',"return ops.stars() | {(t, target) for t in ops.star_types}","return ops.stars()"),
('stored grant itself no member','processor.py',"return (s[0] == p and (s[1], s[2]) in ops.names) or self._member(ops, s)","return self._member(ops, s)"),
('barrier off','processor.py',"        if gone and (ctx.own[1] or ctx.own[2]) and self","        if False and self"),
('gone userset escalation off','processor.py',"        if any(s[0] != '...' for s in gone):","        if False:"),
('answers taken after the residue write (named: stale seen set)','processor.py',"stars, seen = old_stars, set(ctx._ids.values())","stars, seen = old_stars, set()"),
('covered subject keeps its edge','processor.py',"                want = should and not covered\n","                want = should\n"),
('removals of edges skipped','processor.py',"                    edges.append((s, want))","                    if want: edges.append((s, want))"),
('no promotion on record','processor.py',"            if sp != '...' and n.implicit:\n                self.idx.node(sp, st, sn, create_if_missing=False, implicit=False)\n\n        # (3)","\n        # (3)"),
('bridges of an interned node missing','processor.py',"                self.widx._ensure_bridges(n)\n            # (2b)","            # (2b)"),
('changed flag ignores edges','processor.py',"        return residue_changed or bool(edges)\n","        return residue_changed\n"),
('closure rows: second object chunk lost','core.py',"        for i in range(0, len(objects), n_objects):","        for i in range(0, min(len(objects), n_objects), n_objects):"),
('closure rows: second subject chunk lost','core.py',"            for j in range(0, len(subjects), n_subjects):","            for j in range(0, min(len(subjects), n_subjects), n_subjects):"),
('residue read not cached-invalidated: keep empty as cached','wildcard.py',"            cache[k] = rows.get(k, (frozenset(), (), ()))","            cache[k] = rows.get(k, (frozenset(), (), ())); cache.setdefault(('x',) + k[1:], cache[k])"),
('node cache: dead node remembered as alive','core.py',"                cache.setdefault((n.predicate, n.type, n.name, n.wildcard), n)","                cache[(n.predicate, n.type, n.name, n.wildcard)] = n"),
('remember nodes off','core.py',"                cache.setdefault((n.predicate, n.type, n.name, n.wildcard), n)","                pass"),
('object-star node not read','processor.py',"                      if (t, r) in proc.widx.schema_info.object_wildcard_shapes}","                      if False}"),
('chunk constant removed','core.py',"IDS_PER_STATEMENT = 900","IDS_PER_STATEMENT = 10**6"),
('gc of usersets on named pass off','processor.py',"if new_stars is not None or nid in usersets:","if new_stars is not None:"),
('direct flag ignored for own edges','processor.py',"if o_id == own_id and direct > 0:","if o_id == own_id:"),
('two same-kind leaves share operands','processor.py',"                self._leaves[spec.kind, node.target_rel, node.tupleset_rel,\n                             node.parent_types] = _Operands(","                self._leaves[spec.kind, node.target_rel, node.tupleset_rel,\n                             node.parent_types] = self._leaves.get((spec.kind, node.target_rel, node.tupleset_rel, node.parent_types)) or _Operands("),
]
sel=[int(a) for a in sys.argv[1:]] or range(len(X))
env=dict(os.environ, PYTHONPATH=R+':'+R+'/src')
T=os.environ.get('TESTS','test_tk349_set_evaluation.py test_tk349_named_scopes.py test_tk349_dead_node_barrier.py test_tk349_scope_counts.py test_tk349_scope_fuzz.py test_processor.py').split()
for i in sel:
    n,f,a,b=X[i]; src=SRC[f]
    if src.count(a)!=1: print(i,n,'COUNT',src.count(a)); continue
    open(G+f,'w').write(src.replace(a,b))
    p=subprocess.run([os.environ['PY'],'-m','pytest','-c','pytest.ini','-q','-p','no:cacheprovider','--tb=no','-rf',*['tests/'+x for x in T]],cwd=R,env=env,capture_output=True,text=True)
    open(G+f,'w').write(src)
    L=p.stdout.splitlines(); fails=[l[7:] for l in L if l.startswith('FAILED')]
    print(i,n,'|',L[-1] if L else p.stderr[-200:],'|',' ; '.join(x.split('/',1)[-1][:150] for x in fails[:3]),flush=True)
