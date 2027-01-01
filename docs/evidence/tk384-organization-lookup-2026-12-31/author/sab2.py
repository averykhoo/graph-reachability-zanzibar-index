import subprocess, sys
S='src/zanzibar/graphindex/selfsets.py'; W='src/zanzibar/graphindex/wildcard.py'
M={
 'any-name': (S, 'if self._star_holds(pt, node.target_rel, held):', 'if held:'),
 'no-shape': (S, 'if (pt, target) == (self.s_type, self.s_pred):\n            return True\n        if', 'if'),
 'never-own': (S, '        return self._mentioned\n', '        return False\n'),
 'no-unmade': (W, "result.implicit_keys.update((t, name, rel) for name in unmade)", 'pass'),
}
for name in sys.argv[1:] or M:
    f, a, b = M[name]
    orig = open(f, 'rb').read()
    assert orig.count(a.encode()) == 1, name
    open(f, 'wb').write(orig.replace(a.encode(), b.encode()))
    try:
        r = subprocess.run([sys.executable, '-m', 'pytest', 'tests/test_tk384_self_sets.py', '-q', '-p', 'no:cacheprovider', '--tb=short'], capture_output=True, text=True)
        print('=====', name, r.returncode)
        for l in r.stdout.splitlines():
            if l.startswith(('E   ', 'FAILED', '___')) or 'passed' in l or 'failed' in l: print(l[:220])
    finally:
        open(f, 'wb').write(orig)
