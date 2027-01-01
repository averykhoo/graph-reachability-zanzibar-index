import subprocess, shutil, sys, re, os
W='/tmp/claude-0/s/568974596689/scratchpad/wt/tk384'
sel=W+'/src/zanzibar/graphindex/selfsets.py'; wc=W+'/src/zanzibar/graphindex/wildcard.py'
M={
 'per-object':(wc,"        if far and opened(self.idx.session, self.idx.store_id) is None:","        if False:"),
 'no-star-arm':(sel,"            if held:\n                keys.append(('...', pt, '*', 'any'))\n",""),
 'no-own-patch':(sel,"        t, rel = key\n        if t != self.s_type:","        t, rel = key\n        if True:"),
 'one-round':(sel,"                    grew = True\n","                    grew = False\n"),
 'no-subtract':(sel,"return out - self._node(t, node.subtract) if out else out","return out"),
 'first-of-and':(sel,"            for child in node.children[1:]:","            for child in node.children[1:0]:"),
 'no-self-hit':(sel,"            out = out | {self.s_name}\n","            pass\n"),
 'no-seed-nodes':(wc,"            nodes.append(self._get_concrete(r1, s_type, s_name))\n",""),
 'all-stored':(sel,"        elif not self._far(key):","        elif True:"),
 'stored-kept':(wc,"                result.node_ids.difference_update(stored.get((t, rel), ()))\n",""),
}
t=sys.argv[1]; names=sys.argv[2:] or list(M)
for n in names:
    path,a,b=M[n]; src=open(path).read(); assert src.count(a)==1,(n,src.count(a))
    shutil.copy(path, path+'.sabbak')
    try:
        open(path,'w').write(src.replace(a,b))
        r=subprocess.run(['/root/.venvs/zanzibar/bin/python','-m','pytest',t,'-q','-p','no:cacheprovider','--tb=short'],cwd=W,capture_output=True,text=True,timeout=900,env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1'))
        out=r.stdout
        open(f'/tmp/claude-0/s/568974596689/scratchpad/tk384/sab-{n}.log','w').write(out)
        print(n,'rc',r.returncode)
        print('\n'.join(l for l in out.splitlines() if l.startswith(('E ','FAILED')) or 'passed' in l or 'failed' in l)[-1800:] if r.returncode else 'NOT CAUGHT')
    finally:
        shutil.move(path+'.sabbak', path)
