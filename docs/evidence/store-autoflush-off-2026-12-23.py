"""Store on Session(autoflush=False): index answers against the oracle, committed writes only.

Run: PYTHONPATH=.:src python docs/evidence/store-autoflush-off-2026-12-23.py
Found 2026-12-23 by the TK-341 verifier; this is the coordinator's own reproduction."""
import random
import sys
import warnings

from sqlmodel import Session, SQLModel, create_engine

from tests.oracle import Oracle, OracleTuple
from zanzibar.store import Store

warnings.simplefilter('ignore')
S = '''type user
type doc
  relations
    define v: [user, user:*]
    define b: [user, user:*]
    define ok: v but not b
'''


def run(seed, autoflush, sync=True):
    r = random.Random(seed)
    e = create_engine('sqlite://')
    SQLModel.metadata.create_all(e)
    st = Store(Session(e, autoflush=autoflush), 'x', schema=S, sync=sync)
    have, trace = set(), []
    for _ in range(5):
        t = ('...', 'user', r.choice('ab*'), r.choice('vb'), 'doc', 'd')
        op = 'rm' if t in have else 'add'
        trace.append(f'{op} {t[2]} {t[3]}')
        try:
            (st.remove_tuple if op == 'rm' else st.add_tuple)(*t)
            if not sync:
                st.catch_up()
        except Exception as x:
            return trace, f'raised {type(x).__name__}: {str(x).splitlines()[0][:110]}'
        have ^= {t}
        for u in 'abz':
            q = ('...', 'user', u, 'ok', 'doc', 'd')
            want = Oracle(S, [OracleTuple(*h) for h in sorted(have)]).check(*q)
            tok = st.source.watermark()
            got = st.check(*q, at_least=tok)
            if got != want:
                return trace, f'{"STALE ALLOW" if got else "wrong deny"} for {u} (oracle {want}, reopened set engine {st.source.check(*q)})'
    return None


if __name__ == '__main__':
    n = 200
    for autoflush, sync in ((True, True), (False, True), (False, False)):
        bad = [(s, b) for s in range(n) if (b := run(s, autoflush, sync))]
        kinds = {}
        for s, (tr, why) in bad:
            k = why.split(':')[0].split(' for')[0]
            kinds.setdefault(k, []).append((len(tr), s, tr, why))
        print(f'autoflush={autoflush} sync={sync}: {len(bad)}/{n} bad', {k: len(v) for k, v in kinds.items()})
        for v in kinds.values():
            _, s, tr, why = min(v)
            print('   shortest: seed', s, tr, '->', why)
    sys.exit(0)
