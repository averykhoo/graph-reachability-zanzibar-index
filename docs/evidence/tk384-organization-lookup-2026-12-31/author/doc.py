p='tests/test_tk384_self_sets.py'
s=open(p).read()
def sub(a,b):
    global s
    assert s.count(a)==1,a; s=s.replace(a,b)
sub('''    """Sabotage (2026-12-31), ``selfsets.py``, one at a time, SQLite:"""
''','''    """Sabotage (2026-12-31), one at a time on SQLite, then restored; the first line of each
    ``AssertionError``:

    * no ``T:*`` arm for a ``from`` -- ``star-parent`` alone:
      ``('lookup', ('can_use', 'org', '1'), ('view', 'doc', '1'), True)``
    * the own object not decided by ``check`` -- ``own-object-as-parent`` among 6:
      ``('lookup', ('can_use', 'org', '1'), ('below', 'org', '2'), True)``
    * a recursive component solved in one round -- ``recursive`` among 5:
      ``('lookup', ('admin', 'folder', 'a'), ('view', 'folder', 'b'), True)``
    * ``but not`` ignored -- ``stored-but-refused`` and ``userset-grant``:
      ``('lookup', ('member', 'org', '1'), ('view', 'doc', '1'), False)``
    * ``and`` takes its first side only -- random worlds 0, 2, 3:
      ``('lookup', ('r1', 'a', '1'), ('r2', 'b', '1'), False)``
    * a set of an ordinary relation lacks the subject's own object --
      ``own-object-of-an-ordinary-target`` alone:
      ``('lookup', ('member', 'team', '1'), ('view', 'doc', '1'), True)``
    * the seed nodes not read (``wildcard.py::_self_nodes``) -- 6, ``children-of-a-set``:
      ``('lookup', ('member', 'org', '1'), ('edit', 'page', 'p1'), True)``
    * every relation read as stored -- all 12 of the module, the same line first
    * the stored answers of a moved relation kept beside its set -- ``stored-but-refused``
      alone: ``('lookup', ('member', 'org', '1'), ('view', 'doc', '1'), False)``"""
''')
sub('''    Sabotage (2026-12-31):"""
''','''    Sabotage (2026-12-31): a moved relation listed by one ``check`` per object again --
    ``assert (8, 35) == (65, 377)`` (checks, statements at 3 and at 60 pages), and every other
    test of the module red with ``no set was worked out``."""
''')
open(p,'w').write(s)
p='docs/evidence/tk384-organization-lookup-2026-12-31/README.md'
s=open(p).read()
a=s[s.index('- A campaign outside the gate'):s.index('## Not covered')]
sub(a,'''- Two campaigns outside the gate, the same comparisons, 0 differences: about 1,300 random worlds with two names
  (216,000 checks, 16,000 userset lookups), and about 2,300 with three names and up to 24 tuples (about 860,000
  checks, 42,000 lookups).
- PostgreSQL: `test_tk384_self_sets.py` and `test_tk356_group_reads.py`, 39 passed.
- The three engines of `benchmarks/full_scale.py` give the same answer to the new row on a small Confluence site
  (f=0.002, 16 answers).

''')
open(p,'w').write(s)
