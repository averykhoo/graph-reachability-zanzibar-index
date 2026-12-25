"""narrow source sabotages, one per joint, against the repo's own tests"""
import subprocess, sys, os
R=os.environ['S']+'/vglue1sab'; F=R+'/src/zanzibar/graphindex/processor.py'; src=open(os.environ['S']+'/vglue1/src/zanzibar/graphindex/processor.py').read()
X=[
('own leaf: only first name kept', "                    if named is not None:\n", "                    if named is not None and not named:\n"),
('computed arm: schedules nothing when scope is named', "                self._schedule(keys, (dep_t, dep_r, obj_name), scope)\n                continue\n", "                self._schedule(keys, (dep_t, dep_r, obj_name), scope if scope is None else set(list(sorted(scope))[:1]))\n                continue\n"),
('derived ttu arm: first name only', "                src, predicate = self._node('...', source[0], obj_name), edge.tupleset_rel\n", "                src, predicate = self._node('...', source[0], obj_name), edge.tupleset_rel\n                for name in self._objects_reached(src, dep_t, cast(str, predicate)):\n                    self._schedule(keys, (dep_t, dep_r, name), scope and set(sorted(scope)[:1]))\n                continue\n"),
('userset grant arm: dropped', "                src, predicate = self._node(source[1], source[0], obj_name), edge.leaf\n", "                continue\n"),
('userset grant arm: names the grant', "                src, predicate = self._node(source[1], source[0], obj_name), edge.leaf\n", "                src, predicate = self._node(source[1], source[0], obj_name), edge.leaf\n                scope = scope and {(source[1], source[0], obj_name)}\n"),
('tupleset feeder: names the parents', "self._schedule(keys, (edge.dependent[0], edge.dependent[1], o_name), None)", "self._schedule(keys, (edge.dependent[0], edge.dependent[1], o_name), {(r.subject_predicate, r.subject_type, r.subject_name) for r in rows if (r.object_type, r.object_predicate, r.object_name) == (o_type, o_pred, o_name)})"),
('untainted target feeder: scope lost', "or (o_type, o_pred) in self.compiled.target_feeders):", "or False):"),
('star parent source: named not everyone', "create=False), None)):", "create=False), scope)):"),
('star parent source: omitted', "                        (self.widx._w_node(o_type, '...', 'any', create=False), None)):", "                        ):"),
('bump: neg difference only', "changed = (neg ^ old_neg) | (upos ^ old_upos)", "changed = (neg ^ old_neg)"),
('bump: only newly excluded', "changed = (neg ^ old_neg) | (upos ^ old_upos)", "changed = (neg - old_neg) | (upos ^ old_upos)"),
('bump: star change ignored', "if stars == old_stars and len(changed)", "if len(changed)"),
('bump: dead ids skipped, not everyone', "            if len(nodes) == len(changed):\n", "            if True:\n"),
('userset without node is named', "return s[0] == '...' or self._node(*s) is not None", "return True"),
('star is a person', "        if s[2] == '*':\n            return False\n        return s[0]", "        return s[0]"),
('userset-storage own leaf named', "                if fam.kind == 'userset-storage' and s[0] != '...':", "                if False:"),
('dead id rescan (arm A) dropped', "                    self._schedule(keys, ref_key, None)", "                    pass"),
('barrier off', "        if s_node is None and (neg or upos) and self", "        if False and self"),
('merge: replace instead of union', "        both = have | scope ", "        both = set(scope) "),
('limit off: huge', "SCOPE_LIMIT = 64", "SCOPE_LIMIT = 10**9"),
('settle pass scoped', "changed = tuple(k for k in settle_keys if self.reconcile(*k))", "changed = tuple(k for k in settle_keys if (self.reconcile(*k) if leftover[k] is None else any([self.reconcile_subject(*k, s) for s in sorted(leftover[k])])))"),
('whole object everywhere', "        if scope is None:\n            keys[key] = None\n            return\n", "        if True:\n            keys[key] = None\n            return\n"),
]
sel=[int(a) for a in sys.argv[1:]] or range(len(X))
env=dict(os.environ, PYTHONPATH=R+':'+R+'/src')
for i in sel:
    n,a,b=X[i]; assert src.count(a)==1,(n,src.count(a)); open(F,'w').write(src.replace(a,b))
    p=subprocess.run([os.environ['PY'],'-m','pytest','-c','pytest.ini','-q','-p','no:cacheprovider','--tb=no',*[f'tests/{x}' for x in ('test_tk349_named_scopes.py','test_tk349_scope_counts.py','test_tk349_dead_node_barrier.py','test_tk349_scope_fuzz.py','test_processor.py')]],cwd=R,env=env,capture_output=True,text=True)
    L=p.stdout.splitlines(); fails=[l[7:] for l in L if l.startswith('FAILED')]
    print(i,n,'|',L[-1] if L else p.stderr[-200:],'|',' ; '.join(f.split('::',1)[-1][:70] for f in fails[:3]),flush=True)
open(F,'w').write(src)
