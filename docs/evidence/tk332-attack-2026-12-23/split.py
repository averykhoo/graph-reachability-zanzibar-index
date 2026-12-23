s=open('targeted.py').read()
i=s.index("for seed, sz in enumerate("); j=s.index("# refusal parity on the read")
assert s.count("e.add(None, ")==1
open('targeted2.py','w').write(s[:i]+s[j:].replace("e.add(None, ","e.add('...', "))
