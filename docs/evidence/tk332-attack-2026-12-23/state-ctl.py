"""Instrument control: the state fuzz (2 stores in one db) must go red on the surviving cross-store mutants."""
import subprocess, os
s=open(os.path.dirname(os.path.abspath(__file__))+'/mut.py',encoding='utf8').read().rsplit('\nmain()',1)[0]
exec(s)
for pre in ('S1','S3','S4','S5'):
    name,path,edits=next(m for m in MUT if m[0].startswith(pre))
    orig=open(path,'rb').read(); src=orig.decode('utf8').replace('\r\n','\n')
    for o,w in edits:
        assert src.count(o)==1; src=src.replace(o,w)
    try:
        open(path,'wb').write(src.encode('utf8'))
        p=subprocess.run([PY,A+'/probe/state.py','0','1'],cwd=C,env=dict(os.environ,PYTHONPATH=f'{C};{C}/src',PYTHONDONTWRITEBYTECODE='1'),capture_output=True,text=True)
    finally: open(path,'wb').write(orig)
    e=[x for x in p.stderr.splitlines() if 'Error' in x]
    print(name,'rc',p.returncode,p.stdout.splitlines()[-1],(e or [''])[0][:260],flush=True)
