p='tests/test_tk28_streaming_build.py'; s=open(p).read()
def sub(a,b):
    global s
    assert s.count(a)==1,(s.count(a),a); s=s.replace(a,b)
sub("""    'the reverse index is not written': (""","""    'a relation is read before it is worked out': (
        closure_stream, 'if isinstance(leaf, PDerivedComputed)]\\n', 'if False]\\n'),
    'an edge that two tuples make counts for one': (
        closure_stream, '(nobody,) * shift + x', 'x'),
    'two audiences of one size are taken for one': (
        closure_stream, 'key = id(reached)', 'key = len(reached)'),
    'references are lost when many sets are in use': (
        closure_stream, '>= _SHARED_SETS:\\n                self._count_references()',
        '>= _SHARED_SETS:\\n                self.counted.clear()'),
    'the reverse index is not written': (""")
sub('''def _first_difference(referee, build):''','''def _small(module, old=None, new=None):
    """``module`` broken at one line, with its limits so small that these worlds go over them."""
    limits = {bulk_module: ('_READ_ROWS = 10_000', '_READ_ROWS = 7'),
              closure_stream: ('_SHARED_SETS = 4096', '_SHARED_SETS = 2')}
    changes = [limits[module]] + ([(old, new)] if old else [])
    return _broken(module, *changes)


def _first_difference(referee, build):''')
sub('''def _broken(module, old, new):
    """``module`` compiled again with one line changed."""''','''def _broken(module, *changes):
    """``module`` compiled again with each ``(old, new)`` of ``changes`` made."""''')
sub('''    assert source.count(old) == 1, f'the sabotage must be rewritten: {source.count(old)} x {old!r}'
''','''    for old, new in changes:
        assert source.count(old) == 1, f'the sabotage must be rewritten: {source.count(old)} x {old!r}'
        source = source.replace(old, new)
''')
sub("exec(compile(source.replace(old, new), module","exec(compile(source, module")
sub('''    """The control: the same loop over the module compiled again, unchanged."""
    assert _first_difference(referee, bulk_module.bulk_build) is None
    same = _broken(bulk_module, '_READ_ROWS = 10_000', '_READ_ROWS = 7')
    assert''','''    """The control: the same loop as it is, and with both modules compiled again, unbroken."""
    assert _first_difference(referee, bulk_module.bulk_build) is None
    same = _small(bulk_module)
    same.ClosureBuilder = _small(closure_stream).ClosureBuilder
    assert''')
sub('''    broken = _broken(module, old, new)
    if module is closure_stream:
        writer = _broken(bulk_module, '_READ_ROWS = 10_000', '_READ_ROWS = 7')
''','''    broken = _small(module, old, new)
    if module is closure_stream:
        writer = _small(bulk_module)
''')
open(p,'w').write(s)
