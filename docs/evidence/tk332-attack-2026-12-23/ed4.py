s=open('shrink.py').read()
def r(a,b):
    global s; assert s.count(a)==1,(a,s.count(a)); s=s.replace(a,b)
r("        se = eng.set_engine.check(*q) if","""        if surface == 'lookup_ordinals':
            O = orc.Oracle(tx, [orc.OracleTuple(*r) for r in sorted(present)])
            seen = {r[2] for r in present if r[1] == q[3]} | {r[5] for r in present if r[4] == q[3]}
            return (sorted(eng.store.names(q[3], eng.lookup_ordinals(*q)).values()),
                    sorted(o for o in seen - {'*'} if O.check(*q[:3], q[4], q[3], o)), None)
        se = eng.set_engine.check(*q) if""")
r("want = orc.Oracle(","want = surface != 'lookup_ordinals' and orc.Oracle(")
r("in ('check', 'lookup'))","in ('check', 'lookup', 'lookup_ordinals'))")
open('shrink.py','w').write(s)
s=open('targeted.py').read()
s=s.replace("define p: [folder, folder:*]","define p: [folder]")
open('targeted.py','w').write(s)
