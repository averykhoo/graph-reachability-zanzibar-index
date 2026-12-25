import sys,json
rows=[json.loads(l) for f in sys.argv[1:] for l in open(f) if l.startswith('{"label')]
for r in rows: print(f"{r['label']:12} {r['db']:6} {r['kind']:22} {r['step']:4} {r['cpu']:7} s {r['st']:6} st edges {r['edges']:6} flips {r['flips']:6} {r.get('digest')}")
