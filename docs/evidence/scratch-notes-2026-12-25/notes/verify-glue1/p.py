import sys;p=sys.argv[1];s=open(p).read()
s=s.replace("r.choice([[p]] * 9 + [[p, p + ':*']])","r.choice([[p]] * 6 + [[p, p + ':*'], [p + ':*']])")
a="        common = [x for x in rels[ps[0]] if all(x in rels[p] for p in ps)] if ps else []\n"
assert a in s
s=s.replace(a,a+"        if any('*' in x for x in pr): common = [c for c in common if c[0] == 'b']\n")
open(p,'w').write(s)
