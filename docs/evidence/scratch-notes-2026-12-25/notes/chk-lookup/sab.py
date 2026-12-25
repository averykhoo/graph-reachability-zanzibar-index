"""my weakenings, in the checker's own worktree; restored from git show after each"""
import subprocess, sys, os, time
T='/tmp/claude-0/s/625499367457/scratchpad/chk-lookup'; PY='/tmp/claude-0/s/625499367457/scratchpad/v313/bin/python'
W='src/zanzibar/graphindex/wildcard.py'; C='src/zanzibar/graphindex/core.py'
S={
 'honest':(W,'',''),
 'last_attempt_kept':(W,'                return result\n        return answer(self)\n\n    def _position','                return result\n        return result\n\n    def _position'),
 'position_after_only':(W,'            if self._position() == before:','            before = self._position()\n            if self._position() == before:'),
 'star_usersets_not_kept':(W,"self._reach['to', object_id] = set(nodes)","self._reach['to', object_id] = {i for i, n in nodes.items() if n.wildcard == ''}"),
 'markers_lost':(W,"(n.type, n.predicate, n.wildcard) for n in found if n.wildcard != ''}))","(n.type, n.predicate, n.wildcard) for n in found if False}))"),
 'object_star_lost':(W,"if (t, r) in self.schema_info.object_wildcard_shapes]).values())","if False]).values())"),
 'some_known_is_enough':(W,"if reach is not None and s_pred != '...' and all(\n                ('from', a) in reach or ('to', b) in reach for a, b in keys):\n            return any(b in reach['from', a] if ('from', a) in reach else a in reach['to', b]","if reach is not None and s_pred != '...' and any(\n                ('from', a) in reach or ('to', b) in reach for a, b in keys):\n            return any(b in reach['from', a] if ('from', a) in reach else a in reach.get(('to', b), ())"),
 'first_chunk_only':(C,"        for i in range(0, len(want), IDS_PER_STATEMENT):\n            for object_id, node in","        for i in range(0, min(1, len(want)), IDS_PER_STATEMENT):\n            for object_id, node in"),
 'parents_plain_lost':(W,"                        plain.append((target, pt, pn))","                        pass"),
 'leaf_filter_lost':(W,"if (n.type, n.predicate) not in self.schema_info.leaf_families]","]"),
 'from_only_first':(W,"            self._reach['from', persisted_id(node)] = reachable","            self._reach['from', persisted_id(node)] = set(sorted(reachable)[:3])"),
}
def main():
    tests='tests/test_tk349_lookup_once.py tests/test_tk138_userset_self_relation.py tests/test_tk312_scc_solve.py tests/test_tk304_undeclared_userset_listing.py tests/test_lookup_oracle.py'.split()
    for name in sys.argv[1:] or S:
        f,a,b=S[name]; p=f'{T}/{f}'; src=open(p).read(); t0=time.time()
        if a: assert src.count(a)==1,(name,src.count(a))
        try:
            if a: open(p,'w').write(src.replace(a,b))
            globals()['red']=0
            for t in tests if not os.environ.get('CMD') else [None]:
                if t and 'oracle' in t and globals()['red']: continue
                cmd=[PY]+(os.environ['CMD'].split() if t is None else ['-m','pytest','-c','pytest.ini',t,'-q','-p','no:cacheprovider','--tb=no','--maxfail=4'])
                r=subprocess.run(cmd,cwd=T,env=dict(os.environ,PYTHONPATH=f'{T}:{T}/src',PYTHONDONTWRITEBYTECODE='1'),capture_output=True,text=True)
                L=r.stdout.strip().splitlines(); globals()['red']=globals()['red'] or r.returncode
                print(f'== {name} | {t} rc={r.returncode} {' ~ '.join(L[-2:])[:320] if L else r.stderr[-300:]}',*[l[:200] for l in L if l.startswith(('FAILED','STALE','MIXED','ORACLE','SP','NEXT'))][:4],sep='\n   ',flush=True)
        finally: open(p,'w').write(src)
        print(round(time.time()-t0),'s',flush=True)
main()
