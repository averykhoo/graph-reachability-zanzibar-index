s=open('fz.py').read()
def r(a,b):
    global s; assert s.count(a)==1,(a,s.count(a)); s=s.replace(a,b)
r("def subjects(ts,", '''READS = ('ordinal', 'mentions', 'population', 'next_ordinal', 'subj_rows', 'generation', 'names')


def memo_reads(store):
    """Between writes the store's reads are pure: memoise them so the full check grid is
    affordable. Every 10th seed runs without this. Undone before the next write."""
    for m in READS:
        def wrap(f=getattr(store, m), seen={}, m=m):
            memo = {}

            def g(*a):
                k = tuple(x if x is None or isinstance(x, (str, int)) else tuple(x) for x in a)
                if k not in memo:
                    memo[k] = f(*(k if m in ('subj_rows', 'names') else a))
                got = memo[k]
                return store.ops.new(got) if m == 'population' else dict(got) if isinstance(got, dict) else got
            return g
        setattr(store, m, wrap())


def unmemo(store):
    for m in READS:
        store.__dict__.pop(m, None)


def subjects(ts,''')
r("full = seed % 4 == 0\n        C['states with the full check grid'] += full\n        bads += compare(eng, text, ts, present, names, rng, full)",
"""memo = seed % 10 != 0
        C['states compared with every read going to SQL'] += not memo
        if memo:
            memo_reads(eng.store)
        bads += compare(eng, text, ts, present, names, rng, True)
        unmemo(eng.store)""")
r("seen={}, m=m","m=m")
open('fz.py','w').write(s)
