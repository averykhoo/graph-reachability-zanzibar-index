# static import closure (AST only; no pytest, nothing of the repo is imported)
import ast,os,subprocess
from collections import defaultdict
root='.'
mods={}
def add(base,prefix=''):
    for d,ds,fs in os.walk(base):
        ds[:]=[x for x in ds if x not in('__pycache__','lean','.lake')]
        for f in fs:
            if f.endswith('.py'):
                p=os.path.join(d,f).replace(os.sep,'/')
                m=(p[4:] if p.startswith('src/') else p)[:-3].replace('/','.')
                if m.endswith('.__init__'): m=m[:-9]
                mods[m]=p
for b in('src/zanzibar','tests','formal/conformance','benchmarks','scripts'): add(b)
if os.path.exists('formal/__init__.py'): mods['formal']='formal/__init__.py'
def deps(m,lazy=True):
    p=mods[m];t=ast.parse(open(p,encoding='utf-8').read());o=set()
    pk=m if p.endswith('__init__.py') else m.rpartition('.')[0]
    for n in ast.walk(t):
        c=[]
        if isinstance(n,ast.Import): c=[a.name for a in n.names]
        elif isinstance(n,ast.ImportFrom):
            b=n.module or ''
            if n.level:
                q=pk.split('.');q=q[:len(q)-n.level+1];b='.'.join(q+([b] if b else []))
            c=[b]+[b+'.'+a.name for a in n.names]
        for x in c:
            # bare imports inside tests/
            for y in (x,'tests.'+x,'scripts.'+x):
                while y:
                    if y in mods: o.add(y)
                    y=y.rpartition('.')[0]
    return o
D={m:deps(m) for m in mods}
def clo(m):
    s=set();st=[m]
    while st:
        x=st.pop()
        if x in s: continue
        s.add(x);st+=D[x]
    return s
T=[m for m in mods if m.rpartition('.')[2].startswith('test_')]
C={m:clo(m) for m in T}
print('test modules',len(T))
R={}
for m in sorted(mods):
    if m.startswith('zanzibar'): 
        r=[t for t in T if m in C[t]];R[m]=len(r);print(m,len(r),'direct',sum(m in D[t] for t in T))
none=[t for t in T if not any(x.startswith('zanzibar') for x in C[t])]
print('tests reaching no zanzibar module',len(none))
for h in ['tests.oracle','tests.parity','tests.wildcard_helpers','formal.conformance.runner','scripts.gate_status']:
    print(h,sum(h in C[t] for t in T))
for h in sorted(m for m in mods if m.startswith('tests.') and not m.split('.')[-1].startswith('test_')): print('  helper',h,sum(h in C[t] for t in T))
