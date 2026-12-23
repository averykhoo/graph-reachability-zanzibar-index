"""Trace every Python call during reads: which package functions run, how many times, vs object count."""
import sys, collections, warnings, random
warnings.simplefilter('ignore')
sys.path.insert(0, sys.argv[1])
import importlib.util
src = open(sys.argv[1] + '/state.py', encoding='utf8').read().replace("assert 'attack-state' in zanzibar.__file__", '')
ns = {'__name__': 'state'}; exec(compile(src, 'state', 'exec'), ns)
from sqlalchemy import event
def world(n):
    s = ns['db'](); e = ns['BitmapEngine'](s, 'x', ns['S'])
    e.add('...','user','u0','member','group','g0'); e.add('member','group','g0','viewer','folder','f0')
    e.add('...','folder','*','zone','doc','d0'); e.add('...','folder','f0','parent','folder','f1')
    for i in range(n):
        d=f'd{i}'
        e.add(*[('...','user','*'),('member','group','g0'),('member','group','*'),('...','user','u0')][i%4],'viewer','doc',d)
        if i%5==0: e.add('member','group','g0','blocked','doc',d)
        if i%2: e.add('...','folder','f1','parent','doc',d)
    s.commit(); return s,e
for n in (10,100,1000):
    s,e=world(n); calls=collections.Counter(); sql=[0]
    event.listen(s.get_bind(),'before_cursor_execute',lambda *a: sql.__setitem__(0,sql[0]+1))
    def prof(fr,ev,arg):
        if ev=='call':
            f=fr.f_code.co_filename.replace(chr(92),'/')
            if '/zanzibar/' in f: calls[f.split('/zanzibar/')[1]+'::'+fr.f_code.co_name]+=1
    out=[]
    for q in ns['SUBJ']:
        for name,fn in (('check',lambda: e.check(*q,'ok','doc','d3')),('lookup',lambda: e.lookup(*q)),('ordinals',lambda: e.lookup_ordinals(*q,'doc','ok'))):
            sql[0]=0; sys.setprofile(prof)
            try: fn()
            finally: sys.setprofile(None)
            out.append((name,sql[0]))
    m={k:max(c for a,c in out if a==k) for k in ('check','lookup','ordinals')}
    eng={k:v for k,v in calls.items() if k.startswith('setengine/engine')}
    print('objects',n,'max SQL per read',m,'package calls',sum(calls.values()),'SetEngine module calls',eng)
print(sorted({k for k in calls}))
