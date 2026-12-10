"""TK-322 census: how often do the schema generators draw each mixed-union signature?

Signatures are over the parsed-AST expression tree (my own taxonomy, as in
``docs/tk311-openfga-samples-survey-2026-12-05.md`` section 1): a union is FLATTENED, the
``Direct`` arms of a union are merged and reduced to the restriction kinds they carry
(``u`` plain type, ``s`` userset ``T#p``, ``w`` ``T:*``), ``C`` computed, ``T`` TTU.
Example: ``U(C,D{u},T)`` is ``[user] or owner or editor from parent``.

Run (repo root)::

    python scripts/tk322_mixed_union_census.py [--n N] [--sabotage]

``--sabotage`` sets ``MIXED_UNIONS = False`` in both generator modules; every target
signature must then read 0. Exit 0 only when (normal run) every target is drawn by BOTH
generators, or (``--sabotage``) none is.
"""
from __future__ import annotations

import argparse
import collections
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / 'src')]

from zanzibar.schema import Computed, Direct, TTU, Union  # noqa: E402

# the survey's "never drawn" list (section 3.2) plus U(C,D{u},T) and D{s,u,w} (the latter
# is a plain Direct, not a union, so it is reported but not required)
# the survey's "never drawn" list (section 3.2) plus U(C,D{u},T); D{s,u,w} alone is a plain
# Direct, not a union, so it is not a target here (the U(C,D{s,u,w}) forms carry it)
TARGETS = ('U(C,D{u},T)', 'U(C,D{s,u},T)', 'U(C,D{s,u,w},T)', 'U(C,D{s,u})',
           'U(C,D{s},T)', 'U(D{s,u},T)', 'U(C,D{s,u,w})')


def signature(e) -> str | None:
    """``U(...)`` signature of a Union whose children are ALL leaves (Direct / Computed /
    TTU), else None. A union nested in a union is NOT flattened: the binary
    ``Union((a, b))`` the old generators draw can reach 3 arms only by nesting, and the
    survey's zero counts are for a flat n-ary union node. Each ``Direct`` arm is reduced to
    the restriction kinds it carries (``u`` plain, ``s`` userset, ``w`` wildcard), so
    ``D{s,u}`` is ONE Direct carrying ``[user, doc#r]``; duplicate arms collapse and arms
    sort (C, then the D's, then T)."""
    if not isinstance(e, Union):
        return None
    cs, ds, ts = set(), set(), set()
    for a in e.children:
        if isinstance(a, Direct):
            kinds = {('w' if r.wildcard and r.predicate == '...' else
                      's' if r.predicate != '...' else 'u') for r in a.restrictions}
            ds.add('D{' + ','.join(k for k in 'suw' if k in kinds) + '}')
        elif isinstance(a, Computed):
            cs.add('C')
        elif isinstance(a, TTU):
            ts.add('T')
        else:
            return None
    return 'U(' + ','.join(sorted(cs) + sorted(ds) + sorted(ts)) + ')'


def census_sweep(n: int):
    from tests import test_hypothesis as th
    c = collections.Counter()
    for ast in th._sweep_schema_asts(n=n, seeds=(7, 19, 31)):
        for (_t, _r), e in ast.items():
            s = signature(e)
            if s:
                c[s] += 1
    return c


def census_swarm(n: int):
    from hypothesis import HealthCheck, given, settings
    from tests import genswarm as gs
    c = collections.Counter()

    @settings(max_examples=n, database=None, derandomize=True, deadline=None,
              suppress_health_check=list(HealthCheck))
    @given(gs.swarm_schema_asts())
    def run(ast):
        for e in ast.values():
            s = signature(e)
            if s:
                c[s] += 1
    run()
    return c


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--n', type=int, default=1000, help='draws per seed (sweep) / examples (swarm)')
    ap.add_argument('--swarm-n', type=int, default=None, help='swarm examples (default: --n)')
    ap.add_argument('--sabotage', action='store_true')
    a = ap.parse_args(argv)
    from tests import genswarm as gs, test_hypothesis as th
    if a.sabotage:
        th.MIXED_UNIONS = False
        gs.MIXED_UNIONS = False
    ok = True
    for name, fn in (('_sweep_schema_asts', census_sweep), ('swarm_schema_asts', census_swarm)):
        c = fn(a.swarm_n or a.n if fn is census_swarm else a.n)
        print(f'== {name} (n={a.swarm_n or a.n if fn is census_swarm else a.n}, sabotage={a.sabotage}) ==')
        for t in TARGETS:
            print(f'  {t:20s} {c[t]}')
        got = all(c[t] > 0 for t in TARGETS)
        none = all(c[t] == 0 for t in TARGETS)
        ok &= none if a.sabotage else got
    print('VERDICT:', 'OK' if ok else 'RED')
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
