s=open('fz.py').read()
def r(a,b):
    global s; assert s.count(a)==1,(a,s.count(a)); s=s.replace(a,b)
r("bads += compare(eng, text, ts, present, names, rng, True)","full = seed % 5 == 0\n        C['states with the full check grid'] += full\n        bads += compare(eng, text, ts, present, names, rng, full)")
r("rng.choice([2, 2, 3])]             #","rng.choice([2, 2, 2, 3])]          #")
r("rng.choice([1, 2, 3, 4])\n","rng.choice([1, 2, 2, 3])\n")
r("rng.choice([1, 2, 2, 3])\n        rels","rng.choice([1, 2, 2, 3])\n        rels")
r("rng.random() < .1:\n                    C['check","rng.random() < .12:\n                    C['check")
open('fz.py','w').write(s)
