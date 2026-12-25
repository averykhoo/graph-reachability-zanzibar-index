"""fold.py IN OUT type#rel ...: the named relations, each read only on its own object, written out where they are used and no longer declared."""
import re, sys
src, out, *fold = sys.argv[1:]; fold = {tuple(x.split('#')) for x in fold}; lines = open(src).read().split('\n'); t = None; defs = {}
for l in lines:
    m = re.match(r'type (\w+)', l); t = m.group(1) if m else t
    m = re.match(r'    define (\w+): (.*)', l)
    if m: defs[t, m.group(1)] = m.group(2)
def inline(t, e):
    def rep(m):
        w = m.group(0); before, after = e[:m.start()], e[m.end():]
        if before.rstrip().endswith(' from') or re.match(r'\s+from\b', after) or '[' in before and ']' not in before[before.rindex('['):] or (t, w) not in fold: return w
        return '(' + inline(t, defs[t, w]) + ')'
    return re.sub(r'\w+', rep, e)
t = None; res = []
for l in lines:
    m = re.match(r'type (\w+)', l); t = m.group(1) if m else t; m = re.match(r'    define (\w+): (.*)', l)
    if m and (t, m.group(1)) in fold: continue
    res.append(f'    define {m.group(1)}: {inline(t, m.group(2))}' if m else l)
open(out, 'w').write('\n'.join(res))
