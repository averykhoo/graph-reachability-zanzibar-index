import subprocess,os,sys
T=os.environ['D']+'/sab'; F=T+'/src/zanzibar/graphindex/overlay.py'; src=open(F).read()
G='if state.committed_state or state.expired_attributes:'
S={'no-committed':(G,'if state.expired_attributes:'),'no-expired':(G,'if state.committed_state:'),'and':(G,'if state.committed_state and state.expired_attributes:'),
'expired-flag':(G,'if state.committed_state or state.expired:'),
'only-count-key':(G,"if 'reference_count' in state.committed_state or 'reference_count' in state.expired_attributes:"),
'only-implicit-key':(G,"if 'implicit' in state.committed_state or 'implicit' in state.expired_attributes:"),
'fast-no-implicit':("    values['implicit'] = implicit\n",''),'fast-no-count':("    values['reference_count'] = count\n",''),
'slow-no-implicit':("        set_committed_value(node, 'implicit', implicit)\n",''),
'set_node-not-stored':('        _set_counts(node, total, flag)\n',''),
'was-now-swapped':('self.node_was.setdefault(i, was)','self.node_was.setdefault(i, (total, flag))'),
'was-overwritten':('self.node_was.setdefault(i, was)','self.node_was[i] = was')}
env=dict(os.environ,PYTHONPATH=f'{T}:{T}/src')
try:
  for n,(a,b) in S.items():
    if n in ('no-committed','no-expired'): continue
    assert src.count(a)==1,(n,src.count(a)); open(F,'w').write(src.replace(a,b))
    for t in (['tests/test_tk403_set_counts.py'],['tests/test_tk349_overlay.py','tests/test_tk370_pair_writes.py','-x']):
        if t[-1]=='-x' and n in ('and','expired-flag','only-count-key','only-implicit-key','slow-no-implicit'): continue
        r=subprocess.run(['/root/.venvs/zanzibar/bin/python','-m','pytest','-q','-p','no:cacheprovider',*t],cwd=T,env=env,capture_output=True,text=True)
        print(n,t[0],'rc',r.returncode,r.stdout.strip().splitlines()[-1][:200],[l[:140] for l in r.stdout.splitlines() if l.startswith('FAILED')][:4],flush=True)
finally: open(F,'w').write(src)
