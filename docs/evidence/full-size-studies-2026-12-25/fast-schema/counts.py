import os, sys, glob, warnings; warnings.simplefilter('ignore'); sys.path.insert(0, os.path.dirname(__file__)); import fuse; from zanzibar.schema import parse_openfga_schema
for f in sorted(glob.glob('tests/fga_schemas/*.fga')) + sorted(glob.glob(os.path.dirname(os.path.abspath(__file__)) + '/*-fold.fga')):
    out = [os.path.basename(f)]
    for z in ('', 'ref'):
        os.environ['ZFS'] = z
        try: c = parse_openfga_schema(open(f).read()).compiled
        except Exception as e: out.append(type(e).__name__); continue
        if c is None or not c.plans: out.append('no boolean'); continue
        g, lv = fuse.groups(c)
        out.append(f"{z or 'now'}: leaf {len(c.leaf_families)}, operands {sum(len(p.leaves) for p in c.plans.values())}, derived {len(c.plans)}, strata {len(c.strata)}, groups {len(set(g.values()))}, group levels {max(lv.values()) + 1}, feeders {sum(map(len, c.target_feeders.values()))}/{sum(map(len, c.tupleset_feeders.values()))}")
    print(' | '.join(out))
