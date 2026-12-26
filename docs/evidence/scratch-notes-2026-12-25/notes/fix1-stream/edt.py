p='tests/test_tk28_streaming_build.py'; s=open(p).read()
def sub(a,b):
    global s
    assert s.count(a)==1,(s.count(a),a); s=s.replace(a,b)
sub("""FAMILIES = {'schemas'""",'''def _helpers_schema(names, ask, r=None):
    """``names[0]`` takes ``names[-1]`` from the parents, each next one reads the one before it on
    the SAME page, and ``ask`` reads the last. All but ``ask`` are recursive together. Their names
    alone decide in which order the compiler lists them."""
    lines = ['define parent: [page]', 'define owner: [user, user:*]', 'define banned: [user]',
             f'define {names[0]}: {names[-1]} from parent',
             *(f'define {b}: {a} or [user]' for a, b in itertools.pairwise(names[:-1])),
             f'define {names[-1]}: (owner or {names[-2]}) but not banned',
             f'define {ask}: [user, user:*, page#{names[-1]}] but not {names[-1]}']
    if r is not None:
        r.shuffle(lines)
    return 'type user\\ntype page\\n  relations\\n' + ''.join(f'    {line}\\n' for line in lines)


def _helpers(r):
    *names, ask = r.sample('abcdefgh', r.choice((3, 4, 5)))
    p, u = ['p0', 'p1', 'p2', 'p3'], ['u0', 'u1', 'u2']
    pool = [('...', 'page', a, 'parent', 'page', b) for a in p for b in p if r.random() < .5]
    pool += [U(x, 'owner', 'page', a) for x in [*u, '*'] for a in p[:2]]
    pool += [U(x, ask, 'page', a) for x in [*u, '*'] for a in p]
    pool += [U(x, n, 'page', a) for n in names[1:-1] for x in u for a in p]
    pool += [U(x, 'banned', 'page', a) for x in u for a in p[:3] if r.random() < .3]
    pool += [(names[-1], 'page', a, ask, 'page', b) for a in p for b in p if r.random() < .3]
    return _helpers_schema(names, ask, r), frozenset(), pool


FAMILIES = {'schemas\'''')
sub("""            'crossed': _crossed}""","""            'crossed': _crossed, 'helpers': _helpers}""")
sub('''def test_the_worlds_reach_what_they_are_for():''','''@pytest.mark.parametrize('names', list(itertools.permutations(('can_view', 'inherited', 'zview'), 2)),
                         ids='-'.join)
def test_a_helper_relation_is_worked_out_before_its_reader(engine, names):
    """A page inherits its viewers through a relation of its own, under every order of names. The
    first builder took the relations of a page in the compiler's listing order: for three of
    these six it lost ann's ``can_view`` on the child and so ALLOWED her ``ask``, which is ``but
    not can_view``."""
    text = _helpers_schema(names, 'ask')
    facts = [U('ann', 'owner', 'page', 'root'), ('...', 'page', 'root', 'parent', 'page', 'child'),
             U('ann', 'ask', 'page', 'child'), U('bob', 'ask', 'page', 'child')]
    with Session(engine) as s:
        seeded(s, text, frozenset(), facts)
        assert build_index(s, 'src').constructor == 'bulk'
        st, oracle = Store(s, 'src'), Oracle(text, [OracleTuple(*t) for t in facts])
        for user, may in (('ann', (True, True, False)), ('bob', (False, False, True))):
            for relation, want in zip((*names, 'ask'), may, strict=True):
                q = ('...', 'user', user, relation, 'page', 'child')
                assert oracle.check(*q) is want
                assert st.widx.check(*q) is want, q


def test_the_worlds_reach_what_they_are_for():''')
open(p,'w').write(s)
