"""Sabotage sweep on the PRIVATE attack copy. One mutant at a time, restored in `finally` and
verified byte-equal. `red` only if pytest's tail says 'failed'. usage: mut.py <out> [name prefixes]"""
import os
import re
import subprocess
import sys

A = 'C:/Users/user/PycharmProjects/graph-reachability-zanzibar-index/.scratch/tk332/attack-state'
C = A + '/copy'
PY = 'C:/Users/user/anaconda3/envs/graph-reachability-zanzibar-index/python.exe'
EV = C + '/src/zanzibar/bitmapengine/evaluator.py'
EN = C + '/src/zanzibar/bitmapengine/engine.py'
ST = C + '/src/zanzibar/bitmapengine/storage.py'
SUITES = {'storage': ['tests/test_bitmap_storage.py'],
          'evaluator': ['tests/test_bitmap_evaluator.py'],
          'parity-scripted': ['tests/test_bitmap_engine_parity.py', '-k', 'not seeded_walk and not hypothesis']}

WHERE_E = 't.c.store_id == self.store_id, t.c.type == entity_type'
MUT = [
    # 7.3 item 1
    ('1 but-not per userset route', EV, [
        ('            base = self._eval(expr.base, t, rel)\n',
         '            if getattr(self, "_only", None) is None:\n'
         '                routes = [None] + [(k, i) for k, m in list(self.F.items()) for i in m.pos]\n'
         '                out = ms.empty(self.ops)\n'
         '                for route in routes:\n'
         '                    self._only = (route,)\n'
         '                    try:\n'
         '                        out = self._union(out, self._eval(expr, t, rel))\n'
         '                    finally:\n'
         '                        self._only = None\n'
         '                return out\n'
         '            base = self._eval(expr.base, t, rel)\n'),
        ('        if concrete:\n            out = self._union(out, self._image(fam, source))\n',
         '        if concrete:\n'
         '            only = getattr(self, "_only", None)\n'
         '            if only is None or fam[3] == "...":\n'
         '                out = self._union(out, self._image(fam, source))\n'
         '            elif only[0] is not None and only[0][0] == source:\n'
         '                out = self._union(out, self._row(fam, only[0][1]))\n')]),
    # item 2, direct star row
    ('2a star row dropped for a subject that has its own ordinal', EV, [
        ("                if r.wildcard:\n", "                if r.wildcard and self.s_ord is not None:\n                    pass\n                elif r.wildcard:\n")]),
    ('2b star row dropped for a never-mentioned subject', EV, [
        ("                if r.wildcard:\n", "                if r.wildcard and self.s_ord is None:\n                    pass\n                elif r.wildcard:\n")]),
    ('2c POP: no witness needed at all', EV, [
        ('        if star and ((self.s_type, self.s_pred) == source or self.mentioned(source)):', '        if star:')]),
    ('2d POP: own ghost object witnesses (members, not mentioned)', EV, [
        ('or self.mentioned(source)):', 'or self.members(source)):')]),
    ('2e POP: a once-mentioned ghost still witnesses', EV, [
        ('self.own_is_mentioned = store.mentions(s_type, s_name) > 0', 'self.own_is_mentioned = store.ordinal(s_type, s_name) is not None')]),
    ('2f POP: population() counts ghosts', ST, [
        ("t.c.type == entity_type,\n                                      t.c.mentions > 0))", "t.c.type == entity_type))")]),
    # item 4
    ('4a remove skips the obj half', ST, [
        ('        self._flip(OBJ, (o_type, relation, o_ord, s_type, s_pred), s_ord, add=False)\n', '')]),
    ('4b remove skips the obj half for a star subject only', ST, [
        ('        self._flip(OBJ, (o_type, relation, o_ord, s_type, s_pred), s_ord, add=False)\n',
         '        if s_ord != STAR:\n            self._flip(OBJ, (o_type, relation, o_ord, s_type, s_pred), s_ord, add=False)\n')]),
    ('4c remove skips the obj half for a star object only', ST, [
        ('        self._flip(OBJ, (o_type, relation, o_ord, s_type, s_pred), s_ord, add=False)\n',
         '        if o_ord != STAR:\n            self._flip(OBJ, (o_type, relation, o_ord, s_type, s_pred), s_ord, add=False)\n')]),
    # item 7
    ('7a split at (v + 1) >> 16', ST, [('blocks.setdefault(v >> 16, []).append(v)', 'blocks.setdefault((v + 1) >> 16, []).append(v)')]),
    ('7b seg labels one too high', ST, [('blocks.setdefault(v >> 16, []).append(v)', 'blocks.setdefault((v >> 16) + 1, []).append(v)')]),
    ('7c threshold off by one', ST, [('_portable_size(values) <= threshold', '_portable_size(values) < threshold')]),
    ('7d the last value of a full block is lost', ST, [('for v in values:                                # ``values`` is sorted\n', 'for v in values:\n        if v & 0xFFFF == 0xFFFF:\n            continue\n')]),
    # item 8
    ('8a check from SetEngine', EN, [('return self.evaluator.check(s_pred,', 'return self.set_engine.check(s_pred,')]),
    ('8b check asks SetEngine only when L0 says no', EN, [
        ('return self.evaluator.check(s_pred, subject_type, subject_name, relation,\n                                    object_type, object_name)',
         'return self.evaluator.check(s_pred, subject_type, subject_name, relation,\n                                    object_type, object_name) or self.set_engine.check(\n            s_pred, subject_type, subject_name, relation, object_type, object_name)')]),
    ('8c check from SetEngine unless the view is empty', EN, [
        ('return self.evaluator.check(s_pred,',
         'if self.store.epoch():\n            return self.set_engine.check(s_pred, subject_type, subject_name, relation, object_type, object_name)\n        return self.evaluator.check(s_pred,')]),
    ('8d lookup markers from SetEngine', EN, [
        ('            if got.stars:\n', '            if (t, rel) in self.set_engine.lookup(s_pred, subject_type, subject_name).markers:\n')]),
    # state, beyond 7.3
    ('S1 rebuild() deletes every store of the database', ST, [
        ('delete(_table(model)).where(_table(model).c.store_id == sid)', 'delete(_table(model))')]),
    ('S2 bitmap rows read across stores', ST, [('return and_(t.c.store_id == self.store_id, *[', 'return and_(*[')]),
    ('S3 names() across stores', ST, [
        ('q = select(t.c.ordinal, t.c.name).where(\n                t.c.store_id == self.store_id, ', 'q = select(t.c.ordinal, t.c.name).where(\n                ')]),
    ('S4 population() across stores', ST, [
        ('select(t.c.ordinal).where(t.c.store_id == self.store_id, t.c.type == entity_type,\n                                      t.c.mentions > 0)',
         'select(t.c.ordinal).where(t.c.type == entity_type,\n                                      t.c.mentions > 0)')]),
    ('S5 _acquire bumps the name in every store', ST, [
        ("            self.session.execute(update(t).where(\n                t.c.store_id == self.store_id, t.c.type", "            self.session.execute(update(t).where(\n                t.c.type")]),
    ('S6 ordinals of ghosts are reused', ST, [
        ('t.c.type == entity_type)).scalar()\n        return 0 if top', 't.c.type == entity_type, t.c.mentions > 0)).scalar()\n        return 0 if top')]),
]


def pytest_run(args, extra=()):
    env = dict(os.environ, PYTHONPATH=f'{C};{C}/src', PYTHONDONTWRITEBYTECODE='1')
    p = subprocess.run([PY, '-m', 'pytest', '-p', 'no:cacheprovider', '-q', '-x', *args, *extra], cwd=C, env=env,
                       capture_output=True, text=True, encoding='utf8', errors='replace')
    ls = [x for x in p.stdout.splitlines() if x.strip()]
    failed = next((x for x in ls if x.startswith('FAILED')), '')[:150]
    es = [x for x in ls if x.startswith('E  ')]
    tail = re.sub(r' in [\d.]+s.*', '', ls[-1]) if ls else 'NO OUTPUT ' + p.stderr[-300:]
    return p.returncode, tail, failed, (es[0][:330] if es else '')


def main():
    only = sys.argv[2:]
    with open(sys.argv[1], 'w', encoding='utf8') as out:
        def say(*a):
            print(*a, file=out, flush=True)
        if '--baseline' in only:
            for n, args in SUITES.items():
                say('BASELINE', n, pytest_run(args))
        for name, path, edits in MUT:
            if only and not any(name.startswith(o) for o in only):
                continue
            with open(path, 'rb') as f:
                orig = f.read()
            crlf = b'\r\n' in orig
            src = orig.decode('utf8').replace('\r\n', '\n')
            try:
                for old, new in edits:
                    assert src.count(old) == 1, (name, src.count(old), old)
                    src = src.replace(old, new)
                compile(src, path, 'exec')
            except (AssertionError, SyntaxError) as ex:
                say('MALFORMED', name, ex)
                continue
            try:
                with open(path, 'wb') as f:
                    f.write((src.replace('\n', '\r\n') if crlf else src).encode('utf8'))
                res = {}
                order = ['storage', 'evaluator', 'parity-scripted'] if path == ST else ['evaluator', 'parity-scripted']
                for n in order:                     # stop at the first red suite
                    res[n] = pytest_run(SUITES[n])
                    if res[n][0]:
                        break
            finally:
                with open(path, 'wb') as f:
                    f.write(orig)
            red = [n for n, r in res.items() if r[0] == 1 and 'failed' in r[1]]
            say(f'\n### {name}: ' + (f'RED in {red}' if red else 'SURVIVED'))
            for n, (rc, tail, failed, e) in res.items():
                say(f'  {n}: rc={rc} {tail}\n     {failed}\n     {e}')
        say('DONE')


T = [('8a', 'tests/test_bitmap_evaluator.py', 'no_read_asks'), ('8a', 'tests/test_bitmap_evaluator.py', 'same_statements'),
     ('8a', 'tests/test_bitmap_engine_parity.py', 'control_corrupting'),
     ('8b', 'tests/test_bitmap_evaluator.py', 'no_read_asks'), ('8b', 'tests/test_bitmap_engine_parity.py', 'control_corrupting'),
     ('8c', 'tests/test_bitmap_evaluator.py', 'no_read_asks'), ('8c', 'tests/test_bitmap_engine_parity.py', 'control_corrupting'),
     ('8d', 'tests/test_bitmap_evaluator.py', 'no_read_asks'), ('8d', 'tests/test_bitmap_engine_parity.py', 'control_corrupting'),
     ('7a', 'tests/test_bitmap_storage.py', 'restores_the_stored_bytes or random_walk'),
     ('1 ', 'tests/test_bitmap_engine_parity.py', 'exclusion_is_applied')]
with open(sys.argv[1], 'w', encoding='utf8') as out:
    for pre, f, k in T:
        name, path, edits = next(m for m in MUT if m[0].startswith(pre))
        orig = open(path, 'rb').read(); src = orig.decode('utf8').replace(chr(13)+chr(10), chr(10))
        for o, w in edits:
            assert src.count(o) == 1; src = src.replace(o, w)
        try:
            open(path, 'wb').write(src.encode('utf8'))
            r = pytest_run([f, '-k', k])
        finally:
            open(path, 'wb').write(orig)
        print(name, '|', k, '|', *r, file=out, flush=True)
    print('DONE', file=out)
