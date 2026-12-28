"""Compare dumps of ``stranger.py`` with each other and with the oracle.

    compare.py ORACLE.py  LABEL=dump.json ...
"""
import importlib.util
import json
import sys

sys.path.insert(0, __file__.rsplit('/', 1)[0])

spec = importlib.util.spec_from_file_location('oracle', sys.argv[1])
oracle = importlib.util.module_from_spec(spec)
sys.modules['oracle'] = oracle
spec.loader.exec_module(oracle)
SCHEMA = open(__file__.rsplit('/', 1)[0] + '/stranger.py').read().split('SCHEMA = """')[1].split('"""')[0]


def split(s):
    head, _, pred = s.partition('#')
    t, _, n = head.partition(':')
    return pred or '...', t, n


bad_total = 0
for arg in sys.argv[2:]:
    label, path = arg.split('=', 1)
    d = json.load(open(path))
    ref = oracle.Oracle(SCHEMA, [oracle.t(*split(s), r, *split(o)[1:]) for s, r, o in d['tuples']])
    want = {}
    for key in d['checks']:
        s, r, o = key.split(' ')
        want[key] = ref.check(*split(s), r, *split(o)[1:])
    forward = {s: sorted(f'{k.split(" ")[1]} {k.split(" ")[2]}' for k, v in want.items()
                         if v and k.split(' ')[0] == s) for s in d['lookup']}
    backward = {k: sorted(s.split(' ')[0] for s, v in want.items() if v and s.split(' ', 1)[1] == k)
                for k in d['lookup_reverse']}
    wrong = [k for k in want if want[k] != d['checks'][k]]
    wrong_f = [s for s in forward if forward[s] != d['lookup'][s]]
    wrong_b = [k for k in backward if backward[k] != d['lookup_reverse'][k]]
    bad_total += len(wrong) + len(wrong_f) + len(wrong_b)
    print(f'{label:34s} ({d["version"]}): {len(wrong)} of {len(want)} checks differ from the oracle '
          f'({sum(d["checks"][k] for k in wrong)} of them ALLOW), {len(wrong_f)} of {len(forward)} '
          f'lookups, {len(wrong_b)} of {len(backward)} reverse lookups')
    for k in (wrong_f[:2] + wrong_b[:2]):
        got = d['lookup'].get(k, d['lookup_reverse'].get(k))
        exp = forward.get(k, backward.get(k))
        print('      ', k, 'extra', sorted(set(got) - set(exp))[:4], 'missing', sorted(set(exp) - set(got))[:4])
print('differences in all:', bad_total)
