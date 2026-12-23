s=open('fz.py').read()
def r(a,b):
    global s; assert s.count(a)==1,(a,s.count(a)); s=s.replace(a,b)
r("bools = rng.choice([0, .3, .6])","bools = rng.choice([0, .4, .7])")
r("rng.choice([0, 1, 2, 2]))\n    return ts, d","rng.choice([0, 1, 1, 2, 2]))\n    return ts, d")
r("rng.randint(3, 14) if state","rng.randint(6, 22) if state")
open('fz.py','w').write(s)
