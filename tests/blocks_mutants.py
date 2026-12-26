"""``graphindex/blocks.py`` with one rule broken, as text: each mutant is the shipped source
with one piece of it replaced. Used by ``test_tk349_blocks.py``."""

import inspect
import types

from zanzibar.graphindex import blocks

#: rule -> the (old, new) replacements that break it
MUTANTS = {
    'a person looked up where an object belongs': [(
        'got = members[i] = m.from_among(i, every)',
        'got = members[i] = m.to_among(i, every)')],
    'an exception ignored, an object at a time': [(
        'out |= who - rec.neg', 'out |= who')],
    'an exception ignored, a person at a time': [(
        'if person not in neg:', 'if True:')],
    'the star of an operand ignored': [(
        'if shape in rec.stars:\n                                out |= who - rec.neg',
        'if False:\n                                out |= who - rec.neg'), (
        'if shape in rec.stars:\n                            if rec.neg:',
        'if False:\n                            if rec.neg:')],
    'no pairs read for names': [(
        '        m.read_block(all_s, all_o)\n', '        pass\n'), (
        '            m.read_block(subjects, objs)\n', '            pass\n')],
    'no pairs read for names, and nothing asks': [(
        '        m.read_block(all_s, all_o)\n', '        pass\n'), (
        '            m.read_block(subjects, objs)\n', '            pass\n'), (
        'm.require(subjects, o.plain', '(lambda *a: None)(subjects, o.plain')],
    'no pairs read for everyone': [(
        'if not m.read_into(whole_side, None if whole else m.bound):',
        'if False:')],
    'the dead-node barrier removed': [(
        'and proc._residue_records_dead_id(*o.key)):', 'and False):')],
    'one of several people not written': [(
        'ids = c.add if add else c.remove\n',
        'ids = c.add if add else c.remove\n            ids = ids[1:] if len(ids) > 1 else ids\n')],
    'a person without a node not written': [(
        'c.add_gone += g.gone[i]', 'pass'), (
        'c.add_gone += g.gone[person]', 'pass')],
    'usersets not evaluated': [(
        'for s, node in g.usersets:\n', 'for s, node in ():\n')],
    'the stars of a key not recomputed': [(
        'change(o).stars = self.proc', '_ = self.proc')],
    'a record not forgotten, an object at a time': [(
        'c.neg -= was_neg', 'pass')],
    'a record not forgotten, a person at a time': [(
        'change(by_name[k]).neg.discard(person)', 'pass')],
    'an edge not removed': [(
        'c.remove += held - want', 'pass'), (
        'change(by_name[k]).remove.append(person)', 'pass')],
    'removals before additions': [(
        'for add in (True, False):', 'for add in (False, True):')],
    'dropped nodes collected before the edges': [(
        '    for add in (True, False):\n',
        '    for _c, ids in dropped:\n        for i in sorted(ids):\n'
        '            proc._gc_subject_node(i)\n    for add in (True, False):\n')],
    'exceptions of one operand for all, a person at a time': [(
        'if person not in neg:\n                            out.update(keys)',
        'if not any(person in n for n, _k in but):\n                            out.update(keys)')],
    'exceptions of one operand for all, an object at a time': [(
        'out |= who - rec.neg\n',
        'out |= who - set().union(*(m.record(j).neg for j in ids if j in o.derived))\n')],
    'a userset excepted by an operand admitted': [(
        'if shape in rec.stars and self.id not in rec.neg:', 'if shape in rec.stars:')],
    'a userset exception not forgotten': [(
        '                    c.neg.discard(i)\n', '')],
    'a piece that does not fit is accepted': [(
        '    if asked > m.bound and not whole:\n        return None\n', '')],
    'nothing collected': [(
        'proc._gc_subject_node(i)\n    for key in public:\n        proc._gc_public_node(*key)',
        'pass\n    for key in public:\n        pass')],
}


def mutant(rule):
    """``blocks.evaluate`` with ``rule`` broken."""
    source = inspect.getsource(blocks)
    for old, new in MUTANTS[rule]:
        assert source.count(old) == 1, f'{rule}: {old!r} is in blocks.py {source.count(old)} times'
        source = source.replace(old, new)
    module = types.ModuleType('zanzibar.graphindex._blocks_mutant')
    module.__package__ = 'zanzibar.graphindex'
    exec(compile(source, f'<blocks: {rule}>', 'exec'), module.__dict__)
    return module.evaluate
