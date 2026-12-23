"""Plant one bug at a time in a scratch COPY of src, run the fuzzer on it, minimise the first hit."""
import os, shutil, subprocess, sys
H = os.path.dirname(os.path.abspath(__file__)); W = os.path.join(H, '..', '..', 'wt-tk332')
E, S = 'evaluator.py', 'storage.py'
BUGS = {
 'baseline': (E, None, None),
 'star-row-without-shape-match': (E, "if star and ((self.s_type, self.s_pred) == source or self.mentioned(source)):", "if star and self.mentioned(source):"),
 'ghost-witness': (E, "or self.mentioned(source)):", "or self.members(source)):"),
 'mention-not-released-on-remove': (S, ".values(mentions=t.c.mentions - 1))", ".values(mentions=t.c.mentions))"),
 'image-star-overwritten': (E, "image.star = image.star or row.star", "image.star = row.star"),
 'one-round-fixpoint': (E, "                        changed = True\n        return self.F", "                        changed = False\n        return self.F"),
 'ghost-object-ignores-marker': (E, "return star                     # a ghost", "return False                    # a ghost"),
 'subtrahend-ignores-stars': (E, "ms.subtract(base, self._eval(expr.subtract, t, rel), self.ops,", "ms.subtract(base, MemberSet(self._eval(expr.subtract, t, rel).pos, frozenset(), self.ops.freeze()), self.ops,"),
 'self-relation-inside-rewrite-only-when-mentioned': (E, "if self.own is not None and key ==", "if self.own is not None and self.own_is_mentioned and key =="),
 'subtrahend-direct-grants-only': (E, "return ms.subtract(base, self._eval(expr.subtract, t, rel), self.ops,", "return ms.subtract(base, self._eval(expr.subtract, t, rel) if not isinstance(expr.subtract, Direct) else self._row((t, rel, self.s_type, self.s_pred), -7 if self.s_ord is None else self.s_ord), self.ops,"),
 'and-stops-after-two': (E, "for child in expr.children[1:]:", "for child in expr.children[1:2]:"),
}
only = sys.argv[1:]
for name, (f, a, b) in BUGS.items():
    if only and name not in only: continue
    d = os.path.join(H, 'copy-' + name); shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(os.path.join(W, 'src'), d, ignore=shutil.ignore_patterns('__pycache__'))
    if a:
        p = os.path.join(d, 'zanzibar', 'bitmapengine', f); t = open(p, encoding='utf-8').read()
        assert t.count(a) == 1, (name, t.count(a)); open(p, 'w', encoding='utf-8').write(t.replace(a, b))
    env = dict(os.environ, FZ_SRC=d)
    hit = False
    for mode in ('admit', 'raw'):
        log = os.path.join(H, f'plant-{name}-{mode}{os.environ.get("FZ_BOOL", "")}.log')
        n = '40' if name == 'baseline' else '150'
        with open(log, 'w') as o:
            rc = subprocess.run([sys.executable, '-B', os.path.join(H, 'fz.py'), '100001', n, mode, '-', '1'], stdout=o, stderr=subprocess.STDOUT, env=env).returncode
        L = open(log).read().splitlines(); print('=====', name, mode, 'rc', rc, L[-1], flush=True)
        if any(l.startswith('CRASH') for l in L): print([l for l in L if l.startswith('CRASH')][0][:1500])
        if any(l.startswith('DIVERGENCE') for l in L):
            r = subprocess.run([sys.executable, '-B', os.path.join(H, 'shrink.py'), log], capture_output=True, text=True, env=env)
            print(r.stdout, r.stderr[-1500:], flush=True); break
    shutil.rmtree(d, ignore_errors=True)
