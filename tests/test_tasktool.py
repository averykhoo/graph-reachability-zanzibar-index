"""Gated correctness pin for ``scripts/task.py`` -- the task-tree CLI.

PROVENANCE. This file is a port of ``.scratch/tasktool/test_task.py`` (2800 lines, 41
cases, a stdlib-only self-runner with a ``--sabotage`` mode), rescued into the tracked,
gated tree on 2026-08-29 as item A1 of ``docs/tree-sole-authority-spec-2026-08-29.md``.
The scratch original lived under ``.scratch/``, which this repo treats as already-lost
evidence (``CLAUDE.md``, "anything recorded ONLY there is already lost"): the tool's
entire correctness argument -- including a 22-case sabotage record whose reds were never
reproducible by anyone who did not have that directory -- was one ``rm`` from gone.

WHAT WAS RESCUED, AND THE RECORD IT CARRIES
-------------------------------------------
``.scratch/tasktool/sabotage-log.txt`` (the machine-written transcript, 2026-08-21) and
``.scratch/tasktool/PROOF4.md`` section 9.6 recorded three passes:

  * ``22/22 sabotages produced an attributable red.`` -- 21 table-driven lint sabotages
    plus the inline blind-parser case, each run as: baseline lint GREEN -> narrowest
    plausible weakening -> lint red AND a failure line naming the sabotaged subject ->
    rebuild -> green again.
  * ``4/4`` write-path sabotages -- cases whose subject is not an exit code (a WARNING
    going silent, a ``moved`` stamp being laundered, a flag that is parsed and ignored,
    a validator that returns None for everything). Each patches a COPY of the tool and
    re-runs the test that claims to guard the rule; a test that still passes against the
    broken copy guards nothing.
  * ``LIVE-CORPUS PASS: 4/4 produced an attributable red.`` -- the same shapes against a
    copy of the real corpus, because a sabotage record is evidence ABOUT A CORPUS and
    two of the fixture's claims had already turned out false of the live tree.

All 30 of those are now individual permanent pytest cases below (``docs/sabotage-
procedure.md``'s durability ranking: a permanent test outranks a floor outranks a
docstring). Each carries its expected-red regex and the literal 2026-08-21 observation in
its own docstring. Nothing here is a skip, an xfail or a mark: ``formal/verify.sh``
asserts zero skipped / xfailed / xpassed / deselected, so every case runs every time.

THE ONE CASE THAT COULD NOT BECOME A TEST
-----------------------------------------
``test_migrate_schema14_refusal_is_a_message_not_a_traceback`` drove
``.scratch/tasktool/migrate_schema14.py``, a one-off schema migration script that was
never tracked and does not exist in this tree. Its subject is gone, so the case is
retired here rather than ported, and its literal red output is transcribed instead
(sabotage ``sync_sabotage.py`` S14 -- the ``Refused`` handler bypassed, which is the
state the script shipped in)::

    assert 'Traceback' not in text, 'a Refused surfaced as a traceback:\\n%s' % text
    AssertionError: a Refused surfaced as a traceback:

    rc=1
    Traceback (most recent call last):
      File "<t>\\_sab14.py", line 217, in <module>
        sys.exit(main())
      File "<t>\\_sab14.py", line 138, in main
        return migrate(args)
      File "<t>\\_sab14.py", line 158, in migrate
        where = TM.find_board(store, args.board)
      File "<t>\\task.py", line 2964, in find_board
        raise Refused('--board %s does not exist. sync READS its source; it never '
                      'creates one.' % rel(explicit))
    task.Refused: --board <t>/testtmp/mig14sab/nope.md does not exist. sync READS its
    source; it never creates one.

The ``rc=1`` is the load-bearing half: an uncaught exception also exits 1, which in this
repo's vocabulary means "lint found violations", not "refused". The traceback cost the
message AND the exit code. The equivalent property is still pinned for ``task.py``
itself by ``test_unknown_id_is_a_refusal_not_a_traceback``.

WHY SUBPROCESS AND NOT import+call
----------------------------------
Two contracts under test are only observable across a process boundary: the EXIT CODE
(0 fine / 1 lint violations / 2 refused) and the CONSOLE ENCODING. An in-process test
captures ``sys.stdout`` as a ``str`` and would report green on a board full of U+26A0 --
this repo's house failure mode, an assurance step that fails by PASSING.
``test_board_ascii_under_cp1252`` re-runs ``board`` with ``PYTHONIOENCODING=ascii``
(strict), where one non-ASCII byte is a hard error and a nonzero exit; ``run()``
therefore pops ``PYTHONIOENCODING`` out of the inherited environment so that the test
controls it rather than the harness. The parser's byte-identity contract is checked BOTH
ways: in-process over ``parse_file``/``render_file``, and through the CLI via a
same-session ``touch`` that must leave the file byte-for-byte unchanged.

WHAT THE PORT CHANGED (and why), beyond paths
---------------------------------------------
* Temp trees come from pytest's ``tmp_path_factory`` (session-scoped, autouse) instead of
  ``.scratch/tasktool/testtmp``. Nothing is written inside ``.scratch/`` or the repo.
* ``LIVE_TREE`` was the gitignored ``sandbox-migrated``; it is now the repo's tracked
  ``tasks/``, always reached through ``shutil.copytree`` into tmp. The original is never
  mutated. A MISSING live corpus FAILS (it never skips) -- the scratch original is
  emphatic that a control which silently skips is the house failure mode.
* The tool changed on 2026-08-29 (spec A2/A3): ``brief`` is a 15th frontmatter field,
  ``ack`` REFUSES a non-board task, ``new`` takes ``--id``/``--brief``, ``set``'s flag
  forms are traps, ``tasks/BANNER.md`` is required by ``board`` and by new lint check 12,
  and ``LINT_CHECKS`` is 12 long. Every corpus builder here writes a ``BANNER.md``, the
  ``11 checks`` assertions were re-measured to ``12``, and the ``ack`` cases moved onto
  board-sourced fixtures. Per-case notes are in the cases themselves.
* The tool changed again at the 2026-09-06 cutover (Phase B-prime, the tree becomes the
  sole authority): ``ack`` and ``sync`` are RETIRED verbs that refuse (rc 2) and touch
  nothing; lint check 13 (``check_board_sync``) is gone and ``LINT_CHECKS`` is 12 long
  again (13 is never reused); the banner moved from ``tasks/BANNER.md`` to the
  ``## Banner`` section of ``<root>/HANDOFF.md`` and a reappearing ``tasks/BANNER.md``
  is a check-12 violation; ``source_hash`` is frozen. The ten ``sync``/``ack`` cases
  became ``test_retired_verbs_refuse_every_old_argv_shape`` (parametrized over the same
  ten argv shapes -- the count floor in verify.sh has zero headroom, and a retirement
  that deletes its tests is a retirement nobody can see). Every corpus builder now
  writes the note instead of the file (``write_banner``).
"""

import datetime
import io
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, '..'))
REAL_TASK_PY = os.path.join(REPO_ROOT, 'scripts', 'task.py')

# The tool under test. Kept as a module GLOBAL rather than a constant because the
# write-path sabotages below repoint it at a patched copy (``against()``), which is the
# only way to ask "does this test still pass against a deliberately broken tool?".
TASK_PY = REAL_TASK_PY

# The live corpus. `tasks/` sits at the repo root beside `HANDOFF.md`; `--dir` takes the
# directory that CONTAINS `tasks/`, so the live tree root is the repo root itself.
LIVE_TREE = REPO_ROOT

# Check 14 resolves `## Read first` pointers against the tree's parent. `live_copy` trees
# are copies of the live corpus in a bare temp directory, severed from the repo their
# pointers name, so without this every `formal/...` entry would redden for a reason that
# has nothing to do with the sabotage under test. Set process-wide (not per call) because
# `lint_text` inherits the environment rather than building one, and set to the REAL repo
# so the escape hatch names something that exists even when the tool under test is a
# patched copy running out of TMP. Fixture trees are unaffected in practice: their only
# pointer is `tasks/config.json`, which resolves against their own root first.
os.environ['ZANZIBAR_TASK_POINTER_ROOT'] = REPO_ROOT

TMP = None                       # set by the autouse session fixture below

WARN = u'⚠'                 # the repo's trap badge; must never reach stdout raw
ARROW = u'→'
KEY = '2026-08-21'               # every test pins --session, so nothing depends on today

# Written into every fixture tree, as the `## Banner` section of `<root>/HANDOFF.md`
# (since the 2026-09-06 cutover; `tasks/BANNER.md` before it). `board` REFUSES without
# it and lint check 12 fails without it, so a corpus builder that omits it produces a
# tree no read op will render. The first line must carry a session key (check_banner
# uses SESSION_KEY_IN_TEXT, an unanchored \b...\b search, so ordinary prose around the
# date is fine).
BANNER_TEXT = (
    '%s -- fixture banner, written by tests/test_tasktool.py.\n'
    '\n'
    'State of play: this is a throwaway corpus. Nothing here outlives the test.\n'
) % KEY


def note_text(banner, before='', after=''):
    """The one-hop note around a banner: the banner's lines as a `> ` blockquote under
    the exact `## Banner` heading, with optional prose above and a section below --
    the shape the live HANDOFF.md has, so a fixture tests the parser the note uses."""
    quoted = '\n'.join(('> ' + ln).rstrip() for ln in banner.rstrip('\n').split('\n'))
    return ('# HANDOFF -- fixture one-hop note\n\n%s\n%s\n\n%s\n\n## Still owed\n\n'
            'Nothing.\n%s' % (before, TM.BANNER_HEADING, quoted, after))


def banner_path(root):
    return os.path.join(root, 'HANDOFF.md')


def write_banner(root, banner, **kw):
    """Write (or REPLACE) the fixture note so that its banner is exactly `banner`."""
    write(banner_path(root), note_text(banner, **kw))


@pytest.fixture(scope='session', autouse=True)
def _tasktool_tmp_root(tmp_path_factory):
    """Point the module-global TMP at a pytest-managed directory.

    Session-scoped and autouse so that the ported zero-argument ``test_*`` functions keep
    working unchanged -- they build their trees through ``fresh()``, which reads TMP.
    """
    global TMP
    TMP = str(tmp_path_factory.mktemp('tasktool'))
    yield
    TMP = None


@pytest.fixture(autouse=True)
def _task_py_is_restored():
    """Guarantee the tool pointer is the REAL tool at the start and end of every test.

    ``against()`` already restores it in a ``finally``, but a global that a test can leave
    dangling would make every LATER test in the session silently run against a sabotaged
    copy -- a failure that presents as an unrelated test going red, or worse, as a green
    run against a broken tool.
    """
    global TASK_PY
    TASK_PY = REAL_TASK_PY
    yield
    TASK_PY = REAL_TASK_PY


# --- module import (for the unit-level parser contract) --------------------------------

def load_module(path, name='taskmod'):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


TM = load_module(REAL_TASK_PY)


# --- process driver --------------------------------------------------------------------

def run(root, *argv, **kw):
    """Run task.py against ``root``. Returns (rc, stdout_bytes, stderr_text)."""
    cmd = [sys.executable, TASK_PY, '--dir', root] + list(argv)
    env = dict(os.environ)
    # The harness must not decide the child's console encoding: test_board_ascii_under_
    # cp1252 sets it deliberately, and an inherited value would make that test assert
    # about the environment it inherited rather than about the tool.
    env.pop('PYTHONIOENCODING', None)
    env.update(kw.get('env') or {})
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            stdin=subprocess.PIPE, env=env)
    data = kw.get('stdin')
    out, err = proc.communicate(data.encode('utf-8') if data else None)
    return proc.returncode, out, err.decode('utf-8', 'replace')


def out_text(raw):
    return raw.decode('ascii', 'replace')


def out_lines(raw):
    """stdout as a list of lines with the CRLF the Windows console emits normalised away.

    Assertions on EXACT line content (the board's `brief` placement, the size ceiling)
    need this: a trailing ``\\r`` makes every `==` comparison false on Windows and true on
    Linux, which is a test that passes on the machine that did not run it.
    """
    return out_text(raw).replace('\r\n', '\n').replace('\r', '\n').split('\n')


def rj(root, *argv):
    rc, out, err = run(root, *(list(argv) + ['--json']))
    return rc, json.loads(out.decode('utf-8')), err


def lint_text(root, task_py=None):
    """Exit code + combined output of a lint run.

    ``task_py`` defaults to the module global rather than to a captured default argument:
    a default bound at def time would have silently ignored ``against()``'s repointing,
    which is the one thing the write-path sabotages depend on.
    """
    cmd = [sys.executable, task_py or TASK_PY, '--dir', root, 'lint']
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = proc.communicate()
    return proc.returncode, (out + err).decode('utf-8', 'replace')


def assert_intact_but_drifted(root):
    """Lint says the tree is structurally intact. The name is historical: between
    2026-09-06c and the cutover the same day, check 13 (`check_board_sync`) reported the
    board drift these tests set up on purpose (a row deleted, a task closed while its
    row stays) and this helper asserted it PRESENT. Check 13 retired with the board;
    the fixture board is still written (it is inert prose above the tree now), and the
    assertion is simply that the tree lints clean -- the drift is no longer anything
    the tool can see, which is the cutover's whole point.
    """
    rc, data, err = rj(root, 'lint')
    assert rc == 0 and not data['violations'], (
        'lint found something in a tree the test built as intact:\n%s'
        % '\n'.join(data['violations']))


def first_match(text, pattern):
    for line in text.split('\n'):
        if re.search(pattern, line):
            return line.strip()
    return None


# --- tree fixtures ---------------------------------------------------------------------

# `min_tasks_parsed` is the FIXTURE's floor and it carries ZERO headroom too: good_tree()
# is exactly seven files, so the floor is seven. It was 5 against 7 -- the same defect as
# the shipped 5-against-99, in miniature, and a fixture that models the bug is a fixture
# that cannot detect it. Tests only ever ADD files (`new`) or MOVE them (`close`), so a
# floor at the tree's size never reddens on correct use.
CONFIG = {
    'id_prefix': 'T',
    'labels': ['formal', 'perf', 'docs', 'infra'],
    'budgets': {'NOW': 1, 'NEXT': 3},
    'min_tasks_parsed': 7,
    # Check 14's instrument control. ONE, not seven: the fixture's job is to prove the
    # floor can FIRE, and a fully blinded tokeniser reports 0, which any positive floor
    # catches. Sizing it to the fixture's live pointer count instead would redden every
    # tree in this file that places fewer than seven open tasks -- and a floor that
    # reddens on a legitimate tree is one someone deletes. The live tree's floor carries
    # real headroom and its own provenance; see tasks/config.json.
    'min_read_first_pointers': 1,
    'stale_days': 14,
}


def write(path, text):
    d = os.path.dirname(path)
    if not os.path.isdir(d):
        os.makedirs(d)
    with io.open(path, 'w', encoding='utf-8', newline='') as fh:
        fh.write(text)


def read(path):
    with io.open(path, 'rb') as fh:
        return fh.read()


def fresh(name, config=None, banner=BANNER_TEXT):
    """A tasks/ tree with only config + registry + banner. Wiped on every call."""
    assert TMP is not None, 'the session tmp fixture did not run'
    root = os.path.join(TMP, name)
    if os.path.isdir(root):
        shutil.rmtree(root)
    os.makedirs(os.path.join(root, 'tasks'))
    cfg = dict(CONFIG)
    cfg.update(config or {})
    write(os.path.join(root, 'tasks', 'config.json'),
          json.dumps(cfg, indent=2) + '\n')
    write(os.path.join(root, 'tasks', 'retired-ids.txt'), '')
    if banner is not None:
        write_banner(root, banner)
    return root


def canon(tid, title, brief='', pri='LATER', size='M', deps=(), related=(), parent='',
          labels=(), source='hand', source_hash='', created=KEY, moved=KEY,
          updated=None, closed='', body=('Summary line.\n\n## Read first\n\n'
                                         '- `tasks/config.json` -- always present in a '
                                         'fixture tree, so check 14 has something that '
                                         'RESOLVES to count\n\n## Log\n')):
    """Render a task file exactly as task.py's canonical writer would.

    `updated` defaults to `moved`, not to KEY: that is what the schema-13 migration
    wrote for a corpus whose every recorded write predated the moved/updated split, and
    a fixture whose default disagrees with the live corpus tests a tree that does not
    exist. `source` defaults to `hand` for the same reason `new` does -- the fixture's
    tasks were typed, not synced.

    `brief` (the 15th field, added 2026-08-29) defaults to EMPTY, which is legal and is
    what `new` writes; it is threaded through here rather than left to render_file's
    ``fm.get`` default so that a test can set one.
    """
    fm = {'id': tid, 'title': title, 'brief': brief, 'pri': pri, 'size': size,
          'deps': list(deps), 'related': list(related), 'parent': parent,
          'labels': list(labels), 'source': source, 'source_hash': source_hash,
          'created': created, 'moved': moved,
          'updated': moved if updated is None else updated, 'closed': closed}
    return TM.render_file(fm, body)


def place(root, tid, slug, closed_dir=False, **kw):
    sub = os.path.join('tasks', 'closed') if closed_dir else 'tasks'
    path = os.path.join(root, sub, '%s-%s.md' % (tid, slug))
    write(path, canon(tid, **kw))
    return path


def good_tree(name):
    """A SEVEN-task tree that lints clean: 1 NOW, 2 NEXT, 2 LATER (one of them a parent),
    HOLD, SOMEDAY. Seven files, and CONFIG's floor is seven -- zero headroom, so a
    sabotage that loses even one file to the scanner is red.

    The banner is NOT one of the seven: it lives in `<root>/HANDOFF.md`, outside the
    tree. (`tasks/BANNER.md`, its pre-cutover home, is still excluded by exact name from
    both scanners -- ``NON_TASK_MD`` -- which
    ``test_non_task_md_is_skipped_only_at_the_top`` pins rather than assumes, and a
    reappearing one is a check-12 violation.)
    """
    root = fresh(name)
    os.makedirs(os.path.join(root, 'tasks', 'closed'))
    place(root, 'T1', 'the-now-row', title='the NOW row', pri='NOW', size='L',
          labels=['infra'])
    place(root, 'T2', 'next-alpha', title='next alpha', pri='NEXT', size='M')
    place(root, 'T3', 'next-beta', title='next beta', pri='NEXT', size='S',
          deps=['T2'])
    place(root, 'T4', 'later-gamma', title='later gamma', pri='LATER', size='?',
          parent='T6', labels=['docs'])
    place(root, 'T5', 'held-delta', title='held delta', pri='HOLD', size='M')
    place(root, 'T6', 'the-group', title='the group', pri='LATER', size='L')
    place(root, 'T7', 'someday-eps', title='someday epsilon', pri='SOMEDAY', size='S')
    return root


# A pre-cutover board shape, kept as the PROSE that `sync_tree` writes above the
# `## Banner` section. Nothing reads the table any more (`sync`/`ack` refuse before
# opening a file; check 13 is gone) -- it is here so that the retired-verb refusal test
# runs against a tree where the old verbs would have had something to do, and so that
# the banner parser is exercised on a note carrying other sections around it.
SYNC_BOARD = u"""## Board

| id | item (%s pointer) | pri | size | deps | moved |
|---|---|---|---|---|---|
| `T1` | the NOW row %s [pointer](docs/README.md) | **NOW** | L | %s | 2026-08-21 |
| `T2` | next alpha | **NEXT** | M | %s | 2026-08-21 |
| `T3` | next beta | **NEXT** | S | `T2` | 2026-08-21 |
| `T4` | later gamma | LATER | ? | %s | 2026-08-21 |
| `T6` | the group | LATER | L | %s | 2026-08-21 |

Closed ids stay retired: `T0`.

## Item blocks -- `NOW` and `NEXT` only

### `T1` -- the NOW row

The summary paragraph as the BOARD states it.

**Read first:** the pointer list.

## Standing traps

Nothing here.
""" % (ARROW, ARROW, u'—', u'—', u'—', u'—')


def sync_tree(name, board=SYNC_BOARD):
    """`good_tree` with T1..T4/T6 marked `source: board` and the note carrying a
    pre-cutover board shape ABOVE its `## Banner` section.

    T5 and T7 stay `hand`: the `source` field distinguishes the two per task, and a
    corpus with only one kind cannot show that. Before the cutover this was the fixture
    `sync` reconciled and `ack` ran on; now it is the fixture the retired-verb refusals
    run on (a tree where the verbs would have had work to do) and the one that proves
    the banner parser ignores the sections around the banner.
    """
    root = good_tree(name)
    for tid, slug in (('T1', 'the-now-row'), ('T2', 'next-alpha'), ('T3', 'next-beta'),
                      ('T4', 'later-gamma'), ('T6', 'the-group')):
        p = os.path.join(root, 'tasks', '%s-%s.md' % (tid, slug))
        write(p, read(p).decode('utf-8').replace('source: hand', 'source: board'))
    write_banner(root, BANNER_TEXT, before=board)
    write(os.path.join(root, 'tasks', 'retired-ids.txt'), 'T0\n')
    return root


# The corpus task.py last owned. The record engine took tasks/ over on 2026-11-03 (context-engine
# CE-167): its records are not task.py's format and task.py refuses that tree, so the live-corpus
# tests read the tree and its note as they stood at the last commit before the adoption, from git
# (raw blobs, no line-ending filter). A checkout without that commit (a shallow clone) FAILS here,
# never skips; gate.yml fetches full history.
LEGACY_CORPUS_REV = '4826a0151b59a390157208c2ba5bd50c7a479c64'
_LEGACY = []
# What that corpus points at is resolved against TODAY's source. A file or a function that has gone
# since would read as a rotten pointer, and a pointer that was right on its day is not what these
# tests are about. So a copy gets a gone file as it was on that day:
GONE_FILES = ('src/zanzibar/graphindex/bulk_backfill.py',)     # TK-28, 2026-12-25
# and for a gone function the name of the one that does its work now:
GONE_NAMES = {b'ReachabilityIndex._add_direct_edge_unsafe_impl': b'ReachabilityIndex._add_direct_edge_unsafe',
              b'ReachabilityIndex._add_db_edges_unsafe': b'ReachabilityIndex._add_direct_edge_unsafe',
              # TK-404, 2026-12-31: the change log and its two self-checks
              b'invariants.py::_check_outbox_sanity': b'invariants.py::check_changes_reported',
              b'invariants.py::verify_outbox_deltas': b'invariants.py::check_changes_reported'}


def _legacy_corpus():
    """{repo-relative path: bytes} of tasks/ and HANDOFF.md at LEGACY_CORPUS_REV, read once."""
    if not _LEGACY:
        ls = subprocess.run(['git', '-C', LIVE_TREE, 'ls-tree', '-r', '-z', LEGACY_CORPUS_REV,
                             '--', 'tasks', 'HANDOFF.md'], capture_output=True, check=True).stdout
        entries = [e.split(b'\t', 1) for e in ls.split(b'\0') if e]
        shas = [meta.split()[2] for meta, _ in entries]
        out = subprocess.run(['git', '-C', LIVE_TREE, 'cat-file', '--batch'],
                             input=b'\n'.join(shas) + b'\n', capture_output=True, check=True).stdout
        blobs, i = {}, 0
        for (_, path), sha in zip(entries, shas, strict=True):
            nl = out.index(b'\n', i)
            head = out[i:nl].split()
            assert head[0] == sha and head[1] == b'blob', head
            size = int(head[2])
            blobs[path.decode('utf-8')] = out[nl + 1:nl + 1 + size]
            i = nl + 1 + size + 1
        for old, new in GONE_NAMES.items():
            hit = [k for k, b in blobs.items() if old in b]
            assert hit, 'no record names %r any more' % old
            blobs.update((k, blobs[k].replace(old, new)) for k in hit)
        assert len(blobs) > 300 and 'HANDOFF.md' in blobs, sorted(blobs)[:5]
        _LEGACY.append(blobs)
    return _LEGACY[0]


def live_copy(name):
    """A throwaway copy of the `tasks/` corpus task.py last owned (LEGACY_CORPUS_REV), with that
    day's note as its banner. Nothing in the repo is read or touched but git's objects."""
    root = os.path.join(TMP, name)
    if os.path.isdir(root):
        shutil.rmtree(root)
    os.makedirs(root)
    for rel, data in _legacy_corpus().items():
        dest = banner_path(root) if rel == 'HANDOFF.md' else os.path.join(root, *rel.split('/'))
        if not os.path.isdir(os.path.dirname(dest)):
            os.makedirs(os.path.dirname(dest))
        with io.open(dest, 'wb') as fh:
            fh.write(data)
    for rel in GONE_FILES:
        assert not os.path.exists(os.path.join(LIVE_TREE, *rel.split('/'))), rel + ' is back'
        then = subprocess.run(['git', '-C', LIVE_TREE, 'show', LEGACY_CORPUS_REV + ':' + rel],
                              capture_output=True, check=True).stdout
        write(os.path.join(root, *rel.split('/')), then.decode('utf-8'))
    return root


def pick(root, closed_dir, preferred):
    """The subject file: ``preferred`` if it is still there, else the first row.

    Hardcoding an id would make the record rot the day that task is renamed or closed --
    the same rot this whole tool exists to delete.
    """
    d = os.path.join(root, 'tasks', 'closed') if closed_dir else os.path.join(root, 'tasks')
    names = sorted(n for n in os.listdir(d)
                   if n.endswith('.md') and n not in TM.NON_TASK_MD)
    for n in names:
        if n.startswith(preferred + '-'):
            return os.path.join(d, n)
    return os.path.join(d, names[0])


def patched_tool(name, old, new):
    """Write a copy of task.py with one substitution applied; assert it applied."""
    src = io.open(REAL_TASK_PY, encoding='utf-8').read()
    out = src.replace(old, new, 1)
    assert out != src, 'sabotage patch did not apply: %r' % old[:60]
    path = os.path.join(TMP, name)
    write(path, out)
    return path


def against(tool_path, case_fn):
    """Run a test case with TASK_PY pointing at a sabotaged copy. Returns the message."""
    global TASK_PY
    saved = TASK_PY
    TASK_PY = tool_path
    try:
        case_fn()
        return None
    except AssertionError as exc:
        return str(exc).split('\n')[0][:300]
    finally:
        TASK_PY = saved


# The `@case` registry is retained from the scratch original so that the ported bodies are
# a diff of paths and expectations rather than a rewrite. It is inert under pytest --
# collection is by name -- and exists only as provenance.
CASES = []


def case(fn):
    CASES.append(fn)
    return fn


# --- the ported cases ------------------------------------------------------------------

@case
def test_roundtrip_is_byte_identical():
    """The parser's core contract: parse then render an untouched file and get the
    SAME BYTES. A YAML library fails this by reordering keys and coercing
    2026-08-21 into a date; the hand-written subset exists to buy exactly this."""
    root = fresh('rt')
    body = (u'Summary with the warn badge %s inline.\n\n'
            u'## Traps\n\n'
            u'%s a trap paragraph.\n\n'
            u'## Read first\n\n'
            u'- `src/zanzibar/graphindex/core.py::ReachabilityIndex`\n\n'
            u'## Log\n\n'
            u'### 2026-08-21\n\n'
            u'first entry\n') % (WARN, WARN)
    path = os.path.join(root, 'tasks', 'T1-round.md')
    text = canon('T1', 'round trip: with a colon in the title', pri='NOW',
                 brief='a brief that must survive the round trip untouched',
                 deps=['T2', 'T3'], labels=['formal', 'docs'], body=body)
    write(path, text)
    before = read(path)

    pairs, parsed_body = TM.parse_file(text, path)
    fm = dict(pairs)
    assert TM.render_file(fm, parsed_body) == text, 'unit round-trip differs'

    # ... and through the CLI: a same-session `touch` must be a no-op on disk.
    place(root, 'T2', 'two', title='two')
    place(root, 'T3', 'three', title='three')
    rc, out, err = run(root, 'touch', 'T1', '--session', KEY)
    assert rc == 0, (rc, err)
    assert read(path) == before, 'same-session touch was not byte-stable'


@case
def test_new_allocates_by_scanning_and_skips_retired():
    """Ids come from a SCAN of open + closed + retired-ids.txt, never a counter.
    The registry line is the whole point: an id that ever existed can never be
    minted again, so an inbound citation can never be re-pointed at new work."""
    root = fresh('alloc')
    rc, out, err = run(root, 'new', 'first', '--session', KEY)
    assert rc == 0 and out_text(out).startswith('T1 '), (rc, out_text(out), err)

    # A retired id far above the live max must push allocation past it.
    write(os.path.join(root, 'tasks', 'retired-ids.txt'),
          '# ids are never reused\nT9\nP3\nZT-P0-1\n')
    rc, out, err = run(root, 'new', 'second', '--session', KEY)
    assert rc == 0, err
    assert out_text(out).split()[0] == 'T10', out_text(out)

    # A CLOSED file also participates in the scan.
    place(root, 'T30', 'archived', closed_dir=True, title='archived',
          closed=KEY)
    rc, out, err = run(root, 'new', 'third', '--session', KEY)
    assert out_text(out).split()[0] == 'T31', out_text(out)

    # Non-prefix legacy ids are addresses, not allocation input.
    ids = set()
    rc, data, err = rj(root, 'list', '--all')
    for row in data:
        ids.add(row['id'])
    assert 'T9' not in ids and 'P3' not in ids, ids


@case
def test_comment_touch_and_log_append():
    """`comment` is the workhorse -- cheap dated appends are what fix "completed but
    never marked". Two comments in one session must land under ONE heading."""
    root = good_tree('log')
    rc, out, err = run(root, 'comment', 'T2', '-m', 'first note', '--session', KEY)
    assert rc == 0, err
    rc, out, err = run(root, 'comment', 'T2', '-m', 'second note', '--session', KEY)
    assert rc == 0, err
    text = read(os.path.join(root, 'tasks', 'T2-next-alpha.md')).decode('utf-8')
    assert text.count('### %s' % KEY) == 1, 'duplicate session heading:\n' + text
    assert text.index('first note') < text.index('second note'), 'log not append-only'

    # A different session key gets its own heading, newest LAST. A LETTERED same-day key,
    # not a tomorrow: a future key is refused outright (see session_key), so a fixture
    # that reaches for one is a fixture that will start failing on a date it did not
    # choose.
    rc, out, err = run(root, 'comment', 'T2', '-m', 'later note',
                       '--session', KEY + 'b')
    assert rc == 0, err
    text = read(os.path.join(root, 'tasks', 'T2-next-alpha.md')).decode('utf-8')
    assert text.index('### %s\n' % KEY) < text.index('### %sb' % KEY)

    # -m - reads stdin (multi-line evidence).
    rc, out, err = run(root, 'comment', 'T3', '-m', '-', '--session', KEY,
                       stdin='line one\nline two\n')
    assert rc == 0, err
    text = read(os.path.join(root, 'tasks', 'T3-next-beta.md')).decode('utf-8')
    assert 'line one\nline two' in text, text

    # touch bumps `moved` and nothing else.
    rc, data, err = rj(root, 'show', 'T5')
    before = data
    rc, out, err = run(root, 'touch', 'T5', '--session', KEY + 'c')
    assert rc == 0, err
    rc, data, err = rj(root, 'show', 'T5')
    assert data['moved'] == KEY + 'c'
    for k in ('title', 'brief', 'pri', 'size', 'deps', 'labels', 'created', 'closed',
              'body'):
        assert data[k] == before[k], k


@case
def test_close_moves_stamps_and_reports():
    """close: message REQUIRED, file MOVES, `closed` stamped, and the two derived
    facts a human never remembers get PRINTED -- what this unblocked, and whether
    the parent group is now empty."""
    root = good_tree('close')

    # -m is required by argparse: omitting it is exit 2, not a silent close.
    rc, out, err = run(root, 'close', 'T2')
    assert rc == 2, (rc, out_text(out), err)
    assert os.path.exists(os.path.join(root, 'tasks', 'T2-next-alpha.md'))

    rc, out, err = run(root, 'close', 'T2', '-m', 'landed in abc1234',
                       '--session', KEY)
    assert rc == 0, err
    text = out_text(out)
    assert not os.path.exists(os.path.join(root, 'tasks', 'T2-next-alpha.md'))
    moved_to = os.path.join(root, 'tasks', 'closed', 'T2-next-alpha.md')
    assert os.path.exists(moved_to), text
    body = read(moved_to).decode('utf-8')
    assert 'closed: %s' % KEY in body, body
    assert 'landed in abc1234' in body
    # T3 depended on T2 alone, so closing T2 made it ready -- and says so.
    assert 'now ready' in text and 'T3' in text, text

    # The parent sweep: T4's parent is T6 and T4 is its only child.
    rc, out, err = run(root, 'close', 'T4', '-m', 'done', '--session', KEY)
    assert rc == 0, err
    assert 'ZERO open children' in out_text(out), out_text(out)

    # Closing a parent that still has open children is refused (lint 7 would fire).
    place(root, 'T8', 'kid', title='kid', parent='T6')
    rc, out, err = run(root, 'close', 'T6', '-m', 'group done', '--session', KEY)
    assert rc == 2 and 'T8' in err, (rc, err)


@case
def test_reopen_inverts_close():
    root = good_tree('reopen')
    run(root, 'close', 'T3', '-m', 'closed by mistake', '--session', KEY)
    rc, out, err = run(root, 'reopen', 'T3')
    assert rc == 2, 'reopen without -m must be refused'
    rc, out, err = run(root, 'reopen', 'T3', '-m', 'was not actually done',
                       '--session', KEY + 'b')
    assert rc == 0, err
    path = os.path.join(root, 'tasks', 'T3-next-beta.md')
    assert os.path.exists(path)
    text = read(path).decode('utf-8')
    assert '\nclosed:\n' in text, text
    assert 'was not actually done' in text
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err

    # Reopening into a full budget is refused, naming the offending rows.
    run(root, 'close', 'T1', '-m', 'shipped', '--session', KEY)
    run(root, 'promote', 'T2', 'NOW', '--session', KEY)
    rc, out, err = run(root, 'reopen', 'T1', '-m', 'not shipped', '--session', KEY)
    assert rc == 2 and 'NOW would have 2 rows' in err, err


@case
def test_promote_refuses_budget_and_demote_is_atomic():
    """The budget is enforced at WRITE TIME, not merely reported by lint -- a
    mechanical refusal beats a doc warning. --demote applies both edits or
    neither."""
    root = good_tree('promote')
    rc, out, err = run(root, 'promote', 'T4', 'NOW', '--session', KEY)
    assert rc == 2, (rc, out_text(out))
    assert 'NOW would have 2 rows' in err and 'T1' in err, err
    assert '--demote' in err, 'a refusal must say what to pass instead'
    rc, data, err2 = rj(root, 'show', 'T4')
    assert data['pri'] == 'LATER', 'a refused promote still wrote the file'

    # NEXT cap: two NEXT rows already, promoting two more must break at the third.
    run(root, 'promote', 'T5', 'NEXT', '--session', KEY)
    rc, out, err = run(root, 'promote', 'T7', 'NEXT', '--session', KEY)
    assert rc == 2 and 'NEXT would have 4 rows' in err, err

    # With --demote both land.
    rc, out, err = run(root, 'promote', 'T4', 'NOW', '--demote', 'T1', 'NEXT',
                       '--session', KEY)
    assert rc != 0, 'that demote overflows NEXT and must also be refused'
    rc, out, err = run(root, 'promote', 'T4', 'NOW', '--demote', 'T1', 'LATER',
                       '--session', KEY)
    assert rc == 0, err
    rc, data, err = rj(root, 'list', '--all')
    pris = dict((r['id'], r['pri']) for r in data)
    assert pris['T4'] == 'NOW' and pris['T1'] == 'LATER', pris

    # Atomicity: a refusal must leave BOTH files untouched. Here NOW stays at 1
    # (T4 is demoted out of it) but the demotion target overflows NEXT to 4, so the
    # PAIR is illegal while the promotion alone would have been fine -- exactly the
    # shape that lands half a swap if the writes are not staged.
    paths = (os.path.join(root, 'tasks', 'T6-the-group.md'),
             os.path.join(root, 'tasks', 'T4-later-gamma.md'))
    before = tuple(read(p) for p in paths)
    rc, out, err = run(root, 'promote', 'T6', 'NOW', '--demote', 'T4', 'NEXT',
                       '--session', KEY)
    assert rc == 2, (rc, out_text(out))
    assert 'NEXT would have 4 rows' in err, err
    assert tuple(read(p) for p in paths) == before, 'a refused --demote landed half a swap'


@case
def test_dep_add_refuses_cycle_and_unknown_id():
    root = good_tree('dep')
    rc, out, err = run(root, 'dep', 'add', 'T4', 'T99', '--session', KEY)
    assert rc == 2 and 'T99' in err, err
    rc, data, err2 = rj(root, 'show', 'T4')
    assert data['deps'] == [], data['deps']

    # T3 -> T2 exists; adding T2 -> T3 closes the loop and must be refused.
    rc, out, err = run(root, 'dep', 'add', 'T2', 'T3', '--session', KEY)
    assert rc == 2 and 'cycle' in err, err
    rc, data, err2 = rj(root, 'show', 'T2')
    assert data['deps'] == [], data['deps']

    # Self-dep is the degenerate cycle.
    rc, out, err = run(root, 'dep', 'add', 'T2', 'T2', '--session', KEY)
    assert rc == 2, err

    # A legal edge lands, and rm takes it away again.
    rc, out, err = run(root, 'dep', 'add', 'T4', 'T2', '--session', KEY)
    assert rc == 0, err
    rc, data, err2 = rj(root, 'show', 'T4')
    assert data['deps'] == ['T2']
    rc, out, err = run(root, 'dep', 'rm', 'T4', 'T2', '--session', KEY)
    assert rc == 0, err
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err


@case
def test_ready_excludes_hold_and_someday():
    """HOLD and SOMEDAY are excluded BY DEFINITION, not by a flag someone can turn
    off: a HOLD item with satisfied deps is still held."""
    root = good_tree('ready')
    rc, data, err = rj(root, 'ready')
    ids = [r['id'] for r in data]
    assert 'T5' not in ids, 'HOLD leaked into ready: %s' % ids
    assert 'T7' not in ids, 'SOMEDAY leaked into ready: %s' % ids
    assert 'T3' not in ids, 'T3 has an OPEN dep (T2) and is not ready'
    # T2 (NEXT, no deps), T4/T6 (LATER, no deps) and T1 (NOW) are the whole set.
    assert set(ids) == set(['T1', 'T2', 'T4', 'T6']), ids

    rc, out, err = run(root, 'ready')
    assert 'HOLD and SOMEDAY are excluded' in out_text(out)

    # Closing the dep makes T3 ready; HOLD/SOMEDAY still do not appear.
    run(root, 'close', 'T2', '-m', 'done', '--session', KEY)
    rc, data, err = rj(root, 'ready')
    ids = [r['id'] for r in data]
    assert 'T3' in ids and 'T5' not in ids and 'T7' not in ids, ids


@case
def test_board_ascii_under_cp1252():
    """The board must be pure ASCII even when the task body carries the warn glyph.

    This is run under PYTHONIOENCODING=ascii (errors=strict), which is STRICTER
    than the cp1252 console it models: any non-ASCII byte becomes a
    UnicodeEncodeError and a nonzero exit. Checked in-process it would pass
    trivially, which is the failure-by-passing this repo names as its house mode.

    PORT NOTE: the banner is now part of the board's output and is printed VERBATIM,
    so it is part of the ASCII surface too -- a UTF-8 banner is exactly the shape that
    would newly break a cp1252 console. The fixture banner therefore carries the warn
    badge as well, and the fold must cover it.
    """
    root = fresh('ascii', banner=(u'%s -- fixture banner with the warn badge %s.\n'
                                  % (KEY, WARN)))
    body = (u'%s The NOW row body carries the warn badge, an em dash -- '
            u'and a right arrow %s, because the repo docs do.\n\n'
            u'## Traps\n\n%s watch out.\n\n## Log\n') % (WARN, ARROW, WARN)
    write(os.path.join(root, 'tasks', 'T1-warned.md'),
          canon('T1', u'a title with %s in it' % WARN, pri='NOW',
                brief=u'a brief with %s in it' % WARN, body=body))
    place(root, 'T2', 'plain', title='plain', pri='NEXT')

    for argv in (['board'], ['show', 'T1'], ['list', '--all'], ['ready']):
        rc, out, err = run(root, *argv, env={'PYTHONIOENCODING': 'ascii'})
        assert rc == 0, ('%s exited %d\n%s' % (argv, rc, err))
        assert all(b < 128 for b in out), '%s emitted a non-ASCII byte' % argv
        assert err == '' or 'UnicodeEncodeError' not in err, err
    rc, out, err = run(root, 'board', env={'PYTHONIOENCODING': 'ascii'})
    text = out_text(out)
    assert '(!)' in text, 'the warn badge should be FOLDED, not dropped:\n' + text
    assert '\\u' not in text, 'the mapped glyphs should not need \\u escaping'
    # The file itself is untouched UTF-8 -- the fold is a view, not an edit.
    raw = read(os.path.join(root, 'tasks', 'T1-warned.md'))
    assert WARN.encode('utf-8') in raw


@case
def test_board_footer_names_every_advertised_verb():
    """The footer must name every op the board's own body points at, and only real ops.

    Filed because `ready` was missing from it while the board printed a ready COUNT three
    lines above -- the reader was told the number and not the verb (INTEGRATION.md section
    5.2). Fixing the string alone would leave the next omission to the next reader, so the
    property is asserted instead of the text: any command the board advertises in its body
    (`show <id>` under the NOW row, `ready` on the ready line) has to appear on the footer,
    and every footer entry has to be a subcommand `task.py` actually accepts.

    Sabotage, run before this was believed (fixwork/footer_sabotage.py; `<t>/` elides the
    absolute checkout path, as elsewhere in this file) -- drop 'ready' from NEXT_COMMANDS,
    which is literally the shipped defect::

        AssertionError: the board advertises `python <t>/task.py ready` in its body but
        the footer does not name 'ready'. A reader is told the number and not the verb.

    and the second half, `NEXT_COMMANDS = (... 'reddy')`::

        AssertionError: footer names 'reddy', which is not a task.py subcommand (known:
        ['board', 'close', 'comment', 'counts', 'dep', 'lint', 'list', 'new', 'promote',
        'ready', 'reopen', 'set', 'show', 'touch'])

    Baseline before and after each: `27 test(s), 0 failed`, so both reds are attributable
    to the edit. (The `known:` list in that transcript predates `ack` and `sync`; the
    assertion derives it from the live parser, so it did not need re-recording.)
    """
    root = good_tree('footer')
    rc, out, err = run(root, 'board')
    assert rc == 0, err
    text = out_text(out)
    body, footer = text.split('\nnext   ', 1)
    footer = 'next   ' + footer

    ops = set(TM.build_parser()._subparsers._group_actions[0].choices)
    for entry in TM.NEXT_COMMANDS:
        verb = entry.split()[0]
        assert verb in ops, ('footer names %r, which is not a task.py subcommand '
                             '(known: %s)' % (verb, sorted(ops)))
        assert entry in footer, 'footer lost %r:\n%s' % (entry, footer)

    # Every verb the BODY advertises must be reachable from the footer too. `asks` joined
    # 2026-09-27d (TK96): the board's `asks ...` line names it, same shape as `ready`.
    for verb in ('show', 'ready', 'asks'):
        assert verb in body, 'the board body no longer advertises %r:\n%s' % (verb, body)
        assert verb in [e.split()[0] for e in TM.NEXT_COMMANDS], (
            'the board advertises `python %s %s` in its body but the footer does not '
            'name %r. A reader is told the number and not the verb.'
            % (TASK_PY, verb, verb))

    # Wrapping, not truncation. Measured against the prog name the graduated tool actually
    # carries ("scripts/task.py"), NOT against this harness's absolute path -- the harness
    # invokes task.py by its full path, so asserting on that would be asserting about the
    # length of a checkout directory.
    lines = TM.footer_lines('scripts/task.py')
    assert len(lines) > 1, 'four commands should wrap, not sit on one long line'
    for line in lines:
        assert len(line) + 7 <= 85, 'footer line is %d chars: %r' % (len(line), line)
    assert '...' not in footer, 'a truncated footer is a command that does not run'


@case
def test_lint_clean_on_a_good_tree():
    """A check nobody can get green is as dead as one that never fires
    (docs/sabotage-procedure.md, "run the check against a CLEAN tree first").

    PORT NOTE: the count was `clean (11 checks` in the scratch original. RE-MEASURED
    2026-08-29 against the live tool -- `LINT_CHECKS` gained `check_banner` (check 12),
    so the literal is now `clean (12 checks`. The length is asserted independently of
    the printed string so that a check added without updating the header, or a header
    hard-coded past the list, is red rather than merely inconsistent.
    RE-MEASURED 2026-09-06c: `check_board_sync` (check 13) appended; `clean (13 checks`.
    RE-MEASURED at the 2026-09-06 cutover: check 13 retired with the board, the number
    is never reused, and the header reads `clean (12 checks` again.
    RE-MEASURED 2026-09-08: `check_read_first` appended as check 14 (13 stays retired and
    unreused, so the LIST is thirteen long while the highest NUMBER is fourteen -- that
    divergence is permanent and is why the header counts entries, not numbers).
    """
    root = good_tree('clean')
    assert len(TM.LINT_CHECKS) == 13, [c.__name__ for c in TM.LINT_CHECKS]
    rc, out, err = run(root, 'lint')
    assert rc == 0, 'clean tree is not green:\n%s\n%s' % (out_text(out), err)
    assert 'clean (13 checks' in out_text(out), out_text(out)
    # THIRTEEN entries since 2026-09-08. A clean tree must also report NO warnings --
    # a check that warns about a tree with nothing wrong is a check the next reader
    # learns to scroll past.
    assert 'WARN' not in out_text(out) + err, (out_text(out), err)
    rc, data, err = rj(root, 'lint')
    assert data['clean'] is True and data['violations'] == [], data
    assert data['parsed'] == 7, data
    assert data['checks'] == len(TM.LINT_CHECKS), data


@case
def test_id_is_the_address_not_the_path():
    """A rename or an archive move can never rot an inbound reference."""
    root = good_tree('address')
    src = os.path.join(root, 'tasks', 'T4-later-gamma.md')
    dst = os.path.join(root, 'tasks', 'T4-renamed-by-hand.md')
    os.rename(src, dst)
    rc, data, err = rj(root, 'show', 'T4')
    assert data['id'] == 'T4', data
    # A filename that disagrees with the id is still lint-clean here (it starts
    # with "T4-"), but one that does not is check 3's business.
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err


@case
def test_regression_empty_message_is_refused():
    """BUG FOUND 2026-08-21. argparse enforces that -m is PRESENT, not that it says
    anything, so ``close T2 -m ""`` closed the task and appended a dated Log heading
    with nothing under it. Observed before the fix::

        T2 closed 2026-08-21 -> .../tasks/closed/T2-beta.md
        rc=0

    A close with no outcome evidence, reached through the one op whose entire point
    is requiring evidence."""
    root = good_tree('emptymsg')
    for argv in (['close', 'T2', '-m', ''], ['close', 'T2', '-m', '   '],
                 ['comment', 'T2', '-m', ''], ['reopen', 'T2', '-m', '']):
        rc, out, err = run(root, *(argv + ['--session', KEY]))
        assert rc == 2, (argv, rc, out_text(out))
        assert 'empty message' in err or 'not closed' in err, (argv, err)
    assert os.path.exists(os.path.join(root, 'tasks', 'T2-next-alpha.md'))
    rc, out, err = run(root, 'close', 'T2', '-m', '-', '--session', KEY, stdin='\n\n')
    assert rc == 2, (rc, out_text(out))


@case
def test_regression_title_stays_on_one_line():
    """BUG FOUND 2026-08-21. A pasted two-line title was written straight into the
    frontmatter, and the damage was not local: EVERY op scans the tree, so the whole
    store became unusable, ``new`` included. Observed before the fix::

        task new: unparseable task file
          ...T4-line-one-line-two.md:4: not "key: value" -- 'line two'
    """
    root = good_tree('multiline')
    rc, out, err = run(root, 'new', 'line one\nline two', '--session', KEY)
    assert rc == 2 and 'ONE line' in err, (rc, err)
    rc, out, err = run(root, 'set', 'T2', 'title', 'a\nb', '--session', KEY)
    assert rc == 2 and 'ONE line' in err, (rc, err)
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err
    rc, out, err = run(root, 'new', 'x' * 101, '--session', KEY)
    assert rc == 2 and 'cap 100' in err, err


@case
def test_regression_bracketed_title_is_not_a_list():
    """BUG FOUND 2026-08-21. ``parse_value`` sniffed the BRACKETS instead of asking
    the key, so ``new "[wip]"`` wrote ``title: [wip]`` and read it back as the list
    ``['wip']``. Observed before the fix::

        task show: unparseable task file
          ...T5-wip.md: 'title' must be a plain scalar, not a list

    and the file was unreadable by every op from the moment it was created. A
    bracketed title is entirely ordinary ("[wip]", "[draft] rework the gate")."""
    root = good_tree('bracket')
    for title in ('[wip]', '[draft] rework the gate', '[a, b]', '[]'):
        rc, out, err = run(root, 'new', title, '--session', KEY)
        assert rc == 0, (title, err)
        new_id = out_text(out).split()[0]
        rc, data, err = rj(root, 'show', new_id)
        assert data['title'] == title, (title, data['title'])
        assert isinstance(data['title'], str), data['title']
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err

    # The converse must still hold: a hand-typed non-list `deps` is a parse error.
    p = os.path.join(root, 'tasks', 'T3-next-beta.md')
    write(p, read(p).decode('utf-8').replace('deps: [T2]', 'deps: T2'))
    rc, out, err = run(root, 'lint')
    assert rc == 1 and 'must be a flow list' in (out_text(out) + err), out_text(out) + err


@case
def test_regression_session_key_cannot_backdate_moved_below_created():
    """BUG FOUND 2026-08-21 (audit T4). ``--session`` was validated for SHAPE and not
    for its RELATION to ``created``, so a write op could manufacture the exact state
    its own lint rejects -- the tool sabotaging its own gate. Observed before the fix::

        $ python task.py touch P10 --session 2026-01-05
        P10 moved 2026-01-05
        $ python task.py lint          # exit 1
        FAIL: .../P10-....md: moved 2026-01-05 is before created 2026-08-16.

    Exit 0 on the write, red on the very next lint, on the file the tool had just
    written. The property under test is the general one: NO write op may leave the
    tree lint-red."""
    root = good_tree('backdate')
    path = os.path.join(root, 'tasks', 'T4-later-gamma.md')  # created 2026-08-21
    before = read(path)
    for argv in (['touch', 'T4'], ['comment', 'T4', '-m', 'note'],
                 ['set', 'T4', 'size', 'L'], ['dep', 'add', 'T4', 'T2'],
                 ['promote', 'T4', 'LATER'], ['close', 'T4', '-m', 'done']):
        rc, out, err = run(root, *(argv + ['--session', '2026-01-05']))
        assert rc == 2, (argv, rc, out_text(out), err)
        assert 'earlier than' in err and 'created 2026-08-21' in err, (argv, err)
        assert read(path) == before, '%s wrote the file it refused' % argv[0]
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err

    # The same key and any LATER key still work -- this refuses backdating, not the
    # flag. A lettered same-day key sorts AFTER the bare one, so it must be accepted.
    for key in (KEY, KEY + 'b', KEY + 'z'):
        rc, out, err = run(root, 'touch', 'T4', '--session', key)
        assert rc == 0, (key, err)
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err

    # THE OTHER DIRECTION, added 2026-08-21 (PROOF2.md section 4): a FUTURE key was
    # accepted silently -- `--session 2026-08-22` -> `P3 logged under 2026-08-22`, rc=0,
    # lint clean. Backdating was blocked relationally, which left forward-stamping as the
    # only remaining way to write a `moved` that no ledger entry can justify, and it reads
    # as FRESH to every staleness check until that day arrives. A session key names an
    # entry in docs/history/session-log.md; tomorrow's cannot exist yet.
    before = read(path)
    tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
    far = (datetime.date.today() + datetime.timedelta(days=400)).isoformat()
    for key in (tomorrow, tomorrow + 'b', far):
        rc, out, err = run(root, 'touch', 'T4', '--session', key)
        assert rc == 2, ('future key %s was accepted (rc=%d): %s'
                         % (key, rc, out_text(out)))
        assert 'in the FUTURE' in err, (key, err)
        assert read(path) == before, 'a refused future key still wrote the file'
    # ... and TODAY is not the future. The off-by-one here is the whole risk of the
    # check: a control that refuses today's own key would break every write op at once.
    rc, out, err = run(root, 'touch', 'T4', '--session',
                       datetime.date.today().isoformat() + 'z')
    assert rc == 0, ("today's own key must stay legal: %s" % err)

    # AND THE FLAG IS ACCEPTED ON BOTH SIDES OF THE VERB (same section). `--dir` is
    # global, so the natural transcription of the stub's line put `--session` before the
    # subcommand and got `error: argument op: invalid choice`, TRUE rc=2 -- a documented
    # instruction that fails when typed the obvious way.
    key = KEY + 'y'
    rc, out, err = run(root, 'touch', 'T4', '--session', key)      # after the verb
    assert rc == 0, err
    cmd = [sys.executable, TASK_PY, '--dir', root, '--session', key, 'touch', 'T4']
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = proc.communicate()
    assert proc.returncode == 0, ('--session before the verb was rejected: %s'
                                  % err.decode('utf-8', 'replace'))
    assert key in out.decode('ascii', 'replace'), out
    # Given twice with DIFFERENT values there is no defensible winner, so it is refused
    # rather than silently resolved.
    cmd = [sys.executable, TASK_PY, '--dir', root, '--session', KEY + 'y', 'touch', 'T4',
           '--session', KEY + 'x']
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = proc.communicate()
    assert proc.returncode == 2, out
    assert 'twice with different values' in err.decode('utf-8', 'replace'), err
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err


@case
def test_regression_a_lettered_created_does_not_lock_out_the_same_day():
    """BUG FOUND 2026-08-21d, on the COLD-SESSION DEMO -- i.e. by the single path this
    whole tool exists to serve. The migration stamps `created` from each board row's
    `moved`, and lettered board keys are normal, so the NOW row landed as
    `created: 2026-08-21b`. A letterless derived key sorts BEFORE it, so every write op
    with no explicit --session was refused for the rest of that calendar day::

        $ python scripts/task.py comment P3 -m "..."
        task comment: REFUSED
          --session 2026-08-21 is earlier than P3's created 2026-08-21b. [...]

    and nothing in HANDOFF-stub.md tells a cold session that --session exists. The fix
    (`resolve_key`) ADOPTS the key the task already carries when the clash is purely the
    letter on the same day. Three things are pinned, because the first attempt got two of
    them right and the third wrong -- it promoted only inside `stamp_and_render`, so the
    file said `moved: <today>b` under a `### <today>` log heading while printing
    `logged under <today>`: one write, three opinions about which session it was.

    Uses TODAY's real date on purpose. Every other case pins --session so nothing depends
    on the clock; this one is ABOUT the derived key, so pinning it would test nothing."""
    today = datetime.date.today().isoformat()
    root = fresh('sameday')
    os.makedirs(os.path.join(root, 'tasks', 'closed'))
    place(root, 'T1', 'the-now-row', title='the NOW row', pri='NOW', size='L',
          created=today + 'b', moved=today + 'b')
    for tid, slug in (('T2', 'a'), ('T3', 'b'), ('T4', 'c'), ('T5', 'd'), ('T6', 'e'),
                      ('T7', 'f')):
        place(root, tid, slug, title='row ' + slug, created=today, moved=today)

    rc, out, err = run(root, 'comment', 'T1', '-m', 'cold-session pickup')
    assert rc == 0, 'refused a derived key on a same-day lettered row: %s' % err
    # (a) the printed confirmation, (b) the frontmatter, (c) the log heading must all
    # name the SAME session.
    assert out_text(out).strip() == 'T1 logged under %sb' % today, out_text(out)
    text = read(os.path.join(root, 'tasks', 'T1-the-now-row.md')).decode('utf-8')
    assert 'moved: %sb' % today in text, text[:400]
    assert '### %sb' % today in text, text[-400:]
    assert ('### %s' % today + chr(10)) not in text, 'wrote a bare-key heading too'
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err

    # An EXPLICIT backdated key is still refused -- the reuse must not become a general
    # "quietly fix the key" behaviour, which would re-open the audit-T4 hole above.
    rc, out, err = run(root, 'touch', 'T1', '--session', '2026-01-05')
    assert rc == 2 and 'earlier than' in err, (rc, err)
    # And a row WITHOUT a lettered created is untouched: it still stamps the bare key.
    rc, out, err = run(root, 'touch', 'T2')
    assert rc == 0 and out_text(out).strip() == 'T2 moved %s' % today, out_text(out)


@case
def test_regression_set_parent_refuses_a_closed_parent():
    """BUG FOUND 2026-08-21 (audit T5). ``set ID parent <closed-id>`` was accepted and
    created precisely the state ``close`` refuses without ``--force``, so two write ops
    disagreed about one invariant. Observed before the fix::

        $ python task.py set P10 parent P1        # P1 is under closed/
        P10 parent = P1  (moved 2026-08-21)
        $ python task.py lint          # exit 1
        FAIL: .../P1-....md is CLOSED but still has open children ['P10']
    """
    root = good_tree('closedparent')
    run(root, 'close', 'T7', '-m', 'archived', '--session', KEY)
    path = os.path.join(root, 'tasks', 'T5-held-delta.md')
    before = read(path)

    rc, out, err = run(root, 'set', 'T5', 'parent', 'T7', '--session', KEY)
    assert rc == 2, (rc, out_text(out), err)
    assert 'is CLOSED' in err and 'T5' in err, err
    assert read(path) == before, 'a refused set still wrote the file'

    # `new --parent <closed-id>` is the same door from the other side.
    rc, out, err = run(root, 'new', 'orphan', '--parent', 'T7', '--session', KEY)
    assert rc == 2 and 'is CLOSED' in err, (rc, err)

    # A CLOSED child under a closed parent is an archived group, and stays legal.
    run(root, 'close', 'T5', '-m', 'held no longer', '--session', KEY)
    rc, out, err = run(root, 'set', 'T5', 'parent', 'T7', '--session', KEY)
    assert rc == 0, err
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err


@case
def test_regression_write_ops_refuse_an_already_invalid_record():
    """BUG FOUND 2026-08-21 (audit T6). Write ops trusted whatever the parser handed
    them, so a hand-corrupted record was re-emitted verbatim through the canonical
    writer with an exit 0 and no mention of any bad field. Observed before the fix, on
    a file carrying ``pri: URGENT!!``, ``size: XXL``, ``created: last tuesday``::

        $ python task.py touch P10
        P10 moved 2026-08-21
        rc=0

    The tool countersigned the damage. It must refuse, name every bad field, and NOT
    auto-repair -- there is no correct value to invent for "last tuesday", and guessing
    one erases the evidence."""
    root = good_tree('invalid')
    path = os.path.join(root, 'tasks', 'T4-later-gamma.md')
    write(path, canon('T4', 'later gamma', pri='URGENT!!', size='XXL',
                      created='last tuesday', labels=['Infra']))
    before = read(path)

    for argv in (['touch', 'T4'], ['comment', 'T4', '-m', 'note'],
                 ['set', 'T4', 'size', 'L'], ['promote', 'T4', 'LATER'],
                 ['dep', 'add', 'T4', 'T2'], ['close', 'T4', '-m', 'done']):
        rc, out, err = run(root, *(argv + ['--session', KEY]))
        assert rc == 2, (argv, rc, out_text(out), err)
        assert 'ALREADY invalid' in err, (argv, err)
        for bad in ("pri 'URGENT!!'", "size 'XXL'", "created is 'last tuesday'",
                    "label 'Infra'"):
            assert bad in err, (argv, bad, err)
        assert 'lint' in err, 'the refusal must point at the gate: %s' % err
        assert read(path) == before, '%s rewrote an invalid record' % argv[0]

    # It refuses only what lint already calls red -- a write op that refuses something
    # lint accepts would be a second, undocumented schema.
    rc, out, err = run(root, 'lint')
    assert rc == 1, out_text(out) + err

    # Reads still WORK on it: a viewer that hides damage is useless exactly when needed.
    rc, out, err = run(root, 'show', 'T4')
    assert rc == 0 and 'URGENT!!' in out_text(out), (rc, out_text(out), err)

    # And a hand repair unblocks every op again -- the refusal is not a dead end.
    write(path, canon('T4', 'later gamma', pri='LATER', size='?', created=KEY,
                      labels=['infra']))
    rc, out, err = run(root, 'touch', 'T4', '--session', KEY)
    assert rc == 0, err
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err


@case
def test_regression_reopen_names_the_row_it_refused():
    """BUG FOUND 2026-08-21 (audit T2). ``reopen``'s budget refusal reused ``new``'s
    placeholder row, so it named a task the caller had not mentioned and omitted the
    one they had. Observed before the fix::

        NOW would have 2 rows, budget 1: P3 (leg 7 4c-ii ...); <new> ((the new task))

    A caller cannot tell from that which reopen just failed."""
    root = good_tree('reopenname')
    run(root, 'close', 'T1', '-m', 'shipped', '--session', KEY)
    run(root, 'promote', 'T2', 'NOW', '--session', KEY)
    rc, out, err = run(root, 'reopen', 'T1', '-m', 'not shipped after all',
                       '--session', KEY)
    assert rc == 2, (rc, out_text(out))
    assert '<new>' not in err and '(the new task)' not in err, err
    assert 'T1 (the NOW row)' in err, err
    assert 'T2 (next alpha)' in err, 'the blocking row must be named too: %s' % err
    assert os.path.exists(os.path.join(root, 'tasks', 'closed', 'T1-the-now-row.md'))


@case
def test_regression_zero_now_message_is_true_of_zero():
    """BUG FOUND 2026-08-21 (audit T3). ``check_pri_budget`` printed the ``> 1``
    branch's explanation on a count of ZERO, beside a bare ``-`` where the id list
    goes. Observed before the fix::

        FAIL: found 0 open NOW row(s) -, must be exactly 1. NOW is what an unassigned
        session picks up; two of them is no ranking at all.

    A FAIL that describes a situation the tree is not in, in the text a session pastes
    as evidence. One check, one message, true on both sides of the ``!=``."""
    root = good_tree('nowmsg')
    run(root, 'promote', 'T1', 'LATER', '--session', KEY)
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    assert rc == 1, text
    line = [l for l in text.split('\n') if 'open NOW row(s)' in l]
    assert len(line) == 1, text
    assert 'found 0 open NOW row(s) (none)' in line[0], line[0]
    assert 'two of them' not in line[0], line[0]

    # The same message on the other side of the !=, now naming both rows.
    run(root, 'promote', 'T1', 'NOW', '--session', KEY)
    p = os.path.join(root, 'tasks', 'T5-held-delta.md')
    write(p, read(p).decode('utf-8').replace('pri: HOLD', 'pri: NOW'))
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    line = [l for l in text.split('\n') if 'open NOW row(s)' in l]
    assert rc == 1 and len(line) == 1, text
    assert 'found 2 open NOW row(s) (T1, T5)' in line[0], line[0]


@case
def test_regression_comment_keeps_the_blank_line_before_the_next_section():
    """BUG FOUND 2026-08-21 (audit T7). ``append_log`` worked on the raw line list with
    no notion of where the Log SECTION ends. On a file with a section after ``## Log``
    the same-key branch ate the blank line before it, once per append::

        ...pointer.\\n\\nappended\\n## Notes\\n\\ntrailing section...
        ...pointer.\\n\\nappended\\n\\nsecond\\n## Notes\\n\\ntrailing section...

    and the new-key branch appended at end of BODY, i.e. under ``## Notes`` rather than
    under ``## Log``. The trailing section was never eaten; the file simply drifted out
    of canonical shape and the ledger stopped being contiguous."""
    root = good_tree('logspacing')
    body = ('Summary.\n\n## Read first\n\n- pointer.\n\n'
            '## Log\n\n### %s\n\nexisting\n\n'
            '## Notes\n\ntrailing section that must not be eaten\n' % KEY)
    place(root, 'T9', 'log-not-last', title='log is not last', body=body)
    path = os.path.join(root, 'tasks', 'T9-log-not-last.md')

    run(root, 'comment', 'T9', '-m', 'appended', '--session', KEY)
    text = read(path).decode('utf-8')
    assert 'existing\n\nappended\n\n## Notes\n' in text, repr(text)

    run(root, 'comment', 'T9', '-m', 'second', '--session', KEY)
    text = read(path).decode('utf-8')
    assert 'appended\n\nsecond\n\n## Notes\n' in text, repr(text)
    assert text.count('### %s' % KEY) == 1, repr(text)

    # A NEW session key belongs inside the Log section, before ## Notes -- not at the
    # end of the file under someone else's heading.
    run(root, 'comment', 'T9', '-m', 'third', '--session', KEY + 'b')
    text = read(path).decode('utf-8')
    assert text.index('### %sb' % KEY) < text.index('## Notes'), repr(text)
    assert 'third\n\n## Notes\n' in text, repr(text)
    assert text.endswith('trailing section that must not be eaten\n'), repr(text)
    assert '\n\n\n' not in text, 'double blank line: %r' % text
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err

    # Instrument control: Log-LAST files (every file this tool writes) are unchanged
    # by the fix, so the byte-identity contract still holds for them.
    rc, out, err = run(root, 'comment', 'T6', '-m', 'ordinary', '--session', KEY)
    assert rc == 0, err
    text = read(os.path.join(root, 'tasks', 'T6-the-group.md')).decode('utf-8')
    assert text.endswith('## Log\n\n### %s\n\nordinary\n' % KEY), repr(text)


@case
def test_lint_prints_one_violation_per_line():
    """The lint text IS the evidence a sabotage record quotes, so it has to be
    pasteable: one FAIL per line, no interleaved blanks."""
    root = good_tree('fmt')
    sab_labels(root)
    sab_filenames(root)
    rc, out, err = run(root, 'lint')
    assert rc == 1
    fails = [l for l in err.split('\n') if l.strip().startswith('FAIL:')]
    assert len(fails) == 2, err
    body = err[err.index('FAIL:'):].rstrip('\n')
    assert '\n\n' not in body, 'blank line between violations:\n%r' % body


@case
def test_unknown_id_is_a_refusal_not_a_traceback():
    root = good_tree('unknown')
    for argv in (['show', 'T404'], ['touch', 'T404'], ['comment', 'T404', '-m', 'x'],
                 ['close', 'T404', '-m', 'x'], ['promote', 'T404', 'NOW']):
        rc, out, err = run(root, *argv)
        assert rc == 2, (argv, rc, out_text(out), err)
        assert 'Traceback' not in err, (argv, err)
        assert 'T404' in err, (argv, err)


@case
def test_counts_is_the_one_home_for_a_live_figure():
    """The `counts` op exists to DELETE a restated number, not to add a feature.

    task.py's docstring said "83 task file(s)" while the live tree held 99 -- ZT-P3-5
    recurring inside the tool built to cure it. `counts` derives the figure, and every
    other surface is expected to point at it rather than repeat it.
    """
    root = good_tree('counts')
    rc, data, err = rj(root, 'counts')
    assert rc == 0, err
    assert data['total'] == 7 and data['open'] == 7 and data['closed'] == 0, data
    assert data['disk_total'] == data['total'], data
    assert data['floor_now'] == 7, data
    assert data['floor_config'] == 7, data
    # It tracks the tree rather than a constant: close one, and open/closed move while
    # the TOTAL (the only monotone quantity, and therefore the floor's subject) does not.
    rc, out, err = run(root, 'close', 'T7', '-m', 'shipped', '--session', KEY)
    assert rc == 0, err
    rc, data, err = rj(root, 'counts')
    assert (data['open'], data['closed'], data['total']) == (6, 1, 7), data
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err
    # And a corpus that GROWS never reddens the floor.
    rc, out, err = run(root, 'new', 'a brand new item', '--session', KEY)
    assert rc == 0, err
    rc, data, err = rj(root, 'counts')
    assert data['total'] == 8 and data['floor_now'] == 8, data
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err


@case
def test_the_moved_updated_split_survives_automation():
    """The whole reason there are two stamps: a housekeeping write must NOT move `moved`.

    `moved` answers "when did a session last make PROGRESS", and `board` reads it to warn
    about neglected NOW/NEXT rows. If a housekeeping pass -- a cheap model recording a
    review that changed nothing, a scheduled mechanical field fix -- could bump `moved`,
    then a neglected row would look fresh forever and the staleness warning could never
    fire again. A check that cannot fire is this repo's declared house failure mode, so
    the property is asserted here rather than described in SPEC.md and hoped for.

    PORT NOTE (2026-08-29): the scratch original ran on `good_tree`, whose tasks are all
    `source: hand`. `ack` then REFUSED a hand-filed task outright (spec A2.1), so the
    fixture became `sync_tree` -- the same seven tasks with T1..T4/T6 marked
    `source: board` -- and step 6's closed-task ack moved from T7 (hand) to T4 (board).
    CUTOVER NOTE (2026-09-06): `ack` is retired, and the updated-only write a review
    makes is `comment --mechanical`. Steps 2, 5 and 6 use it; nothing about the stamp
    property changed, and the fixture stays `sync_tree` so the ledger of what this case
    ran on is continuous.

    Sabotage, run before this was believed -- `op_ack` calling the progress path
    (`stamp_and_render(task, key, True)`, the one-word edit a refactor makes when it
    notices two call sites differ only by a constant)::

        AssertionError: ack moved `moved` 2026-08-21b -> 2026-08-21c: an acknowledgement
        just laundered a stale row into a fresh one

    and the mirror, `progress()` hard-wired to True so `--mechanical` is accepted and
    ignored -- the failure mode where the flag exists and does nothing::

        AssertionError: set --mechanical moved `moved` 2026-08-21b -> 2026-08-21d

    Baseline before and after each: `32 test(s), 0 failed`. Both are now permanent cases:
    test_sabotage_wp_ack_does_not_move_moved / test_sabotage_wp_mechanical_is_honoured
    (the first re-pointed at `comment --mechanical` at the cutover, same sabotage).
    """
    root = sync_tree('stamps')
    path = os.path.join(root, 'tasks', 'T2-next-alpha.md')

    def stamps():
        fm = dict(TM.parse_file(read(path).decode('utf-8'), path)[0])
        return fm['moved'], fm['updated']

    assert stamps() == (KEY, KEY), stamps()

    # 1. A PROGRESS op bumps BOTH. `comment` is the workhorse and it is real work.
    rc, out, err = run(root, 'comment', 'T2', '-m', 'did the thing',
                       '--session', KEY + 'b')
    assert rc == 0, err
    assert stamps() == (KEY + 'b', KEY + 'b'), stamps()

    # 2. `comment --mechanical` bumps `updated` ONLY -- and says so, because a caller
    #    who cannot see the difference will assume the tool did the obvious thing.
    rc, out, err = run(root, 'comment', 'T2', '-m', 'reviewed; body still true',
                       '--mechanical', '--session', KEY + 'c')
    assert rc == 0, err
    moved, updated = stamps()
    assert moved == KEY + 'b', (
        'comment --mechanical moved `moved` %sb -> %s: a review just laundered a stale '
        'row into a fresh one' % (KEY, moved))
    assert updated == KEY + 'c', stamps()
    assert '(updated only)' in out_text(out), out_text(out)

    # 3. --mechanical does the same for the field ops a housekeeping TOOL emits.
    rc, out, err = run(root, 'set', 'T2', 'size', 'L', '--mechanical',
                       '--session', KEY + 'd')
    assert rc == 0, err
    moved, updated = stamps()
    assert moved == KEY + 'b', (
        'set --mechanical moved `moved` %sb -> %s' % (KEY, moved))
    assert updated == KEY + 'd', stamps()

    # 4. ... and WITHOUT the flag the same op is progress. The flag is the only
    #    difference, which is what makes the rule mechanical rather than a judgement.
    rc, out, err = run(root, 'set', 'T2', 'size', 'M', '--session', KEY + 'e')
    assert rc == 0, err
    assert stamps() == (KEY + 'e', KEY + 'e'), stamps()

    # 5. The invariant that makes the pair checkable at rest: updated >= moved, always.
    #    A housekeeping write with an EARLIER key would break it, so it is refused
    #    rather than written.
    rc, out, err = run(root, 'comment', 'T2', '-m', 'backdated', '--mechanical',
                       '--session', KEY + 'd')
    assert rc == 2, (rc, out_text(out), err)
    assert 'earlier than' in err and 'moved' in err, err

    # 6. A closed task can still be commented on, with and without the flag -- which is
    #    exactly why `updated` is a separate field from `closed`.
    rc, out, err = run(root, 'close', 'T4', '-m', 'done', '--session', KEY + 'b')
    assert rc == 0, err
    rc, out, err = run(root, 'comment', 'T4', '-m', 'a late note',
                       '--session', KEY + 'c')
    assert rc == 0, err
    rc, out, err = run(root, 'comment', 'T4', '-m', 'archived; nothing to add',
                       '--mechanical', '--session', KEY + 'd')
    assert rc == 0, err
    closed_path = os.path.join(root, 'tasks', 'closed', 'T4-later-gamma.md')
    fm = dict(TM.parse_file(read(closed_path).decode('utf-8'), closed_path)[0])
    assert (fm['closed'], fm['moved'], fm['updated']) == (
        KEY + 'b', KEY + 'c', KEY + 'd'), fm
    # T4 is closed while the note's old board prose still lists it. Before the cutover
    # that was drift check 13 reported; now it is prose the tool does not read.
    assert_intact_but_drifted(root)


@case
def test_source_is_written_once_and_never_again():
    """`source` replaces SYNC-SPEC.md section 3's `sync-state.json`, so it has to be
    trustworthy at rest: provenance a later op can rewrite is provenance that will
    eventually disagree with the Log entry under it, and a second state file was rejected
    precisely because it can drift from the corpus.

    The immutability MECHANISM is that no op writes the field after `new` -- there is no
    flag to defeat, which is why the check below is a `set` refusal and not a `--force`.
    Sabotage: adding 'source' to SETTABLE, the one-word edit that makes the field
    mutable. Observed with it added::

        AssertionError: ('`set source` was ACCEPTED (rc 0): provenance is now editable',)

    ONE EXCEPTION existed for the last hours of the trial (2026-09-06c to the cutover
    the same day), and it took no value from a human: `ack` on a `source: hand` task
    whose id HAD a board row flipped it to `board`. `ack` retired with the board, so
    since the cutover the mechanism is exact again: NO op writes the field after `new`.
    The `set` refusal pinned here never changed.
    """
    root = good_tree('prov')
    rc, out, err = run(root, 'new', 'a synced row', '--source', 'board', '--session', KEY)
    assert rc == 0, err
    rc, data, err = rj(root, 'show', 'T8')
    assert data['source'] == 'board', data

    # The default is `hand`, because the default caller is a human typing `new`.
    rc, out, err = run(root, 'new', 'a typed row', '--session', KEY)
    assert rc == 0, err
    rc, data, err = rj(root, 'show', 'T9')
    assert data['source'] == 'hand', data

    # A repo-relative path is the third form, and it is the one sync keys off.
    rc, out, err = run(root, 'new', 'an audited row', '--session', KEY,
                       '--source', 'docs/perf-round6-audit-2026-08.md')
    assert rc == 0, err
    rc, data, err = rj(root, 'show', 'T10')
    assert data['source'] == 'docs/perf-round6-audit-2026-08.md', data

    # Immutable: no op writes it after creation.
    rc, out, err = run(root, 'set', 'T8', 'source', 'hand', '--session', KEY)
    assert rc == 2, ('`set source` was ACCEPTED (rc %d): provenance is now editable' % rc,)
    assert 'IMMUTABLE' in err, err
    rc, data, err = rj(root, 'show', 'T8')
    assert data['source'] == 'board', data

    # Refused at the seam, not stored and linted later: a near-miss of a fixed value is a
    # typo, and a vocabulary that admits typos answers no query.
    for bad in ('Board', 'handoff', '/etc/passwd', '../outside.md', ''):
        rc, out, err = run(root, 'new', 'bad source %r' % bad, '--source', bad,
                           '--session', KEY)
        assert rc == 2, ('--source %r was accepted' % bad, out_text(out))
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err


@case
def test_related_is_navigation_and_deliberately_not_a_graph():
    """`related` resolves and refuses self-reference, and is NOT cycle-checked.

    The absence is the point. `A related B` + `B related A` is the NORMAL state of a
    symmetric-ish navigation link, so a cycle check would call the normal state a
    violation; `deps` earns one because a dep cycle means nothing in it can ever be
    ready, which is a real consequence in a real query. This test asserts the mutual pair
    lints CLEAN, so a later session that "fixes" the missing cycle check turns this red
    instead of quietly outlawing a supported shape.

    `show` prints the INCOMING links because the field is one-directional on disk (no
    reciprocity rule -- a hand-maintained inverse is the rot machine this format exists
    without), so without the computed reverse, half of every link is invisible from the
    end that did not write it.
    """
    root = good_tree('rel')
    rc, out, err = run(root, 'set', 'T2', 'related', 'T3,T5', '--session', KEY)
    assert rc == 0, err
    rc, out, err = run(root, 'set', 'T3', 'related', 'T2', '--session', KEY)
    assert rc == 0, err
    rc, out, err = run(root, 'lint')
    assert rc == 0, ('the mutual pair T2<->T3 is NORMAL for a navigation link and must '
                     'lint clean:\n%s\n%s' % (out_text(out), err))

    # Incoming, computed on read. T5 never wrote anything and still knows about T2.
    rc, data, err = rj(root, 'show', 'T5')
    assert data['related'] == [] and data['related_in'] == ['T2'], data
    rc, out, err = run(root, 'show', 'T5')
    assert 'related (incoming' in out_text(out) and 'T2' in out_text(out), out_text(out)

    # Refusals: self, unknown id, duplicate.
    for value, why in (('T2', 'self'), ('T99', 'unknown id'), ('T3,T3', 'duplicate')):
        rc, out, err = run(root, 'set', 'T2', 'related', value, '--session', KEY)
        assert rc == 2, ('related %r (%s) was accepted' % (value, why), out_text(out))
    rc, data, err = rj(root, 'show', 'T2')
    assert data['related'] == ['T3', 'T5'], data


@case
def test_parent_depth_warns_and_stays_green():
    """Check 11 WARNS about a parent chain deeper than two levels, and never fails.

    Two properties, and the second is the one that is easy to lose: the warning FIRES on
    a three-level chain (a check that cannot fire is not a check), and the exit code
    stays 0 (a warning that reddens the gate is a violation wearing a softer word, and
    the predictable response to it is flattening the tree to get green -- losing the
    grouping the depth was expressing).

    PORT NOTE: the two `clean (11 checks` literals were RE-MEASURED to `12` for
    `check_banner`, to `13` for `check_board_sync` (2026-09-06c), and back to `12` when
    check 13 retired at the cutover; the warning-count and rollup assertions are
    unchanged.
    """
    root = good_tree('depth')
    rc, out, err = run(root, 'lint')
    assert rc == 0 and 'WARN' not in out_text(out) + err, (out_text(out), err)

    # T4's parent is T6, so hanging T8 off T4 is three levels: T8 -> T4 -> T6.
    place(root, 'T8', 'deep-one', title='a grandchild', pri='LATER', size='S',
          parent='T4')
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    assert rc == 0, ('depth is a WARNING, not a violation -- exit %d:\n%s' % (rc, text))
    assert 'WARN' in text and 'T8 -> T4 -> T6' in text, text
    assert 'clean (13 checks' in out_text(out), out_text(out)
    assert '1 warning(s)' in out_text(out), out_text(out)

    rc, data, err = rj(root, 'lint')
    assert data['clean'] is True and data['violations'] == [], data
    assert len(data['warnings']) == 1 and 'T8' in data['warnings'][0], data

    # ONE LINE PER DISTINCT FACT (PROOF4.md section 6 bug C). A single re-parent of `R6`
    # onto `TK52` produced 37 identical WARN lines on the live corpus -- one per
    # descendant, all naming the same cause and the same fix. A reader who has to work out
    # that 37 lines are one fact is a reader who scrolls past the warnings, so the rollup
    # is not cosmetic: it is the difference between a report that is read and one that is
    # not. Three more grandchildren here, all deep for the SAME reason, must still be ONE
    # line -- and the line must still name the whole chain and count the others.
    #
    # Sabotage (sync_sabotage.py S13), run before this was believed -- the grouping key
    # changed from the ancestor chain to the whole chain (`key = tuple(chain)`), the
    # plausible "why is the first element dropped?" tidy-up, which makes every task its
    # own group again. Literal, clipped at the first entry of the four::
    #
    #     assert len(warns) == 1, (
    #     AssertionError: 4 tasks deep for ONE reason produced 4 WARN lines; the reader
    #     has to work out they are one fact: ['  WARN: <t>/testtmp/depth/tasks/
    #     T10-deep-three.md: parent chain is 3 levels deep (T10 -> T4 -> T6), over the 2
    #     this corpus is shaped for. ...', '  WARN: ...T11-deep-four.md: ...', ...]
    for tid, slug in (('T9', 'deep-two'), ('T10', 'deep-three'), ('T11', 'deep-four')):
        place(root, tid, slug, title='another grandchild', pri='LATER', size='S',
              parent='T4')
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    warns = [l for l in text.split('\n') if 'WARN' in l]
    assert rc == 0, text
    assert len(warns) == 1, (
        '4 tasks deep for ONE reason produced %d WARN lines; the reader has to work out '
        'they are one fact: %s' % (len(warns), warns))
    assert 'T10 -> T4 -> T6' in warns[0], warns[0]
    assert 'SAME FACT, 3 more task(s)' in warns[0], warns[0]
    assert 'T11' in warns[0] and 'T8' in warns[0] and 'T9' in warns[0], warns[0]
    assert '1 warning(s)' in out_text(out), out_text(out)

    # A task deep for a DIFFERENT reason is a different fact and keeps its own line.
    place(root, 'T12', 'other-branch', title='a child of T3', pri='LATER', size='S',
          parent='T3')
    place(root, 'T13', 'other-deep', title='a grandchild of T3', pri='LATER', size='S',
          parent='T12')
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    warns = [l for l in text.split('\n') if 'WARN' in l]
    assert rc == 0 and len(warns) == 2, (len(warns), warns)
    assert any('T13 -> T12 -> T3' in l for l in warns), warns
    for tid in ('T9', 'T10', 'T11', 'T12', 'T13'):
        for name in os.listdir(os.path.join(root, 'tasks')):
            if name.startswith(tid + '-'):
                os.remove(os.path.join(root, 'tasks', name))

    # Two levels is the shape this corpus actually uses (R6 over its children) and must
    # stay silent, or the warning is noise from the first day.
    os.remove(os.path.join(root, 'tasks', 'T8-deep-one.md'))
    place(root, 'T8', 'flat-one', title='a child', pri='LATER', size='S', parent='T6')
    rc, out, err = run(root, 'lint')
    assert rc == 0 and 'WARN' not in out_text(out) + err, (out_text(out), err)


@case
def test_a_missing_floor_is_a_violation_not_a_default():
    """No default for `min_tasks_parsed`, because a guessed floor IS a floor with
    headroom -- SPEC.md's example value 5 shipped against 99 files and let 57 of them be
    deleted silently. A config that declares no floor must say so out loud, and `new`
    must refuse rather than invent an id prefix. Observed before this change: a config
    missing both keys linted clean and minted `T1`."""
    root = good_tree('nofloor')
    cfg = os.path.join(root, 'tasks', 'config.json')
    data = json.loads(read(cfg).decode('utf-8'))
    del data['min_tasks_parsed']
    del data['id_prefix']
    write(cfg, json.dumps(data, indent=2) + '\n')
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    assert rc == 1 and 'declares no `min_tasks_parsed` floor' in text, text
    assert 'task.py counts' in text, text
    rc, out, err = run(root, 'new', 'what does this mint', '--session', KEY)
    assert rc == 2 and 'no "id_prefix"' in err, (rc, err)


@case
def test_a_disabled_floor_is_refused_not_accepted():
    """BUG FOUND 2026-08-21 (PROOF2.md section 2). The floor's VALUE was read with
    ``int(...)`` and never validated, so the instrument control could be switched off by
    editing one config value -- which is the failure mode this whole tool exists to
    prevent, applied to the thing that is supposed to notice it.

    Observed BEFORE the fix, on the live corpus, all three TRUE rc=0::

        min_tasks_parsed=0    -> task lint: clean (10 checks, 99 task file(s) parsed)
        min_tasks_parsed=-5   -> task lint: clean (10 checks, 99 task file(s) parsed)
        min_tasks_parsed='99' -> task lint: clean (10 checks, 99 task file(s) parsed)

    ``0`` is verbatim what ``check_min_parsed``'s own docstring calls "a check that passes
    forever"; ``'99'`` was green by luck (``int('99')`` happened to compare); ``-5`` is a
    floor nothing can fall below.

    The boundary is pinned in BOTH directions on purpose. ``1`` must stay GREEN: a floor
    of 1 is a *lowering*, and lowering is a reviewed edit this check does not get to veto.
    Only a value that cannot fire at all is refused. Without the green half this test
    would pass just as well against a check that refuses every floor, which is a different
    tool.
    """
    root = good_tree('badfloor')
    cfg = os.path.join(root, 'tasks', 'config.json')

    def with_floor(value):
        data = json.loads(read(cfg).decode('utf-8'))
        data['min_tasks_parsed'] = value
        write(cfg, json.dumps(data, indent=2) + '\n')
        rc, out, err = run(root, 'lint')
        return rc, out_text(out) + err

    for value in (0, -5, '99', '7', 3.0, True, None, 'seven'):
        rc, text = with_floor(value)
        assert rc == 1, ('min_tasks_parsed=%r linted clean (rc=%d): a floor that cannot '
                         'fire is a disabled control, not a lowered one.\n%s'
                         % (value, rc, text))
        assert 'expected a positive integer' in text, (value, text)
        assert 'config.json' in text and repr(value) in text, (
            'the refusal must name the config path and the bad value: %r' % text)

    # The green half: a real, positive, LOWERED floor is still accepted, and the corpus
    # check below it still runs.
    rc, text = with_floor(1)
    assert rc == 0 and 'clean' in text, ('a floor of 1 is a lowering, not a disabling, '
                                         'and must stay green: %s' % text)
    rc, text = with_floor(7)
    assert rc == 0 and 'clean' in text, text
    rc, text = with_floor(8)
    assert rc == 1 and 'parsed only 7 task file(s)' in text, (
        'the floor must still FIRE on a real shortfall -- otherwise this test is happy '
        'with a check that only ever validates its own input: %s' % text)


@case
def test_new_ratchets_the_floor_to_the_measured_total_and_never_lowers_it():
    """`new` raises `min_tasks_parsed` to the measured file total itself (2026-09-06).

    config.json's provenance string records the manual ratchet being FORGOTTEN in three
    consecutive sessions (2026-08-31, 2026-08-31b, 2026-09-05b), each in the identical
    shape -- file a row, leave the floor, let `tests-tile:1/4` go red on `floor N vs N+1
    files on disk`, re-run the tile -- and each time names this fix. Observed BEFORE the
    fix, on a fresh tree with floor 1: two `new`s left `min_tasks_parsed` at 1 against 2
    files on disk, i.e. one file of headroom, which is the same defect as ninety-four.

    Pinned in BOTH directions, because `counts` refuses to write the floor on the
    argument that a self-raising floor "re-seals every time it is breached":
      * zero-headroom tree, `new`  -> floor +1 (1 -> 2), lint clean, and the config's
        provenance text is byte-identical apart from that one integer (no json.dump
        round-trip);
      * a BREACH (floor 9 over 2 files) is NOT sealed -- `new` leaves 9 alone and lint
        still reports `parsed only 3 task file(s)`; the path only ever closes headroom.
    """
    root = fresh('ratchet', config={'min_tasks_parsed': 1})
    cfg = os.path.join(root, 'tasks', 'config.json')
    before = read(cfg).decode('utf-8')
    # `--pri NOW` only so that lint's exactly-one-NOW check (unrelated) stays green.
    rc, out, err = run(root, 'new', 'first', '--pri', 'NOW', '--session', KEY)
    assert rc == 0, err
    # 1 file against floor 1: max(1, 1) -- nothing to raise, nothing printed.
    assert 'floor' not in out_text(out), out_text(out)
    assert read(cfg).decode('utf-8') == before, 'a no-op ratchet must not rewrite the file'

    rc, out, err = run(root, 'new', 'second', '--session', KEY)
    assert rc == 0, err
    text = out_text(out)
    assert first_match(text, r'^floor +min_tasks_parsed 1 -> 2') is not None, text
    after = read(cfg).decode('utf-8')
    assert json.loads(after)['min_tasks_parsed'] == 2, after
    assert after == before.replace('"min_tasks_parsed": 1', '"min_tasks_parsed": 2'), (
        'the ratchet must be a one-integer substitution on the raw text, not a '
        're-serialisation:\n%s' % after)
    rc, text = lint_text(root)
    assert rc == 0 and 'clean' in text, text

    # The breach half. A floor ABOVE the corpus means files were lost; `new` must not
    # bring the floor down to meet what is left.
    write(cfg, after.replace('"min_tasks_parsed": 2', '"min_tasks_parsed": 9'))
    rc, out, err = run(root, 'new', 'third', '--session', KEY)
    assert rc == 0, err
    assert 'floor' not in out_text(out), out_text(out)
    assert json.loads(read(cfg).decode('utf-8'))['min_tasks_parsed'] == 9
    rc, text = lint_text(root)
    assert rc == 1 and 'parsed only 3 task file(s)' in text, (
        'a breach must stay red after `new`; the ratchet only closes headroom:\n%s' % text)


@case
def test_shipped_config_is_measured_not_an_example():
    """The three knobs in the SHIPPED config are the ones that were copied out of
    SPEC.md section 6's example block and never checked against the tree they guard.

    This pins the properties, not the values: the floor equals the measured corpus (zero
    headroom), `stale_days` is longer than the longest gap between working days in the
    repo's own history, each knob carries written provenance, and the id prefix does not
    collide with a non-task name. All three were wrong on 2026-08-21 -- floor 5 against 99
    files, prefix "T" whose first minted id `T1` is the set-engine correctness theorem,
    and a bare 14 with no derivation anywhere.

    PORT NOTE -- THE PREFIX CLAUSE HAD TO CHANGE, AND THIS IS WHY. The scratch version
    asserted ZERO repo-wide occurrences of `\\bPREFIX\\d+\\b`. That was a CHOICE-TIME
    measurement and it only stayed true because the corpus it minted into lived under
    `.scratch/`, which the scan excluded. The corpus is tracked now: the prefix names 53
    live tasks, cited across `HANDOFF.md`, the ledger and the tool itself, so a zero-hit
    assertion is simply unmeasurable and would have to be deleted rather than adapted.

    What survives, and what is asserted instead, is the property the original was
    protecting -- "an address that is already a name is unresolvable by grep": every
    minted-shape token found OUTSIDE `tasks/` must RESOLVE to an id the corpus knows.
    That keeps the discriminating power (under prefix "T" the formal docs are full of
    `T1`/`T4`/`T7` that resolve to nothing) and it is measurable today.

    THE EXPECTATION IS NOW THE EMPTY SET, AND IT USED TO BE `{TK99}`. The one tolerated
    token was a deliberately hypothetical id inside `scripts/task.py`'s comment on where an
    id comes from. That exception was a TIME BOMB rather than a fact: the series mints
    upward, so it was going to resolve the day the corpus reached 99 -- which happened on
    2026-09-22, when a real `TK99` row was filed and this pin went RED on its token
    DISAPPEARING. That is precisely what the `==` was chosen to catch, and the review it
    demanded concluded: an exception that any future mint can silently delete is weaker than
    no exception at all. The comment now reads `P3` -- the id that sentence is already about,
    so it reads better and is unmintable by construction -- and the invariant is the strict
    one: EVERY minted-shape token outside `tasks/` resolves to an id the corpus knows. Zero
    headroom and zero exceptions, the same contract as `MIN_TESTS_ALL`.

    SABOTAGE ON THE STRENGTHENED FORM (2026-09-22), because a pin whose expectation was just
    widened to `set()` could pass by scanning nothing. A throwaway `docs/*.md` carrying one
    invented token of the minted shape (the prefix followed by four digits) reddened it; the
    observed message named that token and the file it was first seen in, and deleting the
    file returned it to green. The `scanned > 100` assertion above is the instrument control
    for the other half -- a scan that walks nothing also reports `set()`.

    THE TOKEN IS DESCRIBED HERE AND NOT QUOTED, AND THAT IS ITSELF THE EVIDENCE. This file
    is a `.py` inside the scan, so pasting the literal sabotage token into this docstring
    puts it in the corpus and reddens this pin FOREVER -- observed on 2026-09-22, when the
    first draft of this paragraph did exactly that and the failure then reported the token
    against this file rather than against the probe. A sabotage record must not re-arm the
    thing it documents; describe an unresolvable token, never spell one.
    """
    # The corpus is the one task.py last owned (LEGACY_CORPUS_REV): the record engine owns
    # tasks/ since 2026-11-03 (context-engine CE-167). The token scan below stays LIVE.
    legacy = live_copy('shipped_config')
    tasks = os.path.join(legacy, 'tasks')
    cfg = json.loads(read(os.path.join(tasks, 'config.json')).decode('utf-8'))

    on_disk = sum(TM.disk_md_count(tasks))
    assert cfg['min_tasks_parsed'] == on_disk, (
        'floor %r vs %d files on disk: zero headroom means EQUAL, and the value to paste '
        'is printed by `task.py counts`' % (cfg.get('min_tasks_parsed'), on_disk))

    prov = cfg.get('_provenance') or {}
    for knob in ('id_prefix', 'min_tasks_parsed', 'stale_days'):
        assert len(prov.get(knob, '')) > 120, (
            '%s carries no written provenance; JSON has no comments, so an unexplained '
            'tuned number is indistinguishable from a copied example' % knob)

    # Every id the corpus knows: open, closed, and the retired registry. Taken from the
    # TOOL rather than from filenames -- ids legitimately contain hyphens (`ZT-P0-1`,
    # `R6-3`), so `name.split('-')[0]` yields a prefix, not an id, and silently collapses
    # the census from 152 to 89. `list` is a read op; the live corpus is not written to.
    rc, rows, err = rj(legacy, 'list', '--all', '--limit', '0')
    assert rc == 0, err
    known = set(row['id'] for row in rows)
    for line in read(os.path.join(tasks, 'retired-ids.txt')).decode('utf-8').split('\n'):
        line = line.strip()
        if line and not line.startswith('#'):
            known.add(line)
    assert len(known) >= cfg['min_tasks_parsed'], (
        'the id census went blind: %d ids against a corpus of %d files'
        % (len(known), cfg['min_tasks_parsed']))

    # The same scan measure_prefix.py runs, minus `tasks/` (the corpus the prefix owns);
    # `\bPREFIX\d+\b` is exactly the shape `Store.next_id` mints.
    rx = re.compile(r'\b%s\d+\b' % re.escape(cfg['id_prefix']))
    unresolved, where, scanned = set(), {}, 0
    for base, dirs, names in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs
                   if d not in ('.git', '__pycache__', '.gate-runs', '.scratch',
                                '.lake', '.idea', '.pytest_cache', '.hypothesis',
                                'tasks', '.context-engine', '.context')]
        for name in names:
            if os.path.splitext(name)[1].lower() not in ('.py', '.md', '.lean', '.txt'):
                continue
            scanned += 1
            with io.open(os.path.join(base, name), encoding='utf-8',
                         errors='replace') as fh:
                for token in rx.findall(fh.read()):
                    if token not in known:
                        unresolved.add(token)
                        where.setdefault(token, os.path.join(base, name))
    assert scanned > 100, 'the collision scan saw only %d files -- it went blind' % scanned
    assert unresolved == set(), (
        'id_prefix %r: %d minted-shape token(s) outside tasks/ resolve to NO task. Expected '
        'NONE -- every such token is an address, and an address that names nothing is '
        'unresolvable by grep. Got %s, first seen at %s. Fix the citation, or file the id; '
        'do NOT re-add a named exception here, because an exception any future mint can '
        'delete is weaker than none (that is how the {TK99} form died on 2026-09-22).'
        % (cfg['id_prefix'], len(unresolved), sorted(unresolved),
           dict((t, where[t]) for t in sorted(unresolved))))

    # 6 days is the longest observed gap between two working days in docs/history; a
    # threshold at or below it flags rows because nobody worked the REPO.
    assert int(cfg['stale_days']) >= 7, cfg['stale_days']


# --- the retired verbs (2026-09-06 cutover) ---------------------------------------------
#
# Ten cases lived here until the cutover: six `sync` cases (no delete path; BODY drift
# compares the source against itself; `--create-new` files with the row's id and emits
# mechanical commands; silent on the normal path and loud on the reverse; refuses a source
# it cannot read; `--commands` name the corpus) and four `ack` cases (covers CORPUS-ONLY
# and cannot hide a new problem; refuses a hand-filed task; adopts a hand task that has a
# row; `--since` warns on stderr). Their sabotage records are preserved in
# docs/history/tasktool-proof-2026-08.md and the bodies in git history (the commit before
# the cutover). Both verbs retired with the board's row table, so each case became one
# parameter of the refusal test below -- the argv shape it used, run against the fixture
# it used -- rather than being deleted: verify.sh's test-count floor carries zero
# headroom on purpose, and a retirement that removes its tests is a retirement nobody
# can see go wrong.

RETIRED_ARGV = (
    ('sync_has_no_delete_path', ('sync', '--check')),
    ('sync_body_drift', ('sync', '--json')),
    ('sync_creates_and_emits_commands', ('sync', '--create-new', '--session', KEY + 'b')),
    ('sync_silent_normal_loud_reverse', ('sync', '--commands')),
    ('sync_refuses_unreadable_source', ('sync', '--check', '--board', 'HANDOFF.md')),
    ('sync_commands_name_corpus', ('sync',)),
    ('ack_covers_corpus_only', ('ack', 'T4', '-m', 'row retired by hand; task still true',
                                '--session', KEY + 'b')),
    ('ack_refuses_hand_filed', ('ack', 'T5', '-m', 'nothing changed',
                                '--session', KEY + 'b')),
    ('ack_adopts_hand_task_with_row', ('ack', 'T5', '-m', 'row added; body still right',
                                       '--session', KEY + 'b')),
    ('ack_since_warns', ('ack', 'T1', '-m', 'acked in the same session',
                         '--since', 'abcdef012345', '--session', KEY + 'b')),
    ('ack_bare', ('ack',)),
)


def tree_bytes(root):
    """Every file under `root`, by relative path, as bytes -- the whole fixture, note
    included, so that a refusal which "only" re-stamped a file is caught."""
    out = {}
    for base, _dirs, names in os.walk(root):
        for name in names:
            path = os.path.join(base, name)
            out[os.path.relpath(path, root)] = read(path)
    return out


@pytest.mark.parametrize('label,argv', RETIRED_ARGV, ids=[r[0] for r in RETIRED_ARGV])
def test_retired_verbs_refuse_every_old_argv_shape(label, argv):
    """`ack` and `sync` refuse (rc 2), name the cutover and the replacement, and touch
    NOTHING -- for every argv shape the ten retired cases used, plus a bare `ack`.

    Three things are pinned, and the third is the instrument control:
      * the refusal is a `Refused` (rc 2, `REFUSED` on stderr, empty stdout) that names
        the cutover date and the replacement (`comment <id> -m ...`) -- not an argparse
        `invalid choice`, which would name neither, and not a traceback;
      * the fixture is byte-identical afterwards, every file including the note. The
        old verbs' whole hazard was a side effect nobody read (`ack` stamping a digest
        for text nobody looked at); a retirement that still stamps something is worse;
      * a NON-retired write on the same tree succeeds (`comment --mechanical`), so the
        tree was writable and the refusal is the verb's, not the fixture's.

    Sabotage, run at the cutover before this was believed: `'sync': retired_verb`
    deleted from `OPS` (the parser still knows the verb; dispatch does not). Observed::

        KeyError: 'sync'

    -- a traceback, rc 1, which the rc-2 / `REFUSED` assertions reject. And the mirror:
    the refusal message's `retired at the` phrase reworded -- `assert 'retired at the
    2026-09-06 cutover' in err` is red, which is the point: the message is a citation
    the ledger and docs/tasktool-spec.md carry, not decoration.
    """
    root = sync_tree('retired_' + label)
    before = tree_bytes(root)
    rc, out, err = run(root, *argv)
    assert rc == 2, ('%s: `%s` was not refused (rc=%d)\n%s\n%s'
                     % (label, ' '.join(argv), rc, out_text(out), err))
    assert 'REFUSED' in err and 'Traceback' not in err, err
    assert 'retired at the 2026-09-06 cutover' in err, err
    assert 'comment <id> -m' in err, ('the refusal must name the replacement: %s' % err)
    assert 'Nothing was read or written' in err, err
    assert out_text(out).strip() == '', out_text(out)
    assert tree_bytes(root) == before, (
        '%s: a refused `%s` changed the tree: %s'
        % (label, argv[0], sorted(k for k in set(before) | set(tree_bytes(root))
                                  if before.get(k) != tree_bytes(root).get(k))))
    # The control: the same tree takes an updated-only write from a live verb.
    rc, out, err = run(root, 'comment', 'T1', '-m', 'the replacement works',
                       '--mechanical', '--session', KEY + 'b')
    assert rc == 0, err
    assert '(updated only)' in out_text(out), out_text(out)
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err


@case
def test_list_truncation_is_announced_and_json_is_not_cut():
    """`list` caps the table at LIST_LIMIT rows, and SAYS SO. The cap is the feature;
    the announcement is the assurance property, and it is the one pinned here.

    Why the announcement is the part under test: a silent `showing 20 of 91` is a true
    sentence that leaves a false impression -- the reader believes they have seen the
    backlog, and an item ranked 21st is now invisible in exactly the tool built because
    items were going invisible.

    Sabotage, run before this was believed -- the footer reverted to reporting only what
    it printed, which is the shape any future "tidy up the output" edit would produce::

        -        emit('showing %d of %d task(s)  (--limit 0 for all, --limit N for N)'
        -             % (len(shown), total))
        +        emit('%d task(s)' % len(shown))

    The suite goes red, attributably, on the total::

        FAIL  test_list_truncation_is_announced_and_json_is_not_cut
              AssertionError: the footer hides the total -- 27 rows exist, footer says:
              '20 task(s)'

    Note what the sabotaged footer is NOT: not an error, not a crash, not even a wrong
    number. `20 task(s)` is a correct count of the rows above it. That is precisely why it
    needs a test rather than a reader.

    Baseline before and after: `41 test(s), 0 failed`.
    """
    root = good_tree('listlimit')
    # 20 more LATER rows -> 27 open, comfortably past the default. Adding files is always
    # free against a `-ge` floor; only losing them is loud.
    for n in range(20):
        place(root, 'L%d' % n, 'filler-%d' % n, title='filler row %d' % n,
              pri='LATER', size='S')
    rc, out, err = run(root, 'lint')
    assert rc == 0, (rc, out_text(out), err)

    rc, out, err = run(root, 'list')
    assert rc == 0, (rc, err)
    text = out_text(out)
    body = [l for l in text.split('\n') if l.strip()]
    footer = body[-1]
    # 1. The cap is applied: header + LIST_LIMIT rows, and the NOW row survives it --
    #    truncating from the wrong end would drop the one row the view exists to show.
    rows = [l for l in body[1:-1] if l.strip()]
    assert len(rows) == TM.LIST_LIMIT, (len(rows), text)
    assert rows[0].startswith('T1 '), 'NOW row not first after truncation:\n%s' % text
    # 2. THE PROPERTY: the footer names the total, not just what it printed.
    assert '27' in footer, ('the footer hides the total -- 27 rows exist, footer says: %r'
                            % footer)
    assert str(TM.LIST_LIMIT) in footer, footer
    assert '--limit 0' in footer, 'no escape hatch offered: %r' % footer

    # 3. `--limit 0` restores the whole table, and stops advertising a truncation that
    #    did not happen.
    rc, out, err = run(root, 'list', '--limit', '0')
    assert rc == 0, (rc, err)
    text = out_text(out)
    assert '27 task(s)' in text, text
    assert 'showing' not in text, text

    # 4. The machine surface is NOT cut by the default. A JSON consumer that silently
    #    receives 20 of 27 is the same defect one layer down, and harder to notice.
    rc, out, err = run(root, 'list', '--json')
    assert rc == 0, (rc, err)
    assert len(json.loads(out_text(out))) == 27, out_text(out)
    # ... but an EXPLICIT limit is honoured on both surfaces: the default is what differs
    # between them, never the flag.
    rc, out, err = run(root, 'list', '--json', '--limit', '5')
    assert rc == 0, (rc, err)
    assert len(json.loads(out_text(out))) == 5, out_text(out)


# --- cases for the 2026-08-29 changes (spec A2 footguns, A3 board upgrades) ------------

def test_new_id_is_explicit_and_refuses_live_malformed_or_retired():
    """A7 footgun 3: `new` had no id control, so a work row was forced into the findings
    series -- an id whose prefix says "this came from an audit" for something typed by
    hand. `--id` fixes it, and is validated at the seam rather than linted afterwards.
    """
    root = good_tree('newid')
    write(os.path.join(root, 'tasks', 'retired-ids.txt'), '# spent\nT0\nZT-P0-1\n')

    # The given id is used verbatim, and the file is named for it.
    rc, out, err = run(root, 'new', 'a work row with a chosen id', '--id', 'WORK-1',
                       '--session', KEY)
    assert rc == 0, err
    assert out_text(out).split()[0] == 'WORK-1', out_text(out)
    named = [n for n in os.listdir(os.path.join(root, 'tasks'))
             if n.startswith('WORK-1-') and n.endswith('.md')]
    assert len(named) == 1, sorted(os.listdir(os.path.join(root, 'tasks')))
    rc, data, err = rj(root, 'show', 'WORK-1')
    assert data['id'] == 'WORK-1', data

    # ... and allocation is untouched by it: the next scan-minted id still comes from the
    # prefix series, not from the hand-picked one.
    rc, out, err = run(root, 'new', 'an ordinary row', '--session', KEY)
    assert rc == 0 and out_text(out).split()[0] == 'T8', out_text(out)

    # Malformed.
    rc, out, err = run(root, 'new', 'bad', '--id', 'not an id', '--session', KEY)
    assert rc == 2 and 'does not match' in err, (rc, err)
    # Already live.
    rc, out, err = run(root, 'new', 'clash', '--id', 'T1', '--session', KEY)
    assert rc == 2 and "id 'T1' already exists" in err, (rc, err)
    # Retired: ids are never reused, and the refusal says why rather than just "no".
    rc, out, err = run(root, 'new', 'zombie', '--id', 'T0', '--session', KEY)
    assert rc == 2 and 'retired-ids.txt' in err, (rc, err)
    assert 'two items' in err and 'one address' in err, err
    assert not [n for n in os.listdir(os.path.join(root, 'tasks'))
                if n.startswith('T0-')], 'a retired id was filed'
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err


def test_set_refuses_the_flag_form_and_names_the_positional():
    """A7 footgun 6: `set --title x` was an argparse error about an unknown option.

    Every OTHER write op here takes `--flags`, so reaching for `--title` is a reasonable
    guess -- it is just not the interface. The flags are declared as `argparse.SUPPRESS`ed
    traps precisely so the tool can say what to type instead of "unrecognized arguments".
    """
    root = good_tree('setflags')
    path = os.path.join(root, 'tasks', 'T2-next-alpha.md')
    before = read(path)

    for flag, value in (('--title', 'a new title'), ('--brief', 'a new brief'),
                        ('--size', 'L'), ('--labels', 'docs'),
                        ('--related', 'T3'), ('--parent', 'T6')):
        rc, out, err = run(root, 'set', 'T2', flag, value, '--session', KEY)
        assert rc == 2, ('%s was ACCEPTED (rc=%d): %s' % (flag, rc, out_text(out)))
        assert 'takes POSITIONALS, not flags' in err, (flag, err)
        assert 'task.py set T2 %s' % flag.lstrip('-') in err, (
            'the refusal must show the positional form to type: %s' % err)
        assert read(path) == before, '%s wrote the file it refused' % flag

    # And the no-argument form prints usage rather than a traceback or a silent no-op.
    rc, out, err = run(root, 'set', 'T2', '--session', KEY)
    assert rc == 2, (rc, out_text(out))
    assert 'usage: task.py set <id> <field> <value>' in err, err
    assert "'brief'" in err, 'the usage line must list what is settable: %s' % err
    assert '`pri` is `promote`' in err, err
    assert read(path) == before

    # The green half: the positional form the refusal names actually works.
    rc, out, err = run(root, 'set', 'T2', 'size', 'L', '--session', KEY)
    assert rc == 0, err
    rc, data, err = rj(root, 'show', 'T2')
    assert data['size'] == 'L', data


def test_list_parent_filter_announces_its_truncation_too():
    """A7 footgun 5: EVERY truncated read path announces the truncation, `--parent`
    included.

    `--parent` is the view a session uses to ask "what is left in this group", which is
    exactly the question a silent cap answers wrongly -- and the group view is the one
    where the reader is least likely to suspect a 20-row ceiling, because they are
    thinking about a group, not about the backlog.
    """
    root = good_tree('parentlimit')
    for n in range(21):
        place(root, 'C%d' % n, 'child-%d' % n, title='child row %d' % n,
              pri='LATER', size='S', parent='T6')
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err

    rc, out, err = run(root, 'list', '--parent', 'T6')
    assert rc == 0, err
    text = out_text(out)
    footer = [l for l in text.split('\n') if l.strip()][-1]
    assert 'showing %d of 22' % TM.LIST_LIMIT in footer, (
        'the --parent view hid 2 of 22 children without saying so: %r' % footer)
    assert '--limit 0' in footer, footer

    # The escape hatch works on this path too, and stops claiming a truncation.
    rc, out, err = run(root, 'list', '--parent', 'T6', '--limit', '0')
    assert rc == 0 and '22 task(s)' in out_text(out), out_text(out)
    assert 'showing' not in out_text(out), out_text(out)

    # The machine surface is never cut by the default, on this path either.
    rc, out, err = run(root, 'list', '--parent', 'T6', '--json')
    assert rc == 0, err
    assert len(json.loads(out_text(out))) == 22, out_text(out)


def test_brief_round_trips_and_prints_under_now_and_next():
    """A3.1: `brief` is the one-line board annotation for the constraint a reader must
    not miss (the "NOT parallel-safe with `P3`" class).

    Two properties: it survives the canonical writer (it is a frontmatter field like any
    other), and it PRINTS -- under the NOW block and under each NEXT row. A field that
    round-trips but never reaches the board is a field that silently does nothing, which
    is worse than not having it: a session would write the constraint down and believe it
    had been communicated.
    """
    root = good_tree('brief')
    now_brief = 'NOT parallel-safe with T2 -- both rewrite the same closure table.'
    next_brief = 'blocked on a decision, not on code'

    rc, out, err = run(root, 'set', 'T1', 'brief', now_brief, '--session', KEY)
    assert rc == 0, err
    rc, out, err = run(root, 'set', 'T2', 'brief', next_brief, '--session', KEY)
    assert rc == 0, err

    rc, data, err = rj(root, 'show', 'T1')
    assert data['brief'] == now_brief, data
    # It is the THIRD key, right after `title` -- schema order is fixed, and a field that
    # drifts down the file is a field a hand-editor stops seeing.
    text = read(os.path.join(root, 'tasks', 'T1-the-now-row.md')).decode('utf-8')
    keys = [l.split(':')[0] for l in text.split('---')[1].strip().split('\n')]
    assert keys[:3] == ['id', 'title', 'brief'], keys

    rc, out, err = run(root, 'board')
    assert rc == 0, err
    lines = out_lines(out)
    now_at = [i for i, l in enumerate(lines) if l.startswith('NOW    T1')]
    assert len(now_at) == 1, out_text(out)
    assert lines[now_at[0] + 1] == '    !  ' + now_brief, (
        'the NOW brief is not on the line under the NOW row:\n%s' % out_text(out))
    next_at = [i for i, l in enumerate(lines) if l.startswith('  T2 ')]
    assert len(next_at) == 1, out_text(out)
    assert lines[next_at[0] + 1] == '    !      ' + next_brief, (
        'the NEXT brief is not on the line under its row:\n%s' % out_text(out))

    # An empty brief prints NOTHING rather than an empty annotation line -- otherwise the
    # board grows a blank row per unannotated item and the size budget is spent on air.
    assert [l for l in lines if l.strip() == '!'] == [], lines
    rc, data, err = rj(root, 'board')
    assert data['now'][0]['brief'] == now_brief, data['now'][0]
    assert 'banner' in data, sorted(data)

    # `show` prints it beneath the title.
    rc, out, err = run(root, 'show', 'T1')
    assert now_brief in out_text(out), out_text(out)
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err


def test_brief_is_refused_over_cap_or_with_a_pipe_or_a_newline():
    """The three ways a `brief` stops being a one-line board annotation, refused at the
    SEAM by both `set` and `new` rather than stored and linted afterwards.

    `|` is in the list because every row-shaped rendering of the board is pipe-delimited,
    so a brief containing one does not merely look wrong -- it silently splits a cell.
    """
    root = good_tree('briefbad')
    path = os.path.join(root, 'tasks', 'T1-the-now-row.md')
    before = read(path)

    over = 'x' * (TM.BRIEF_MAX + 1)
    for value, needle in ((over, 'cap %d' % TM.BRIEF_MAX),
                          ('a | b', 'brief contains "|"'),
                          ('a\nb', 'more than one line')):
        rc, out, err = run(root, 'set', 'T1', 'brief', value, '--session', KEY)
        assert rc == 2, ('brief %r was accepted (rc=%d)' % (value[:30], rc))
        assert needle in err, (value[:30], err)
        assert 'bounded read' in err, (
            'the refusal must say why the cap exists: %s' % err)
        assert read(path) == before, 'a refused brief still wrote the file'

        rc, out, err = run(root, 'new', 'a row', '--brief', value, '--session', KEY)
        assert rc == 2, ('new --brief %r was accepted (rc=%d)' % (value[:30], rc))
        assert needle in err, (value[:30], err)

    # The boundary is pinned on BOTH sides: exactly BRIEF_MAX is legal, or this test
    # would be equally happy with a cap set anywhere below it.
    at_cap = 'y' * TM.BRIEF_MAX
    rc, out, err = run(root, 'set', 'T1', 'brief', at_cap, '--session', KEY)
    assert rc == 0, ('a brief of exactly %d chars must be legal: %s' % (TM.BRIEF_MAX, err))
    rc, data, err = rj(root, 'show', 'T1')
    assert data['brief'] == at_cap, len(data['brief'])
    # And clearing it is always available -- the refusals all say so.
    rc, out, err = run(root, 'set', 'T1', 'brief', '', '--session', KEY)
    assert rc == 0, err
    rc, data, err = rj(root, 'show', 'T1')
    assert data['brief'] == '', data
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err


def test_lint_check_4_catches_a_hand_edited_bad_brief():
    """The seam refusals above cover the tool's own write path; check 4 covers the hand
    edit, which is the only other way a value gets into a task file.

    A brief is edited in place far more often than it is `set`, because it is one line at
    the top of a file a session already has open. Without the lint clause the cap would be
    enforced only against the interface nobody uses for it.
    """
    root = good_tree('briefint')
    path = os.path.join(root, 'tasks', 'T4-later-gamma.md')
    long_brief = 'z' * 131
    write(path, canon('T4', 'later gamma', brief=long_brief, pri='LATER', size='?',
                      parent='T6', labels=['docs']))
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    assert rc == 1, text
    line = first_match(text, r'brief is 131 chars, cap 120')
    assert line is not None, text
    assert 'T4-later-gamma.md' in line, line
    assert 'set T4 brief ""' in line, (
        'the violation must name the exact repair command: %s' % line)

    # A pipe and a newline are caught at rest too. (A newline cannot be written into the
    # frontmatter at all -- the parser rejects the file first -- which is itself the
    # stronger guarantee, so only the pipe is checked here as a `brief` violation.)
    write(path, canon('T4', 'later gamma', brief='a | b', pri='LATER', size='?',
                      parent='T6', labels=['docs']))
    rc, out, err = run(root, 'lint')
    assert rc == 1 and 'brief contains "|"' in (out_text(out) + err), out_text(out) + err

    # Restore control: the same file with a legal brief is green again.
    write(path, canon('T4', 'later gamma', brief='a legal one-line brief', pri='LATER',
                      size='?', parent='T6', labels=['docs']))
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err


def test_board_refuses_a_missing_or_overlong_banner():
    """A3.2: the banner (the `## Banner` section of `<root>/HANDOFF.md` since the
    2026-09-06 cutover; `tasks/BANNER.md` before it) is the single must-read thing, and
    `board` REFUSES without it.

    A missing banner is a broken session-start, not a default. The alternative -- render
    the board and omit the banner -- is the failure this repo names: a session-start that
    LOOKS complete and carries nothing, because the one part of the view that cannot be
    derived (where the last session stopped, what this one must not repeat) is exactly the
    part that silently went missing.
    """
    root = good_tree('banner')
    note = banner_path(root)

    # The green baseline first: a board that never renders would pass every assertion
    # below without the check existing.
    rc, out, err = run(root, 'board')
    assert rc == 0, err
    assert BANNER_TEXT.split('\n')[0] in out_text(out), (
        'the banner is printed VERBATIM above the BOARD header:\n%s' % out_text(out))
    assert out_text(out).index(BANNER_TEXT.split('\n')[0]) < out_text(out).index('BOARD'), \
        out_text(out)

    os.remove(note)
    rc, out, err = run(root, 'board')
    assert rc == 2, ('board rendered without a banner (rc=%d):\n%s' % (rc, out_text(out)))
    assert 'does not exist' in err and 'HANDOFF.md' in err, err
    assert 'session-start' in err, err
    # The refusal precedes ALL output, --json included: a machine consumer must not get a
    # banner-less payload either.
    rc, out, err = run(root, 'board', '--json')
    assert rc == 2 and out_text(out).strip() == '', (rc, out_text(out))

    # Over the cap. `board` states a size that is arithmetic over this cap plus the
    # NOW/NEXT budgets, so an over-long banner does not make the view longer -- it makes
    # the view's CLAIM false.
    write_banner(root, '%s -- banner\n' % KEY + '\n'.join(
        'filler line %d' % n for n in range(TM.BANNER_MAX_LINES)) + '\n')
    rc, out, err = run(root, 'board')
    assert rc == 2, ('an over-long banner rendered (rc=%d)' % rc)
    assert 'cap %d' % TM.BANNER_MAX_LINES in err, err
    assert 'is %d lines' % (TM.BANNER_MAX_LINES + 1) in err, err

    # Exactly at the cap is legal -- pinned so this test cannot be satisfied by a check
    # that refuses every banner.
    write_banner(root, '\n'.join(['%s -- banner' % KEY] +
                                 ['line %d' % n for n in range(TM.BANNER_MAX_LINES - 1)])
                 + '\n')
    rc, out, err = run(root, 'board')
    assert rc == 0, ('a banner of exactly %d lines must render: %s'
                     % (TM.BANNER_MAX_LINES, err))


# A worked example of the banner shape, fenced -- the likeliest thing anyone writes into
# a note that is documentation ABOUT a tool with a banner. `TT-8`'s subject.
FENCED_BANNER_EXAMPLE = (
    '```markdown\n'
    '## Banner\n'
    '\n'
    '> 2026-01-01a -- EXAMPLE ONLY, this is documentation of the banner shape.\n'
    '```\n'
)

# The SAME worked example, delimited five other legal ways. Added 2026-09-10 after an
# adversarial mutation sweep of `extract_banner`: twelve plausible weakenings, and SEVEN
# of them left the whole module green, every one of them a fence shape the module never
# wrote. Each constant below is the narrowest corpus that reddens one of them -- see the
# table in the test's docstring for which is which.
TILDE_BANNER_EXAMPLE = FENCED_BANNER_EXAMPLE.replace('```', '~~~')

# CommonMark allows up to three spaces of indent on a fence delimiter. The HEADING stays
# at column 0 on purpose: indenting it too would make this corpus pass against an
# indent-blind scan, since `   ## Banner` does not start with `## ` either.
INDENTED_BANNER_EXAMPLE = (
    '   ```markdown\n'
    '## Banner\n'
    '\n'
    '> 2026-01-01a -- EXAMPLE ONLY, this is documentation of the banner shape.\n'
    '   ```\n'
)

# A closing fence may be LONGER than the one that opened it (never shorter).
LONG_CLOSE_BANNER_EXAMPLE = (
    '```markdown\n'
    '## Banner\n'
    '\n'
    '> 2026-01-01a -- EXAMPLE ONLY, this is documentation of the banner shape.\n'
    '````\n'
)

# A fence line carrying an INFO STRING opens, it never closes -- so the ```python line
# below leaves the outer block open and only the bare ``` ends it. Getting this wrong
# leaves the parser fence-open at EOF and the real banner disappears entirely.
NESTED_BANNER_EXAMPLE = (
    '```markdown\n'
    '## Banner\n'
    '\n'
    '> 2026-01-01a -- EXAMPLE ONLY, this is documentation of the banner shape.\n'
    '\n'
    '```python\n'
    'print("a fence INSIDE the worked example")\n'
    '```\n'
)

# EVERY fence is tracked, not just the first one the scan happens to meet.
TWO_FENCED_BANNER_EXAMPLES = FENCED_BANNER_EXAMPLE + '\n' + FENCED_BANNER_EXAMPLE


def test_lint_check_12_catches_the_three_banner_failures():
    """Check 12 exists even though `board` already refuses, because the two answer
    different questions.

    `board` refuses at READ time, which protects the reader who runs it. Lint is what a
    session runs BEFORE it commits, and the failure this catches is the session that
    promoted a row, wrote no banner, and left the NEXT session's first command broken. A
    refusal the tool only issues to the victim is a refusal issued too late.

    CLAUSES 5-7 ARE `TT-8` (2026-09-10): `extract_banner` compared raw lines, so a
    ``` fence was invisible to it. `board` and check 12 SHARE the extractor, which is the
    part that makes this the house failure mode rather than a parser nit -- both consumers
    agreed on the wrong text and neither could see the other was wrong.

    Sabotage: a copy of the LIVE `HANDOFF.md` with one fenced example inserted, run
    through `check_banner` directly. Literal observed output, pre-fix (`git show
    HEAD:scripts/task.py`) and post-fix, same corpus, same harness:

        UNFIXED                                  FIXED
        --- mode=before        (example above the real section)
        check 12 failures: 0                     check 12 failures: 0
        extract_banner -> ['2026-01-01a --       extract_banner -> ['2026-09-08b -- ...
        EXAMPLE ONLY, ...', '```']               (the REAL banner)
        --- mode=onlyfenced    (the example is the note's only `## Banner`)
        check 12 failures: 0                     FAIL: <TMP>/HANDOFF.md has no
        extract_banner -> ['2026-01-01a --       `## Banner` heading. ...
        EXAMPLE ONLY, ...', '```']               check 12 failures: 1
        --- mode=twice         (two real `## Banner` sections)
        check 12 failures: 0                     FAIL: <TMP>/HANDOFF.md has 2
                                                 `## Banner` headings (lines 14, 31) ...
                                                 check 12 failures: 1

    `board` on the pre-fix `before` corpus printed the example verbatim above the BOARD
    header::

        2026-01-01a -- EXAMPLE ONLY, this is documentation of the banner shape.
        ```

        BOARD  64 open, 115 closed  ...

    Clause 5 is the ACCEPT side and it is not decoration: widening an extractor to close a
    hole is itself a change that needs a control (`docs/sabotage-procedure.md`), and a
    fence-aware scan that skipped one line too many would silently drop the real banner.
    It asserts on the INTERMEDIATE -- the text `board` actually prints -- because a green
    verdict cannot distinguish "the extractor read the right section" from "the extractor
    read the example and the example happened to lint clean".

    EACH CLAUSE WAS CERTIFIED SEPARATELY, because clause 5 fires first and would otherwise
    mask 6 and 7 -- one representative is how a suite silently becomes decoration
    (`docs/sabotage-procedure.md`, "Sweep the TEST MODULE with mutations"). Each clause's
    corpus was run standalone through `against()` at the pre-fix tool. Literal output::

        clause 5 accept        vs PRE-FIX task.py -> RED: board printed the wrong text
        clause 5 accept        vs FIXED   task.py -> GREEN
        clause 6 only-fenced   vs PRE-FIX task.py -> RED: lint was clean with only a
                                                          FENCED banner
        clause 6 only-fenced   vs FIXED   task.py -> GREEN
        clause 7 two-banners   vs PRE-FIX task.py -> RED: a second `## Banner` linted
                                                          clean
        clause 7 two-banners   vs FIXED   task.py -> GREEN

    CLAUSES 8-12 CAME FROM THE MUTATION SWEEP (2026-09-10), which is the step the
    per-clause certification above does NOT cover: a sabotage certifies the case you
    sabotaged, so twelve plausible weakenings were applied to `extract_banner` /
    `check_banner` one at a time and the whole module run against each. Literal
    module-wide verdict per mutation, BEFORE clauses 8-12 and the clause-7 path
    assertion existed -- seven of twelve were green, i.e. unpinned::

        M1  `_FENCE_RE` tracks only ``` and not ~~~          GREEN  -> clause 8
        M2  fence must start at column 0 (drop ` {0,3}`)     GREEN  -> clause 9
        M3  naive toggle: any fence line flips the state     GREEN  -> clause 11
        M4  closing fence must be the SAME length (>= -> ==) GREEN  -> clause 10
        M5  a fence line with an info string may CLOSE       GREEN  -> clause 11
        M6  headings harvested regardless of fence state     RED    (this test)
        M7  refuse only at THREE banners (> 1 -> > 2)        RED    (this test)
        M8  two banners WARN and the first is used           RED    (this test)
        M9  `check_banner` swallows the Refused silently     RED    (this test)
        M10 section slice runs one line past the next head   RED    (this test +
                                                                    test_board_refuses_a_
                                                                    missing_or_overlong_
                                                                    banner and 5 more)
        M11 `check_banner` drops the `where` argument        GREEN  -> clause 7's
                                                                    `HANDOFF.md` assert
        M12 only the FIRST fence in the file is tracked      GREEN  -> clause 12

    Every one of the seven is a shape clause 5 does not write: clause 5 uses exactly one
    ``` fence, at column 0, opened and closed with three backticks and nothing nested
    inside, so it is satisfied by a scan that understands only that one shape. That is
    the `docs/sabotage-procedure.md` rule "a test module that guards N cases must assert
    on all N" failing in the small -- the fence GRAMMAR is the N, not the fence.

    After the additions each of the twelve reddens; the re-run table is in the sweep
    section of this docstring's sibling clauses (each clause names the mutation it owns).
    """
    root = good_tree('bannerlint')
    note = banner_path(root)
    # Index 11 (position 12): the checks are cited by number, so the position is the
    # claim -- `[-1]` was the claim until check 13 was appended on 2026-09-06c, and it
    # is `[-1]` again since the cutover retired 13, but 11 is the claim that matters.
    assert TM.LINT_CHECKS[11].__name__ == 'check_banner', \
        [c.__name__ for c in TM.LINT_CHECKS]

    # 1. Missing.
    os.remove(note)
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    assert rc == 1, text
    line = first_match(text, r'HANDOFF\.md does not exist')
    assert line is not None, text
    assert 'board` refuses without it' in line, line

    # 2. Over the cap.
    write_banner(root, '%s -- banner\n' % KEY + '\n'.join(
        'filler line %d' % n for n in range(TM.BANNER_MAX_LINES)) + '\n')
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    assert rc == 1, text
    assert first_match(text, r'is %d lines, cap %d'
                       % (TM.BANNER_MAX_LINES + 1, TM.BANNER_MAX_LINES)) is not None, text

    # 3. A first line carrying no session key -- the anti-staleness half. Deliberately
    #    weak (a date, merely well-formed): nothing here can tell a banner rewritten this
    #    session from one whose date was edited, and a check that pretended to would be
    #    the fail-by-passing shape. What it catches is the banner that is simply OLD.
    write_banner(root, 'the state of play\n\nno date anywhere on the first line\n')
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    assert rc == 1, text
    line = first_match(text, r'carries no session key')
    assert line is not None, text
    assert 'YYYY-MM-DD' in line, line

    # 4. (2026-09-06 cutover) The note exists but has no `## Banner` heading, or has an
    #    empty one -- the two ways a rewrite of HANDOFF.md loses the banner while the
    #    file it lives in is still there.
    write(note, u'# HANDOFF -- a note with no banner section\n\nProse only.\n')
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    assert rc == 1, text
    assert first_match(text, r'has no `## Banner` heading') is not None, text
    write(note, u'# HANDOFF\n\n%s\n\n## Still owed\n\nNothing.\n' % TM.BANNER_HEADING)
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    assert rc == 1, text
    assert first_match(text, r'`## Banner` section is empty') is not None, text

    # 5. (TT-8) A FENCED `## Banner` above the real one is a code line, not a heading.
    #    The accept side, asserted on the intermediate: lint stays clean AND `board`
    #    prints the real banner. Pre-fix this pair was clean-lint + example-printed.
    write_banner(root, BANNER_TEXT, before=FENCED_BANNER_EXAMPLE)
    rc, out, err = run(root, 'lint')
    assert rc == 0, ('a fenced example is not a banner heading:\n%s'
                     % (out_text(out) + err))
    rc, out, err = run(root, 'board')
    assert rc == 0, err
    assert BANNER_TEXT.split('\n')[0] in out_text(out), (
        'board printed something other than the real banner:\n%s' % out_text(out))
    assert 'EXAMPLE ONLY' not in out_text(out), (
        'board printed the FENCED example as the banner -- TT-8 reproducing:\n%s'
        % out_text(out))

    # 6. (TT-8) A fenced example as the note's ONLY `## Banner` is NO banner. Pre-fix
    #    this linted clean and `board` rendered the example, so the session that deleted
    #    its banner section while leaving a doc example behind saw nothing at all.
    write(note, u'# HANDOFF -- the banner section was deleted; an example survives\n\n'
                u'%s\n## Still owed\n\nNothing.\n' % FENCED_BANNER_EXAMPLE)
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    assert rc == 1, text
    assert first_match(text, r'has no `## Banner` heading') is not None, text
    rc, out, err = run(root, 'board')
    assert rc == 2, ('board rendered a fenced example as the banner (rc=%d):\n%s'
                     % (rc, out_text(out)))

    # 7. (TT-8) TWO `## Banner` sections REFUSE, they do not warn and do not silently
    #    pick one. The old scan stopped at the next `## ` heading, so the second section
    #    was invisible: the reader got one of the two chosen by file order, with nothing
    #    on screen saying a choice had been made.
    write_banner(root, BANNER_TEXT,
                 after=u'\n%s\n\n> %s -- the OTHER banner.\n' % (TM.BANNER_HEADING, KEY))
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    assert rc == 1, ('a second `## Banner` linted clean:\n%s' % text)
    line = first_match(text, r'has 2 `## Banner` headings')
    assert line is not None, text
    assert 'no safe way to pick one' in line, line
    # ...and it NAMES the file. `check_banner` passes `rel(path)` as `extract_banner`'s
    # `where`; dropping that argument (mutation M11) falls back to the literal string
    # "the note" and left the whole module green, because every other assertion here is
    # about the wording after the subject. A refusal that does not say which file to open
    # is a refusal the reader has to reproduce before they can act on it.
    assert 'HANDOFF.md' in line, (
        'the two-banner refusal does not name the file it is about:\n%s' % line)
    rc, out, err = run(root, 'board')
    assert rc == 2, ('board picked one of two banners (rc=%d):\n%s' % (rc, out_text(out)))
    assert 'REFUSED' in err and 'has 2 `## Banner` headings' in err, err

    # 8-12. (TT-8 mutation sweep) The fence GRAMMAR, one clause per weakening that the
    #    module could not see. Each corpus is clause 5 again -- one worked example above
    #    the real section -- delimited a different legal way, so the accept side is
    #    identical in all five: lint clean, `board` rc 0, and the text `board` prints is
    #    the REAL banner and not the example. Asserting on that intermediate is the point:
    #    a green lint alone cannot tell "read the right section" from "read the example,
    #    which happened to lint clean". Each entry names the mutation it owns and what
    #    that mutation does to this corpus.
    for label, mutation, symptom, example in [
            ('8', 'M1  ~~~ dropped from _FENCE_RE',
             'the example is not in a fence at all, so its heading is a second banner',
             TILDE_BANNER_EXAMPLE),
            ('9', 'M2  fence must start at column 0',
             'an indented delimiter is invisible and the heading is a second banner',
             INDENTED_BANNER_EXAMPLE),
            ('10', 'M4  closing fence must be the SAME length',
             'the longer closer never closes, so the real banner stays inside a fence',
             LONG_CLOSE_BANNER_EXAMPLE),
            ('11', 'M3/M5  info string may close a fence',
             '```python closes, the bare ``` re-opens, and the real banner is swallowed',
             NESTED_BANNER_EXAMPLE),
            ('12', 'M12 only the FIRST fence is tracked',
             'the second example is unfenced and its heading is a second banner',
             TWO_FENCED_BANNER_EXAMPLES),
    ]:
        where = 'clause %s (%s -> %s)' % (label, mutation, symptom)
        write_banner(root, BANNER_TEXT, before=example)
        rc, out, err = run(root, 'lint')
        assert rc == 0, ('%s: a fenced example is not a banner heading:\n%s'
                         % (where, out_text(out) + err))
        rc, out, err = run(root, 'board')
        assert rc == 0, ('%s: board refused a note with exactly one real banner:\n%s'
                         % (where, err))
        assert BANNER_TEXT.split('\n')[0] in out_text(out), (
            '%s: board printed something other than the real banner:\n%s'
            % (where, out_text(out)))
        assert 'EXAMPLE ONLY' not in out_text(out), (
            '%s: board printed the FENCED example as the banner:\n%s'
            % (where, out_text(out)))

    # Restore control.
    write_banner(root, BANNER_TEXT)
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err


def fenced_note(banner_body, before='', after_banner=''):
    """A note whose `## Banner` section holds `banner_body` RAW (not blockquoted), so a
    ``` fence in it is a real fence to `extract_banner`'s `_FENCE_RE`. `note_text`
    blockquotes every line, and a `> ```` line is not a fence (see clause G)."""
    return (u'# HANDOFF -- fixture one-hop note\n\n%s\n%s\n\n> %s -- head line.\n\n%s\n'
            u'## Still owed\n\n- STILL-OWED-MARKER\n%s\n## Next session\n\n'
            u'NEXT-SESSION-MARKER\n'
            % (before, TM.BANNER_HEADING, KEY, banner_body, after_banner))


def test_lint_check_12_a_fence_inside_the_banner_section():
    """`TK100` (2026-10-13): a ``` fence INSIDE the `## Banner` section. `TT-8` pinned
    fences ABOVE the section (the test before this one); what happens inside it was
    observed and never pinned, and `extract_banner` is SHARED by `board` and check 12.

    DECISION (recorded on the row): a CLOSED fence inside the section is banner CONTENT --
    its delimiters and its lines count toward BANNER_MAX_LINES, and a `## ` line inside
    it is a code line that does not end the section (CommonMark). That is correct, not an
    accident to be fixed: the cap bounds what `board` PRINTS, and `board` prints those
    lines, so failing the cap is the honest outcome; truncating would hide text the
    author wrote. An UNCLOSED fence opened inside the section is REFUSED by
    `extract_banner` (so `board` rc 2 and a check-12 failure), because every later `## `
    line is then a code line, the section runs to EOF, and `## Still owed` / `## Next
    session` became banner text -- printed by `board`, linted CLEAN while the total stayed
    under the cap. There is no safe truncation (which `## ` line was meant as a heading is
    a guess), the same reason two banners refuse.

    Pre-fix probe (2026-10-13, `extract_banner` on clause C's shape), literal::

        ['2026-10-13 -- head', '```', 'example', '## Still owed', '- x',
         '## Next session', 'y']

    Clauses A and B pin behaviour that already held pre-fix (pre-fix probe: clause A's note
    -> `['2026-08-21 -- head line.', '```', '## not a heading', 'INSIDE-FENCE-MARKER',
    '```']`; clause B's note -> 15 lines). C and D are the fix. E and G are the controls
    that keep the refusal from over-firing; F pins that the hidden-heading case stays red.

    Mutation sweep (2026-10-13), this test run against a mutated copy of `task.py` via
    `against()`; literal first failure per mutant::

        CONTROL_real                 GREEN
        N0_prefix (HEAD task.py)     RED: C: an unclosed fence swallowed the rest of the
                                          note into the banner and lint was clean:
        N1 refusal deleted           RED: C: (same)
        N2 refuse ANY unclosed fence RED: E: an unclosed fence AFTER the banner was
                                          refused:
        N3 fence_at = first opener   RED: D: an unclosed fence swallowed the rest of the
                                          note into the banner and lint was clean:
        N4 fence delimiters dropped  RED: B: fenced banner lines did not count toward
                                          the cap:
        N5 section stops at a fenced RED: A: board dropped the fenced lines of the
           `## ` line                     banner:
        N6 drop the `start <` bound  GREEN -- EQUIVALENT: a fence open at EOF that was
                                          opened above the section has swallowed the
                                          `## Banner` heading, so `banners` is empty and
                                          extract_banner returns None first (clause F)
        N7 check_banner swallows the RED: C: (same as N0)
           Refused silently
    """
    root = good_tree('bannerfence')
    note = banner_path(root)
    fence_body = u'```\n## not a heading\nINSIDE-FENCE-MARKER\n```\n'

    # A. A closed fence inside the section: accepted, and `board` prints all of it --
    #    the delimiters, the fenced `## ` line, and the line AFTER it (a fenced heading
    #    does not end the section) -- and nothing from the next real section.
    write(note, fenced_note(fence_body))
    rc, out, err = run(root, 'lint')
    assert rc == 0, ('A: a closed fence inside the banner was refused:\n%s'
                     % (out_text(out) + err))
    rc, out, err = run(root, 'board')
    assert rc == 0, err
    shown = out_text(out)
    assert '## not a heading' in shown and 'INSIDE-FENCE-MARKER' in shown, (
        'A: board dropped the fenced lines of the banner:\n%s' % shown)
    assert 'STILL-OWED-MARKER' not in shown, (
        'A: board printed the next section as banner text:\n%s' % shown)

    # B. ...and those lines COUNT toward the cap. The head line + filler is exactly
    #    BANNER_MAX_LINES - 3; the fence adds 4 lines (2 delimiters + 2 content), so the
    #    section is BANNER_MAX_LINES + 1. A scan that skipped fenced lines would see
    #    BANNER_MAX_LINES - 3 and lint clean.
    filler = u''.join(u'filler %d\n' % n for n in range(TM.BANNER_MAX_LINES - 4))
    write(note, fenced_note(filler + u'\n' + fence_body))
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    assert rc == 1, ('B: fenced banner lines did not count toward the cap:\n%s' % text)
    assert first_match(text, r'is %d lines, cap %d'
                       % (TM.BANNER_MAX_LINES + 1, TM.BANNER_MAX_LINES)) is not None, text

    # C/D. An UNCLOSED fence opened inside the section REFUSES, in lint and in `board`,
    #    naming the file and the opening line. D is C with a CLOSED fence above the
    #    section too: the refusal must track the fence that is still open, not the first
    #    one the scan met.
    unclosed = u'```\nexample\n'
    for label, before in [('C', ''), ('D', FENCED_BANNER_EXAMPLE)]:
        write(note, fenced_note(unclosed, before=before))
        rc, out, err = run(root, 'lint')
        text = out_text(out) + err
        assert rc == 1, ('%s: an unclosed fence swallowed the rest of the note into the '
                         'banner and lint was clean:\n%s' % (label, text))
        line = first_match(text, r'is never closed')
        assert line is not None, text
        assert 'HANDOFF.md' in line and 'line ' in line, line
        rc, out, err = run(root, 'board')
        assert rc == 2, ('%s: board rendered a banner with an unclosed fence (rc=%d):\n%s'
                         % (label, rc, out_text(out)))
        assert 'REFUSED' in err and 'is never closed' in err, err
        assert 'STILL-OWED-MARKER' not in out_text(out), out_text(out)

    # E. Control: an unclosed fence AFTER the banner section is not the banner's business
    #    -- the section has already ended at `## Still owed`. A refusal that fired on any
    #    unclosed fence in the note would make `board` refuse over unrelated prose.
    write(note, fenced_note(u'', after_banner=u'\n```\nunclosed in Still owed\n'))
    rc, out, err = run(root, 'lint')
    assert rc == 0, ('E: an unclosed fence AFTER the banner was refused:\n%s'
                     % (out_text(out) + err))
    rc, out, err = run(root, 'board')
    assert rc == 0, err
    assert 'unclosed in Still owed' not in out_text(out), out_text(out)

    # F. An unclosed fence ABOVE the section swallows the `## Banner` heading itself, so
    #    there is no banner: already red (pinned here so it stays red).
    write(note, fenced_note(u'', before=u'```\nunclosed above\n\n'))
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    assert rc == 1, ('F: an unclosed fence above the banner linted clean:\n%s' % text)
    assert first_match(text, r'has no `## Banner` heading') is not None, text

    # G. Control: the live banner is a BLOCKQUOTE, and a `> ```` line is not a fence to
    #    `_FENCE_RE` (in CommonMark the blockquote's end closes it anyway), so an
    #    "unclosed" quoted fence does not swallow `## Still owed` and is not refused.
    write_banner(root, BANNER_TEXT + u'```\nquoted example\n')
    rc, out, err = run(root, 'lint')
    assert rc == 0, ('G: a blockquoted fence was refused:\n%s' % (out_text(out) + err))
    rc, out, err = run(root, 'board')
    assert rc == 0, err
    assert 'quoted example' in out_text(out), out_text(out)

    # Restore control.
    write_banner(root, BANNER_TEXT)
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err


def test_lint_check_12_refuses_a_reappearing_tasks_banner_file():
    """`tasks/BANNER.md` is a TOMBSTONE since the 2026-09-06 cutover: the banner lives
    only in the `## Banner` section of `<root>/HANDOFF.md`, and a `tasks/BANNER.md`
    that reappears is a check-12 violation even when the note's banner is fine.

    Why a refusal and not a skip: the file is still in `NON_TASK_MD`, so the scanners
    would ignore it -- and a session that wrote its banner there out of habit would see
    lint stay green while `board` printed a DIFFERENT banner, the fail-by-passing shape
    in the one file whose job is to be read first.
    """
    root = good_tree('tombstone')
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err
    write(os.path.join(root, 'tasks', 'BANNER.md'), BANNER_TEXT)
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    assert rc == 1, ('a reappearing tasks/BANNER.md was tolerated:\n%s' % text)
    line = first_match(text, r'BANNER\.md.*retired at the 2026-09-06 cutover')
    assert line is not None, text
    assert 'HANDOFF.md' in line, line
    # `board` still renders (it reads the note, and the note is fine): the tombstone is
    # lint's to enforce, before the commit, not the reader's to trip over.
    rc, out, err = run(root, 'board')
    assert rc == 0, err
    os.remove(os.path.join(root, 'tasks', 'BANNER.md'))
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err


def test_lint_reads_no_board_and_check_13_is_gone():
    """The 2026-09-06 cutover, from lint's side: a note with NO row table lints clean,
    a note whose old board prose contradicts the tree lints clean, and there is no
    `check_board_sync` in `LINT_CHECKS` (12 long; the number 13 is never reused).

    Between 2026-09-06c and the cutover, `test_lint_check_13_reports_board_drift_and_a_
    tableless_board` pinned the opposite of all three (its body is in git history under
    that name, and its sabotage record is `docs/history/tasktool-proof-2026-08.md`).
    This case is its inverse, kept so the retirement is a pinned fact rather than an
    absence: the tree is the sole authority, and lint has nothing to reconcile it
    against.
    """
    assert len(TM.LINT_CHECKS) == 13, [c.__name__ for c in TM.LINT_CHECKS]
    assert 'check_board_sync' not in [c.__name__ for c in TM.LINT_CHECKS]
    assert not hasattr(TM, 'check_board_sync')

    root = sync_tree('lint_noboard')
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err

    # Old board prose that now contradicts the tree: not lint's business.
    bpath = banner_path(root)
    note = read(bpath).decode('utf-8')
    write(bpath, note.replace('The summary paragraph as the BOARD states it.',
                              'The summary paragraph, REWRITTEN in the note only.'))
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err

    # A note that is ONLY the one-hop shape: clean too.
    write_banner(root, BANNER_TEXT)
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err
    assert 'clean (13 checks, 7 task file(s) parsed)' in out_text(out), out_text(out)


def show_log_keys(root, tid, *extra):
    """The `### <key>` order `show` printed, and the raw stdout beside it."""
    rc, out, err = run(root, 'show', tid, *extra)
    assert rc == 0, err
    lines = out_lines(out)
    return [l[4:].strip() for l in lines if l.startswith('### ')], lines


def test_show_renders_the_log_newest_first_and_never_touches_the_file():
    """`show` prints the Log NEWEST FIRST, above the body, truncated to SHOW_LOG_HEAD
    entries with the truncation announced; the file stays append-only and untouched.

    The complaint (2026-09-06, a session's trial feedback): the file appends, so the
    top of a long task is its OLDEST state and a reader takes the stale summary as
    current -- `P6`'s summary still described the branch as untested weeks after the
    Log recorded it tested. The fix is in the VIEW only (Jira's comment order); the
    file is unchanged because `git diff` on an append-only Log is readable and a
    prepend-only one is not.
    """
    root = good_tree('shownf')
    path = os.path.join(root, 'tasks', 'T2-next-alpha.md')
    for n in range(1, 8):
        rc, out, err = run(root, 'comment', 'T2', '-m', 'entry number %d' % n,
                           '--session', '%s%s' % (KEY, 'abcdefg'[n - 1]))
        assert rc == 0, err
    before = read(path)
    file_keys = [l[4:].strip() for l in before.decode('utf-8').split('\n')
                 if l.startswith('### ')]
    assert file_keys == ['%s%s' % (KEY, c) for c in 'abcdefg'], file_keys

    keys, lines = show_log_keys(root, 'T2')
    assert keys == list(reversed(file_keys))[:TM.SHOW_LOG_HEAD], (keys, lines)
    head = [l for l in lines if l.startswith('## Log')]
    assert len(head) == 1 and 'newest first' in head[0], lines
    assert 'showing %d of 7 entries' % TM.SHOW_LOG_HEAD in head[0], head[0]
    assert '--head 0' in head[0], 'the truncation must say how to see everything'
    # The Log sits ABOVE the summary, which is the whole point.
    assert lines.index(head[0]) < lines.index('Summary line.'), lines

    keys, lines = show_log_keys(root, 'T2', '--head', '0')
    assert keys == list(reversed(file_keys)), keys
    assert 'showing' not in [l for l in lines if l.startswith('## Log')][0]
    keys, lines = show_log_keys(root, 'T2', '--head', '2')
    assert keys == list(reversed(file_keys))[:2], keys
    keys, lines = show_log_keys(root, 'T2', '--section', 'log', '--head', '0')
    assert keys == list(reversed(file_keys)) and 'Summary line.' not in lines, lines
    keys, lines = show_log_keys(root, 'T2', '--section', 'summary')
    assert keys == [] and 'Summary line.' in lines, lines

    # JSON is never cut: it is what a tool reads, and a tool has no scroll to save.
    rc, data, err = rj(root, 'show', 'T2')
    assert [e['session'] for e in data['log']] == list(reversed(file_keys)), data['log']
    assert data['log'][0]['text'].strip() == 'entry number 7', data['log'][0]

    rc, out, err = run(root, 'show', 'T2', '--section', 'nope')
    assert rc == 2 and 'It has: summary, log' in err, (rc, err)
    rc, out, err = run(root, 'show', 'T2', '--head', '-1')
    assert rc == 2, (rc, err)
    assert read(path) == before, 'show wrote the file'


def test_the_banner_may_not_carry_a_glyph_the_board_cannot_render():
    """Check 12, fourth clause: no character `ascii_safe` would escape.

    FOUND BY LOOKING AT THE OUTPUT, not by a test. `ASCII_FOLD` was censused out of task
    titles and bodies, and `tasks/BANNER.md` did not exist when that census ran -- so the
    first real banner, written in the house banner style, opened the session-start view
    with a literal escape sequence::

        \\u23f0 `TK53`: 15 appends remain. Until they land, deleting `tasks/` loses ...

    The escape fallback is right for a TITLE (lossy but honest, written once by someone
    who sees the result) and wrong for the banner, which is free prose rewritten every
    session and printed at the very top of the view. A reader cannot tell noise from
    content and nothing complains -- the fail-by-passing shape, in the one file whose
    whole job is to be read first.

    So the two glyphs already in use were mapped, and the GAP was made mechanical: the
    next session that pastes an emoji is told at `lint` time instead of shipping noise.
    Deliberately scoped to the banner; making every unmapped glyph fatal would redden 153
    task files nobody is editing, and the fold exists precisely so those render.

    Observed red before `unmappable` existed -- and note this case cannot be caught by
    `test_board_ascii_under_cp1252`, which proves the output IS ascii, which an escape
    sequence also is.
    """
    root = good_tree('bannerglyph')

    write_banner(root, u'%s -- state of play \U0001F680 shipping\nsecond line\n' % KEY)
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    assert rc == 1, text
    line = first_match(text, r'character\(s\) `board` cannot render')
    assert line is not None, text
    assert 'U+1F680' in line, line

    # A glyph that IS mapped stays green -- this is a check on renderability, not an
    # ASCII-only rule, and banning the warn badge from the banner would be absurd.
    write_banner(root, u'%s -- state of play\n⚠ a real trap\n' % KEY)
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err
    rc, out, err = run(root, 'board')
    assert rc == 0, err
    assert '(!) a real trap' in out_text(out), out_text(out)

    # Restore control.
    write_banner(root, BANNER_TEXT)
    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err


def test_non_task_md_is_skipped_only_at_the_top():
    """The exclusion is exact-name and TOP-LEVEL ONLY, and both halves are load-bearing.

    `README.md` is markdown that lives in `tasks/` for a reader (`BANNER.md` was, until
    the 2026-09-06 cutover; it stays in the skip list so that a reappearing one is
    check 12's violation and not a parse failure); without the skip they would be
    loaded as tasks and fail checks 1 and 3 on every run. But an
    exemption that TRAVELS WITH THE ARCHIVE MOVE is an exemption that hides a real record
    -- so nothing under `closed/` is exempt, and a `README.md` filed there is a parse
    failure rather than a quiet omission.

    The skip is duplicated on purpose: `Store.md_paths` (the scanner) and `disk_md_count`
    (check 10's independent recount) each apply it. Both are asserted here, because a skip
    applied in only one of them makes the recount disagree with the scan on every run --
    which would present as the blind-parser violation and send the next reader hunting a
    scanner bug that does not exist.
    """
    root = good_tree('nontask')
    rc, data, err = rj(root, 'counts')
    assert (data['total'], data['disk_total']) == (7, 7), data

    write(os.path.join(root, 'tasks', 'README.md'),
          '# tasks/\n\nProse for a human. Not a task, and never scanned as one.\n')
    rc, out, err = run(root, 'lint')
    assert rc == 0, ('a top-level README.md was scanned as a task:\n%s'
                     % (out_text(out) + err))
    assert 'clean (13 checks, 7 task file(s) parsed)' in out_text(out), out_text(out)
    rc, data, err = rj(root, 'counts')
    assert (data['total'], data['disk_total']) == (7, 7), (
        'README.md reached one of the two scanners: %s' % data)
    assert (data['disk_open'], data['disk_closed']) == (7, 0), data

    # tasks/BANNER.md is ABSENT in every one of those runs since the cutover (the banner
    # is in the note) -- state it, rather than let it be an incidental fact of the
    # fixture.
    assert not os.path.isfile(os.path.join(root, 'tasks', 'BANNER.md'))
    assert os.path.isfile(banner_path(root))
    assert set(TM.NON_TASK_MD) == set(['BANNER.md', 'README.md']), TM.NON_TASK_MD

    # ... and under closed/ the same filename IS scanned, and fails.
    write(os.path.join(root, 'tasks', 'closed', 'README.md'),
          '# archived prose\n\nThis is not a task file and must not be treated as one.\n')
    rc, out, err = run(root, 'lint')
    text = out_text(out) + err
    assert rc == 1, ('closed/README.md was exempted from the scan:\n%s' % text)
    assert 'closed/README.md' in text, text


def test_board_stays_under_its_size_ceiling():
    """A3.3: board size is PINNED, not aspirational.

    Four prose claims in this repo said the board was "~25 lines" -- `scripts/task.py`'s
    own docstring and `docs/tasktool-spec.md` twice among them -- and by the time the
    banner and the row briefs landed, none of them was measured against anything. A stale
    size claim is exactly the rot class this repo documents, and the answer is the one it
    prescribes: derive the number, or pin it with a test.

    THE CORPUS IS DELIBERATELY THE WORST LEGAL CASE, not a typical one. Full banner (14
    lines, the cap), the full NOW budget with a maximum-length `brief` AND a summary
    paragraph, the full NEXT budget with a maximum-length `brief` on every row. A ceiling
    measured against a small corpus is a ceiling that has never been tested.
    """
    banner = '\n'.join(['%s -- fixture banner at exactly the cap.' % KEY] +
                       ['banner line %d' % n
                        for n in range(TM.BANNER_MAX_LINES - 1)]) + '\n'
    assert len(banner.rstrip('\n').split('\n')) == TM.BANNER_MAX_LINES

    # The NEXT budget is the SHIPPED one, not the fixture's: the ceiling is a claim about
    # the board a real session reads, and that board is budgeted by tasks/config.json
    # (NEXT raised 3 -> 5 on 2026-10-04g; this test then re-measured the ceiling).
    with io.open(os.path.join(REPO_ROOT, 'tasks', 'config.json'), encoding='utf-8') as fh:
        n_next = json.load(fh)['budgets']['NEXT']
    assert n_next >= 1, n_next
    root = fresh('ceiling', banner=banner,
                 config={'budgets': {'NOW': 1, 'NEXT': n_next}})
    os.makedirs(os.path.join(root, 'tasks', 'closed'))
    max_brief = 'b' * TM.BRIEF_MAX
    summary = ('A summary paragraph long enough to wrap to several lines at the width '
               'the board uses, because a NOW row with a one-word summary would make '
               'this ceiling trivially easy to meet and prove nothing about the view a '
               'real session reads.')
    place(root, 'T1', 'the-now-row', title='the NOW row, with a title of realistic length',
          brief=max_brief, pri='NOW', size='L', labels=['infra'],
          body='%s\n\n## Traps\n\n## Log\n' % summary)
    next_ids = ['T%d' % (2 + n) for n in range(n_next)]
    rest = iter('T%d' % (2 + n_next + n) for n in range(3))
    for n, tid in enumerate(next_ids):
        place(root, tid, 'next-%d' % n, title='a NEXT row with a realistic title %d' % n,
              brief=max_brief, pri='NEXT', size='M')
    place(root, next(rest), 'held', title='held', pri='HOLD', size='M', brief=max_brief)
    place(root, next(rest), 'later', title='later', pri='LATER', size='L', brief=max_brief)
    place(root, next(rest), 'someday', title='someday', pri='SOMEDAY', size='S',
          brief=max_brief)

    rc, out, err = run(root, 'lint')
    assert rc == 0, out_text(out) + err
    rc, out, err = run(root, 'board')
    assert rc == 0, err
    lines = out_lines(out)
    while lines and lines[-1] == '':
        lines.pop()

    # The instrument control. A board that printed nothing, or that dropped the banner or
    # the briefs, would satisfy a bare `<=` and pass this test while failing its point.
    assert lines[0].startswith(KEY), lines[:2]
    assert lines[TM.BANNER_MAX_LINES - 1] == 'banner line %d' % (TM.BANNER_MAX_LINES - 2), \
        lines[:TM.BANNER_MAX_LINES]
    assert sum(1 for l in lines if max_brief in l) == 1 + n_next, (
        'the full-budget board should carry %d briefs (1 NOW + %d NEXT):\n%s'
        % (1 + n_next, n_next, out_text(out)))
    assert len(lines) >= 30, ('this corpus cannot produce a board this short -- the '
                              'ceiling is being met by an empty view:\n%s' % out_text(out))
    # The `asks ...` line (TK96, 2026-09-27d) is printed at zero too, so it is part of
    # every board this ceiling measures -- asserted, so a later change that drops it at
    # zero cannot quietly buy the ceiling a line.
    assert sum(1 for l in lines if l.startswith('asks   ')) == 1, out_text(out)

    assert len(lines) <= TM.BOARD_MAX_LINES, (
        'the full-budget board is %d lines, over the stated ceiling of %d. The number is '
        'a CLAIM the tool makes about itself (banner cap + NOW/NEXT budgets); either the '
        'view grew or the claim is stale, and a stale size claim is the rot class this '
        'pin exists to delete.\n%s' % (len(lines), TM.BOARD_MAX_LINES, out_text(out)))


def test_new_help_names_the_100_char_title_cap():
    """A7 footgun 6, second half: the cap appears where a caller meets it.

    `new` refuses a title over 100 characters and never truncates one, which is the right
    behaviour and an infuriating one to discover by hitting it -- the refusal arrives
    after the sentence has been written. The number belongs in `--help`, next to the
    positional it constrains, and it is derived from `TITLE_MAX` rather than typed so that
    raising the cap cannot leave the help text lying.
    """
    root = good_tree('newhelp')
    rc, out, err = run(root, 'new', '--help')
    assert rc == 0, err
    # argparse re-wraps help text to the terminal width, so the sentence under test is
    # split across lines at a column nobody chose. Collapse whitespace before matching:
    # asserting on the wrapped form would pin the console width, not the message.
    text = ' '.join(out_text(out).split())
    assert '%d characters' % TM.TITLE_MAX in text, text
    assert 'refused above that, never truncated' in text, text
    assert TM.TITLE_MAX == 100, TM.TITLE_MAX
    # `--id` and `--brief` are advertised too -- an option nobody can discover is an
    # option that does not exist.
    assert '--id ID' in text, text
    assert '--brief' in text and '%d chars' % TM.BRIEF_MAX in text, text


# --- the sabotage pass -----------------------------------------------------------------
# Each case below breaks the property one lint check guards -- the narrowest *plausible*
# weakening, the typo a real edit makes -- and asserts that lint goes red AND that the
# failure text NAMES the sabotaged subject. That last assertion is what makes the red
# ATTRIBUTABLE: a run that reddens because some other check fired proves nothing about
# the check under test.
#
# Instrument control, in every case: a BASELINE lint on the same tree which must be clean
# (a sabotage on a red baseline is not attributable), and a REBUILD plus a re-lint which
# must be clean again (a restore bug must not be mistakeable for a green sabotage).
#
# Check 10 (`check_min_parsed`) is itself the instrument control for the other nine, so it
# gets THREE sabotages: a corpus shrunk below the declared floor, a genuinely BLIND PARSER
# (a patched copy whose `md_paths` skips `closed/` -- the plausible "lint only cares about
# open tasks" refactor), and THE FLOOR ITSELF SET TO 0, which is the instrument's own
# instrument. The first two ask whether the tool notices broken DATA; only the third asks
# whether it notices its own control being switched off by one config value. It could not,
# until PROOF2.md section 2 found it printing `clean`.

def sab_parses(root):
    """The edit: delete the (empty) `parent:` line while hand-tidying frontmatter."""
    p = os.path.join(root, 'tasks', 'T2-next-alpha.md')
    t = read(p).decode('utf-8').replace('parent:\n', '')
    write(p, t)


def sab_ids_unique(root):
    """The edit: archive a task by COPYING it into closed/ instead of moving it."""
    src = os.path.join(root, 'tasks', 'T5-held-delta.md')
    dst = os.path.join(root, 'tasks', 'closed', 'T5-held-delta.md')
    t = read(src).decode('utf-8').replace('closed:\n', 'closed: %s\n' % KEY)
    write(dst, t)


def sab_filenames(root):
    """The edit: a slug typo on a manual rename -- the id separator is dropped."""
    os.rename(os.path.join(root, 'tasks', 'T3-next-beta.md'),
              os.path.join(root, 'tasks', 'T3next-beta.md'))


def sab_enums(root):
    """The edit: a hand-typed date loses its zero padding (2026-8-21)."""
    p = os.path.join(root, 'tasks', 'T4-later-gamma.md')
    write(p, read(p).decode('utf-8').replace('moved: 2026-08-21', 'moved: 2026-8-21'))


def sab_enums_open_blank(root):
    """The RELAXATION, side (a): blank BOTH pri and size on an OPEN row.

    check_enums exempts pri/size from the enum under ``closed/`` (a closed record is not
    competing for a rank). A relaxation is the edit most likely to fail by passing, so it
    is sabotaged from both sides: the exemption must not LEAK OUT of closed/ (this case),
    and inside closed/ "optional" must not degrade into "unchecked" (the next one).
    """
    p = os.path.join(root, 'tasks', 'T4-later-gamma.md')
    t = read(p).decode('utf-8').replace('pri: LATER\n', 'pri:\n')
    write(p, t.replace('size: ?\n', 'size:\n'))


def sab_enums_closed_bad(root):
    """The RELAXATION, side (b): a NON-empty but bogus pri on a CLOSED record.

    The task is closed THROUGH the tool first, so the only hand edit is the bogus value
    and the red is attributable to it rather than to the archive move.
    """
    rc, out, err = run(root, 'close', 'T7', '-m', 'shipped', '--session', KEY)
    assert rc == 0, err
    rc, mid = lint_text(root)
    assert rc == 0, 'setup is not green after a legal close:\n%s' % mid
    p = os.path.join(root, 'tasks', 'closed', 'T7-someday-eps.md')
    t = read(p).decode('utf-8')
    assert '\npri:' in t, t
    write(p, re.sub(r'(?m)^pri:.*$', 'pri: URGENT', t, count=1))


def sab_pri_budget_now(root):
    """The edit: hand-edit a second row to `pri: NOW`, skipping `promote`'s refusal."""
    p = os.path.join(root, 'tasks', 'T4-later-gamma.md')
    write(p, read(p).decode('utf-8').replace('pri: LATER', 'pri: NOW'))


def sab_pri_budget_next(root):
    """The edit: a fourth row hand-edited to `pri: NEXT`.

    INSTRUMENT CORRECTION, 2026-08-21. The first version of this probe bumped ONE row to
    NEXT on a tree that had two, reaching THREE -- which is the cap, not over it -- and
    came back ``task lint: clean``. That green was the PROBE's fault, not the check's: it
    never drove the property it named. The setup now fills the budget legally THROUGH the
    tool (and asserts the tree is still green at exactly the cap, so the later red is
    attributable to the one hand edit and not to the setup), and only then makes the
    fourth row NEXT.
    """
    rc, out, err = run(root, 'promote', 'T5', 'NEXT', '--session', KEY)
    assert rc == 0, err
    rc, mid = lint_text(root)
    assert rc == 0, 'setup is not green at exactly the cap:\n%s' % mid
    p = os.path.join(root, 'tasks', 'T4-later-gamma.md')
    write(p, read(p).decode('utf-8').replace('pri: LATER', 'pri: NEXT'))


def sab_deps(root):
    """The edit: a dep id typo -- T2 becomes T20, which blocks T3 forever."""
    p = os.path.join(root, 'tasks', 'T3-next-beta.md')
    write(p, read(p).decode('utf-8').replace('deps: [T2]', 'deps: [T20]'))


def sab_deps_cycle(root):
    """The edit: close the loop by hand, skipping `dep add`'s cycle refusal."""
    p = os.path.join(root, 'tasks', 'T2-next-alpha.md')
    write(p, read(p).decode('utf-8').replace('deps: []', 'deps: [T3]'))


def sab_parents(root):
    """The edit: archive the parent group while a child is still open."""
    src = os.path.join(root, 'tasks', 'T6-the-group.md')
    dst = os.path.join(root, 'tasks', 'closed', 'T6-the-group.md')
    write(dst, read(src).decode('utf-8').replace('closed:\n', 'closed: %s\n' % KEY))
    os.remove(src)


def sab_closed_field(root):
    """The edit: `mv` a finished task into closed/ without stamping the date."""
    src = os.path.join(root, 'tasks', 'T7-someday-eps.md')
    shutil.move(src, os.path.join(root, 'tasks', 'closed', 'T7-someday-eps.md'))


def sab_labels(root):
    """The edit: a label case slip -- infra becomes Infra."""
    p = os.path.join(root, 'tasks', 'T1-the-now-row.md')
    write(p, read(p).decode('utf-8').replace('labels: [infra]', 'labels: [Infra]'))


def sab_min_parsed_floor(root):
    """Instrument control, part 1: the corpus shrinks below the declared floor."""
    for name in ('T5-held-delta.md', 'T6-the-group.md', 'T7-someday-eps.md'):
        os.remove(os.path.join(root, 'tasks', name))
    # T4's parent T6 is gone, so keep the tree otherwise consistent.
    p = os.path.join(root, 'tasks', 'T4-later-gamma.md')
    write(p, read(p).decode('utf-8').replace('parent: T6', 'parent:'))


def sab_min_parsed_disabled(root):
    """Instrument control, part 3 -- SABOTAGING THE INSTRUMENT ITSELF.

    Every other case here breaks the DATA and asks whether the tool notices. This one
    breaks the TOOL'S CONFIGURED CONTROL and asks the same question, which is the harder
    half: `docs/sabotage-procedure.md` requires controlling your instrument as well as
    your subject. The narrowest plausible weakening is not deleting the floor (that was
    already refused) -- it is the edit a real session makes when a zero-headroom floor
    reddens on a tidy: set it to 0 "for now". Before the fix that printed `clean`.
    """
    cfg = os.path.join(root, 'tasks', 'config.json')
    data = json.loads(read(cfg).decode('utf-8'))
    data['min_tasks_parsed'] = 0
    write(cfg, json.dumps(data, indent=2) + '\n')


def sab_enums_updated(root):
    """The edit: `updated` loses its zero padding, exactly as `moved` can.

    Sabotaged separately from `moved` and not assumed to be covered by it: the two are
    validated by the same helper NOW, and the plausible weakening is a future refactor
    that keeps the loop over ('created', 'moved') and forgets to add the third field --
    which is silent, because a task whose `updated` is garbage still lints on every other
    clause.
    """
    p = os.path.join(root, 'tasks', 'T4-later-gamma.md')
    write(p, read(p).decode('utf-8').replace('updated: 2026-08-21', 'updated: 2026-8-21'))


def sab_enums_updated_before_moved(root):
    """The edit: `updated` hand-set behind `moved`.

    This is the state the write path cannot produce (every op that bumps `moved` bumps
    `updated`), which is exactly why it needs a check: it can only arrive by hand or by a
    tool that stamps one and not the other, and both are silent. The ORDER clause is the
    load-bearing part of the moved/updated pair -- without it, "updated is the last write"
    is a claim nothing tests.
    """
    p = os.path.join(root, 'tasks', 'T2-next-alpha.md')
    t = read(p).decode('utf-8').replace('moved: 2026-08-21', 'moved: 2026-08-21c')
    write(p, t)


def sab_source_blank(root):
    """The edit: blank `source` -- the value a careless in-place migration leaves behind.

    Not a bogus value: an EMPTY one, because that is what an added-but-unfilled key looks
    like, and "the key is present" is the weaker property a parser check would settle for.
    """
    p = os.path.join(root, 'tasks', 'T5-held-delta.md')
    write(p, read(p).decode('utf-8').replace('source: hand\n', 'source:\n'))


def sab_source_typo(root):
    """The edit: `board` -> `Board`, the near-miss of a fixed value.

    sync keys its whole CORPUS-ONLY behaviour off this field, so a value that reads
    correctly to a human and matches nothing mechanically is the expensive failure -- a
    `Board` task is silently "never seen in a source", i.e. treated as hand-filed and
    never reported.
    """
    p = os.path.join(root, 'tasks', 'T6-the-group.md')
    write(p, read(p).decode('utf-8').replace('source: hand', 'source: Board'))


def sab_related_dangling(root):
    """The edit: a `related` id that resolves to nothing (T5 -> T50, a digit fat-finger)."""
    p = os.path.join(root, 'tasks', 'T5-held-delta.md')
    write(p, read(p).decode('utf-8').replace('related: []', 'related: [T50]'))


def sab_related_self(root):
    """The edit: a task related to itself -- what a copy-pasted `set related` line does."""
    p = os.path.join(root, 'tasks', 'T5-held-delta.md')
    write(p, read(p).decode('utf-8').replace('related: []', 'related: [T5]'))


def sabotage(name, breaker, pattern):
    """Baseline green -> break -> attributable red -> rebuild -> green. Returns the line.

    ``pattern`` is matched per LINE, not against the whole text: a red whose matching
    substring is spread across two unrelated violations is not evidence about one check.
    """
    root = good_tree(name)
    rc0, base = lint_text(root)
    assert rc0 == 0, ('BASELINE NOT GREEN -- a sabotage on a red baseline is not '
                      'attributable:\n%s' % base)
    breaker(root)
    rc1, text = lint_text(root)
    assert rc1 != 0, ('GREEN UNDER SABOTAGE -- the check does not guard this:\n%s' % text)
    line = first_match(text, pattern)
    assert line is not None, (
        'red, but NOT ATTRIBUTABLE: no line matched %r, so this run is evidence about '
        'some other check:\n%s' % (pattern, text))
    root = good_tree(name)
    rc2, back = lint_text(root)
    assert rc2 == 0, ('RESTORE NOT GREEN -- a restore bug must not be mistakeable for a '
                      'green sabotage:\n%s' % back)
    return line


def test_sabotage_check_parses():
    """check_1: delete the empty `parent:` line from T2. Regex: `missing keys`.

    2026-08-21 observed::

        FAIL: <t>/sab/tasks/T2-next-alpha.md: missing keys ['parent'], unknown keys -
        (all fourteen keys are always present -- see SPEC.md section 3.1). Fix the
        frontmatter by hand -- the fourteen keys are fixed and always present.

    THE BARE DASH (``TK65``, fixed 2026-09-07b). Note ``unknown keys -`` above: an empty
    list rendered as ``-``, so the ABSENCE of unknown keys reads as a key NAMED "-". This
    was one of a pair; ``check_pri_budget``'s half was fixed 2026-08-21 and this half was
    missed, which is exactly how an unmatched half gets rediscovered as a "new" defect
    later. ``(none)`` is the established rendering elsewhere in ``task.py`` -- asserted
    below so a third spelling cannot be introduced quietly.
    """
    line = sabotage('sab_parses', sab_parses, r'missing keys')
    assert 'T2-next-alpha.md' in line, line
    assert "missing keys ['parent']" in line, line
    assert 'unknown keys (none)' in line, line
    assert 'unknown keys -' not in line, line


def test_sabotage_check_ids_unique():
    """check_2: copy T5 into closed/ instead of moving it. Regex: `id 'T5' is used by BOTH`.

    2026-08-21 observed::

        FAIL: id 'T5' is used by BOTH <t>/sab/tasks/T5-held-delta.md and
        <t>/sab/tasks/closed/T5-held-delta.md. Ids are addresses and are never reused;
        give one of them a fresh id from `task.py new`.
    """
    line = sabotage('sab_ids', sab_ids_unique, r"id 'T5' is used by BOTH")
    assert 'closed' in line, line


def test_sabotage_check_filenames():
    """check_3: rename T3-next-beta.md to T3next-beta.md. Regex: `does not start with 'T3-'`.

    2026-08-21 observed::

        FAIL: <t>/sab/tasks/T3next-beta.md does not start with 'T3-'. The filename is
        cosmetic, but a filename that disagrees with the id makes `ls` lie; rename the
        file (the id stays put).
    """
    sabotage('sab_filenames', sab_filenames, r"does not start with 'T3-'")


def test_sabotage_check_enums_moved():
    """check_4: `moved: 2026-08-21` -> `2026-8-21`. Regex: `moved is '2026-8-21'`.

    2026-08-21 observed::

        FAIL: <t>/sab/tasks/T4-later-gamma.md: moved is '2026-8-21', not a session key
        (YYYY-MM-DD with an optional single lowercase letter). One of the stamps was
        typed by hand; fix the wrong one.
    """
    sabotage('sab_enums', sab_enums, r"moved is '2026-8-21'")


def test_sabotage_check_enums_open_blank():
    """check_4 relaxation (a): blank BOTH pri and size on the OPEN row T4 -- the closed/
    exemption must not leak out. Regex: `pri '' is not one of`.

    2026-08-21 observed::

        FAIL: <t>/sab/tasks/T4-later-gamma.md: pri '' is not one of ['NOW', 'NEXT',
        'LATER', 'HOLD', 'SOMEDAY'] (it may be empty only under closed/).
    """
    line = sabotage('sab_openblank', sab_enums_open_blank, r"pri '' is not one of")
    assert 'only under closed/' in line, line


def test_sabotage_check_enums_closed_bad():
    """check_4 relaxation (b): close T7 legally, then hand-set `pri: URGENT` on the closed
    record -- "optional" must not degrade into "unchecked". Regex: `pri 'URGENT' is not
    one of`.

    2026-08-21 observed::

        FAIL: <t>/sab/tasks/closed/T7-someday-eps.md: pri 'URGENT' is not one of
        ['NOW', 'NEXT', 'LATER', 'HOLD', 'SOMEDAY'].
    """
    line = sabotage('sab_closedbad', sab_enums_closed_bad, r"pri 'URGENT' is not one of")
    assert 'closed' in line, line


def test_sabotage_check_pri_budget_now():
    """check_5: hand-edit a second row to `pri: NOW`. Regex: `found 2 open NOW`.

    2026-08-21 observed::

        FAIL: found 2 open NOW row(s) (T1, T4), must be exactly 1. NOW is the one row an
        unassigned session picks up: with none it has no answer, with more than one it
        has no ranking. Set the count with `task.py promote <id> NOW --demote <id2>
        <pri2>`.
    """
    line = sabotage('sab_now', sab_pri_budget_now, r'found 2 open NOW')
    assert 'T1' in line and 'T4' in line, line


def test_sabotage_check_pri_budget_next():
    """check_5 (NEXT): fill NEXT legally to the cap, then hand-edit a fourth row to
    `pri: NEXT`. Regex: `found 4 open NEXT`.

    2026-08-21 observed::

        FAIL: found 4 open NEXT row(s) ['T2', 'T3', 'T4', 'T5'], cap is 3. Demote one to
        LATER -- the cap is the mechanism that forces the ranking argument to happen
        once, at write time.
    """
    sabotage('sab_next', sab_pri_budget_next, r'found 4 open NEXT')


def test_sabotage_check_deps():
    """check_6: dep id typo T2 -> T20. Regex: `dep 'T20' resolves to no task`.

    2026-08-21 observed::

        FAIL: <t>/sab/tasks/T3-next-beta.md: dep 'T20' resolves to no task (open or
        closed). If it is retired, drop it with `task.py dep rm T3 T20`; a dep that
        resolves to nothing blocks forever.
    """
    sabotage('sab_deps', sab_deps, r"dep 'T20' resolves to no task")


def test_sabotage_check_deps_cycle():
    """check_6 (cycle): hand-add `deps: [T3]` to T2, closing the T2<->T3 loop.
    Regex: `dependency cycle`.

    2026-08-21 observed::

        FAIL: <t>/sab/tasks/T2-next-alpha.md: dependency cycle T2 -> T3 -> T2. Nothing in
        the cycle can ever be ready.
    """
    line = sabotage('sab_cycle', sab_deps_cycle, r'dependency cycle')
    assert 'T2 -> T3 -> T2' in line, line


def test_sabotage_check_parents():
    """check_7: archive parent T6 while child T4 is open. Regex: `still has open children`.

    2026-08-21 observed::

        FAIL: <t>/sab/tasks/closed/T6-the-group.md is CLOSED but still has open children
        ['T4']. Either reopen it or close the children -- a closed parent is what tells
        the next session the group is done.
    """
    line = sabotage('sab_parents', sab_parents, r'still has open children')
    assert 'T4' in line, line


def test_sabotage_check_closed_field():
    """check_8: `mv` T7 into closed/ without stamping `closed`. Regex: ``closed` field is
    empty``.

    2026-08-21 observed::

        FAIL: <t>/sab/tasks/closed/T7-someday-eps.md is under closed/ but its `closed`
        field is empty. Re-close it with `task.py close T7 -m ...` so the date is
        recorded.
    """
    sabotage('sab_closedfield', sab_closed_field, r'`closed` field is empty')


def test_sabotage_check_labels():
    """check_9: label case slip infra -> Infra. Regex: `label 'Infra' is not in the
    declared vocabulary`.

    2026-08-21 observed::

        FAIL: <t>/sab/tasks/T1-the-now-row.md: label 'Infra' is not in the declared
        vocabulary ['formal', 'perf', 'docs', 'infra']. Add it to tasks/config.json
        deliberately, or use an existing one.
    """
    sabotage('sab_labels', sab_labels,
             r"label 'Infra' is not in the declared vocabulary")


def test_sabotage_check_min_parsed_floor():
    """check_10, instrument control part 1: delete three task files (corpus 7 -> 4, floor
    7). Regex: `parsed only 4 task file`.

    2026-08-21 observed::

        FAIL: parsed only 4 task file(s), floor min_tasks_parsed=7. Either the tasks
        directory is nearly empty or the parser has gone blind -- and a lint that parses
        nothing passes forever. Fix the parser rather than lowering the floor.
    """
    line = sabotage('sab_floor', sab_min_parsed_floor, r'parsed only 4 task file')
    assert 'rather than lowering the floor' in line, line


def test_sabotage_check_enums_updated():
    """check_4 (`updated`): `updated: 2026-08-21` -> `2026-8-21`.
    Regex: `updated is '2026-8-21'`.

    2026-08-21 observed::

        FAIL: <t>/sab/tasks/T4-later-gamma.md: updated is '2026-8-21', not a session key
        (YYYY-MM-DD with an optional single lowercase letter). One of the stamps was
        typed by hand; fix the wrong one.
    """
    sabotage('sab_updated', sab_enums_updated, r"updated is '2026-8-21'")


def test_sabotage_check_enums_stamp_order():
    """check_4 (order): hand-set `moved` AHEAD of `updated` -- the one stamp state the
    write path cannot produce. Regex: `updated 2026-08-21 sorts before moved 2026-08-21c`.

    2026-08-21 observed::

        FAIL: <t>/sab/tasks/T2-next-alpha.md: updated 2026-08-21 sorts before moved
        2026-08-21c, which the write path cannot produce: every op that bumps `moved`
        bumps `updated` too (SPEC.md section 3.1). One of the stamps was typed by hand;
        fix the wrong one.
    """
    sabotage('sab_order', sab_enums_updated_before_moved,
             r'updated 2026-08-21 sorts before moved 2026-08-21c')


def test_sabotage_check_enums_source_blank():
    """check_4 (`source`): blank `source` -- an added-but-unfilled key, not a bogus value.
    Regex: `source is empty`.

    2026-08-21 observed::

        FAIL: <t>/sab/tasks/T5-held-delta.md: source is empty. Every task records where
        it came from: ['board', 'hand'], or a repo-relative path like
        docs/perf-round6-audit-2026-08.md. It is set once at `new` and never changes.
    """
    sabotage('sab_srcblank', sab_source_blank, r'source is empty')


def test_sabotage_check_enums_source_typo():
    """check_4 (`source` typo): `source: hand` -> `Board`, the near-miss of a fixed value.
    Regex: `source 'Board' is neither`.

    2026-08-21 observed::

        FAIL: <t>/sab/tasks/T6-the-group.md: source 'Board' is neither ['board', 'hand']
        nor a path. A bare word that is not one of the two fixed values is almost always
        a typo for one of them (board/Board/handoff), and a vocabulary that admits typos
        answers no query.
    """
    sabotage('sab_srctypo', sab_source_typo, r"source 'Board' is neither")


def test_sabotage_check_deps_related_dangling():
    """check_6 (`related`): related id typo T5 -> T50.
    Regex: `related id 'T50' resolves to no task`.

    2026-08-21 observed::

        FAIL: <t>/sab/tasks/T5-held-delta.md: related id 'T50' resolves to no task (open
        or closed). `related` is navigation: a link that goes nowhere costs the reader
        the lookup before it tells them anything.
    """
    sabotage('sab_reldangle', sab_related_dangling,
             r"related id 'T50' resolves to no task")


def test_sabotage_check_deps_related_self():
    """check_6 (`related` self): a task related to ITSELF.
    Regex: `related lists T5 itself`.

    2026-08-21 observed::

        FAIL: <t>/sab/tasks/T5-held-delta.md: related lists T5 itself. Remove it with
        `task.py set T5 related "..."` -- a self-link renders as a pointer to the page
        you are already on.
    """
    sabotage('sab_relself', sab_related_self, r'related lists T5 itself')


def test_sabotage_check_min_parsed_disabled():
    """check_10, instrument control part 3 -- THE INSTRUMENT'S OWN INSTRUMENT: set the
    floor itself to 0, the one-value edit that switches the control off.
    Regex: `expected a positive integer`.

    2026-08-21 observed::

        FAIL: <t>/sab/tasks/config.json has min_tasks_parsed = 0; expected a positive
        integer. A value of 0 or less is not a LOWERED floor, it is a DISABLED one -- the
        exact "check that passes forever" this control exists to prevent -- and a
        non-integer (a quoted "99", null, true) is a floor whose comparison is an
        accident. Run `task.py counts` and paste the measured value; lowering it is a
        deliberate, reviewed edit, disabling it is not an edit anyone gets to make
        silently.
    """
    line = sabotage('sab_flooroff', sab_min_parsed_disabled,
                    r'expected a positive integer')
    assert 'config.json' in line, line


def _blind_parser_copy(name):
    """A patched task.py whose `md_paths` stops scanning `closed/`.

    The plausible refactor is "lint only cares about open tasks", which silently halves
    the corpus. A patched COPY is used so the real file is never edited.
    """
    return patched_tool(
        name,
        'for d, is_closed in ((self.dir, False), (self.closed_dir, True)):\n'
        '            if not os.path.isdir(d):',
        'for d, is_closed in ((self.dir, False),):\n'
        '            if not os.path.isdir(d):')


def test_sabotage_check_min_parsed_blind_parser():
    """check_10, instrument control part 2 -- A GENUINELY BLIND PARSER: `md_paths()` stops
    scanning `closed/`. Regex: `parsed only`, plus EXACTLY TWO violations, one of them
    the independent recount.

    The claim in task.py's own sabotage record is that under a blind parser the other
    eleven checks stay green on the half they can still see, and only check 10 notices --
    with BOTH of its assertions: the floor (the corpus shrank) and the recount (WHICH
    directory the scanner stopped seeing). That is a claim about this run, so it is
    asserted here rather than stated in prose.

    2026-08-21 observed::

        FAIL: parsed only 4 task file(s), floor min_tasks_parsed=7. Either the tasks
        directory is nearly empty or the parser has gone blind -- and a lint that parses
        nothing passes forever. Fix the parser rather than lowering the floor.
        violations under the blind parser: 2 (the claim is exactly 2, both from check 10
        -- floor + recount)
    """
    root = good_tree('sab_blind')
    # Move three tasks into closed/ so the blind scanner has something to go blind ABOUT.
    for tid, slug in (('T2', 'next-alpha'), ('T3', 'next-beta'), ('T5', 'held-delta')):
        src = os.path.join(root, 'tasks', '%s-%s.md' % (tid, slug))
        dst = os.path.join(root, 'tasks', 'closed', '%s-%s.md' % (tid, slug))
        t = read(src).decode('utf-8').replace('closed:\n', 'closed: %s\n' % KEY)
        if tid == 'T3':
            t = t.replace('deps: [T2]', 'deps: []')
        write(dst, t)
        os.remove(src)
    rc0, base = lint_text(root)
    assert rc0 == 0, 'BASELINE NOT GREEN -- not attributable:\n%s' % base

    blind = _blind_parser_copy('blind_task.py')
    rc1, text = lint_text(root, blind)
    assert rc1 != 0, 'GREEN UNDER SABOTAGE -- a blind parser went unnoticed:\n%s' % text
    assert first_match(text, r'parsed only') is not None, text

    fails = [l for l in text.split('\n') if l.strip().startswith('FAIL:')]
    assert len(fails) == 2, (
        'the claim is EXACTLY 2 violations, both from check 10 (floor + recount): the '
        'other eleven checks stay green on the half they can still see. Got %d:\n%s'
        % (len(fails), text))
    assert [l for l in fails if 'scan offered' in l], (
        'the recount did not fire; only the floor did, so nothing named WHICH directory '
        'the scanner stopped seeing:\n%s' % text)

    # Restore control: the SAME tree is green again under the real tool.
    rc2, back = lint_text(root)
    assert rc2 == 0, 'RESTORE NOT GREEN:\n%s' % back


# --- the write-path pass: checks whose subject is not an exit code ----------------------
# Some of what this tool guarantees cannot be sabotaged through `lint`'s exit code, and
# that is precisely why those are the ones most likely to ship broken:
#
#   * the parent-depth check WARNS -- its output IS the artifact, and a weakening makes
#     the warning go SILENT while everything stays green;
#   * `ack` and `--mechanical` are write-path rules -- no lint clause can see that a
#     `moved` was bumped by something that should not have bumped it, because the result
#     is a perfectly valid file;
#   * a validator that returns None for everything leaves a corpus that lints clean.
#
# So the subject here is the TEST, not the tree: each case patches a copy of task.py with
# the narrowest plausible weakening, re-runs the test case that claims to guard it against
# that copy, and asserts the test FAILS. A test that still passes against a deliberately
# broken tool is a test that was never checking anything.

def writepath_sabotage(patch_name, old, new, case_fn):
    """Baseline green -> patch a copy -> the guarding TEST must fail -> restore -> green."""
    case_fn()                                     # baseline, against the real tool
    tool = patched_tool(patch_name, old, new)
    message = against(tool, case_fn)
    assert message is not None, (
        'PASSED UNDER SABOTAGE -- %s does not guard this rule. The patch (%r -> %r) '
        'applied, the tool was broken, and the test that claims to catch it was green.'
        % (case_fn.__name__, old[:60], new[:60]))
    assert TASK_PY == REAL_TASK_PY, 'against() leaked the sabotaged tool pointer'
    case_fn()                                     # restore control
    return message


def test_sabotage_wp_parent_depth_warning_can_go_silent():
    """`MAX_PARENT_DEPTH = 2` -> `99` -- "the warning is noisy, raise the threshold",
    which silences it while lint stays green either way.

    This is the shape a warning-only check dies in: nothing reddens, so nothing objects.
    The guarding test is test_parent_depth_warns_and_stays_green, and it must FAIL.

    2026-08-21 observed (the assertion message is the lint output the test was handed --
    a clean line where a WARN was expected)::

        task lint: clean (11 checks, 8 task file(s) parsed)

    RE-MEASURED 2026-08-29: the same run now reads `clean (12 checks, ...)`, check_banner
    having joined the list; 2026-09-06c: `clean (13 checks, ...)`, check_board_sync;
    the 2026-09-06 cutover: `clean (12 checks, ...)` again, check 13 retired.
    The observation is the CLEAN line either way, which is the
    point -- a silenced warning is indistinguishable from a healthy tree.
    """
    message = writepath_sabotage('sab_parent_depth.py',
                                 'MAX_PARENT_DEPTH = 2', 'MAX_PARENT_DEPTH = 99',
                                 test_parent_depth_warns_and_stays_green)
    assert 'clean' in message, message


def test_sabotage_wp_ack_does_not_move_moved():
    """`op_ack` calls the PROGRESS path (`stamp_and_render(task, key, True)`) -- the
    refactor that notices two call sites differ by one constant.

    If an acknowledgement could bump `moved`, a neglected row would look fresh forever and
    the staleness warning could never fire again.

    2026-08-21 observed::

        AssertionError: ack moved `moved` 2026-08-21b -> 2026-08-21c: an acknowledgement
        just laundered a stale row into a fresh one

    RE-POINTED at the 2026-09-06 cutover: `op_ack` is gone, and the housekeeping write
    a review makes is `comment --mechanical`. The same one-constant edit is applied to
    `op_comment` (its `progress(args)` hard-wired to `True`, the flag consulted nowhere
    on that path). The name is kept so the 2026-08-21 record stays countable. Observed
    at the cutover::

        comment --mechanical moved `moved` 2026-08-21b -> 2026-08-21c: a review just
        laundered a stale row into a fresh one
    """
    message = writepath_sabotage(
        'sab_ack_progress.py',
        'task.body = append_log(task.body, key, message)\n'
        '    write_text(task.path, stamp_and_render(task, key, progress(args)))',
        'task.body = append_log(task.body, key, message)\n'
        '    write_text(task.path, stamp_and_render(task, key, True))',
        test_the_moved_updated_split_survives_automation)
    assert 'laundered a stale row' in message, message


def test_sabotage_wp_mechanical_is_honoured():
    """`progress()` hard-wired to True -- the flag is still accepted, parsed and
    documented, and does nothing.

    The failure mode where the flag EXISTS and does nothing is worse than not having it:
    an automation passes it, believes it is behaving, and launders `moved` on every field
    fix it applies.

    2026-08-21 observed::

        AssertionError: set --mechanical moved `moved` 2026-08-21b -> 2026-08-21d
    """
    message = writepath_sabotage(
        'sab_mechanical.py',
        "return not getattr(args, 'mechanical', False)", 'return True',
        test_the_moved_updated_split_survives_automation)
    assert '--mechanical moved' in message, message


def test_sabotage_wp_source_validation_is_not_lenient():
    """`source_problem()` returns None for everything -- a lenient validator, the way
    every lenient validator arrives.

    `sync` keyed its whole CORPUS-ONLY behaviour off `source` (retired at the 2026-09-06
    cutover; the field is still provenance, written once by `new`), so a value that reads
    correctly to a human and matches nothing mechanically made the task invisible to the
    tool forever.

    2026-08-21 observed::

        ("--source 'Board' was accepted", 'T11  <t>/testtmp/prov/tasks/
        T11-bad-source-board.md\\r\\n')
    """
    message = writepath_sabotage(
        'sab_source_lenient.py',
        'def source_problem(value):\n    """Return a complaint',
        'def source_problem(value):\n    return None\n    """Return a complaint',
        test_source_is_written_once_and_never_again)
    assert 'was accepted' in message, message


# --- the LIVE-CORPUS pass ---------------------------------------------------------------
# Everything above runs against a SEVEN-file fixture. The record used to stop there, and
# two of its claims turned out to be true of the fixture and FALSE of the tree the tool
# actually guards: "only the floor notices a blind parser" (with the floor at SPEC.md's
# example value against the live tree, NOTHING noticed) and the check_enums relaxation
# pair, whose evidence cited a baseline of 83 files and a copy at `audit/sb-pri` that does
# not exist. A sabotage record is evidence ABOUT A CORPUS; run it against the corpus.
#
# The original tree is NEVER touched: every case runs on a fresh copytree under tmp.
# A missing live corpus FAILS -- see live_copy(). It is not a skip.

def live_rm_closed(root):
    """The BLOCKER-1 reproduction: delete the whole closed/ archive."""
    shutil.rmtree(os.path.join(root, 'tasks', 'closed'))


def live_open_blank(root):
    """Blank pri AND size on a live OPEN row."""
    p = pick(root, False, 'P10')
    t = read(p).decode('utf-8')
    t = re.sub(r'(?m)^pri: .*$', 'pri:', t, count=1)
    write(p, re.sub(r'(?m)^size: .*$', 'size:', t, count=1))
    return os.path.basename(p)


def live_closed_bogus(root):
    """`pri: URGENT` on a live CLOSED record."""
    p = pick(root, True, 'B1')
    t = read(p).decode('utf-8')
    write(p, re.sub(r'(?m)^pri:.*$', 'pri: URGENT', t, count=1))
    return os.path.basename(p)


def live_sabotage(name, breaker, pattern):
    """The same protocol, on a throwaway copy of the tracked `tasks/` corpus."""
    root = live_copy(name)
    try:
        rc0, base = lint_text(root)
        assert rc0 == 0, ('BASELINE NOT GREEN on the live corpus -- the sabotage is not '
                          'attributable, and the corpus itself is red:\n%s' % base)
        breaker(root)
        rc1, text = lint_text(root)
        assert rc1 != 0, ('GREEN UNDER SABOTAGE on the LIVE corpus -- the check does not '
                          'guard the tree it is supposed to guard:\n%s' % text)
        line = first_match(text, pattern)
        assert line is not None, (
            'red, but not attributable: no line matched %r:\n%s' % (pattern, text))
        return line
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_sabotage_live_min_parsed_floor():
    """`rm -rf tasks/closed` on the LIVE corpus -- the MAJORITY of the files, deleted.
    Regex: `parsed only \\d+ task file`.

    This is the run that shipped GREEN once: with `min_tasks_parsed` at SPEC.md's example
    value of 5, deleting 57 of 99 files printed `clean (10 checks, 42 task file(s)
    parsed)`, exit 0. The floor is zero-headroom now, so it cannot.

    2026-08-21 observed (baseline `clean (11 checks, 150 task file(s) parsed)`)::

        FAIL: parsed only 91 task file(s), floor min_tasks_parsed=150. Either the tasks
        directory is nearly empty or the parser has gone blind -- and a lint that parses
        nothing passes forever. Fix the parser rather than lowering the floor.

    No figures are pinned in the assertion: the counts are properties of the corpus on
    the day it runs, and a hardcoded 150 is the rot this tool exists to delete.
    """
    line = live_sabotage('live_floor', live_rm_closed, r'parsed only \d+ task file')
    assert 'floor min_tasks_parsed=' in line, line


def test_sabotage_live_enums_open_blank():
    """Blank pri AND size on a live OPEN row -- the closed/ exemption must not leak out.
    Regex: `pri '' is not one of`.

    2026-08-21 observed, subject `P10-re-run-the-scope-audit-hand-curated.md`::

        FAIL: <t>/live/tasks/P10-...md: pri '' is not one of ['NOW', 'NEXT', 'LATER',
        'HOLD', 'SOMEDAY'] (it may be empty only under closed/).
        FAIL: <t>/live/tasks/P10-...md: size '' is not one of ['S', 'M', 'L', '?']
        (use "?" when unsized, or empty under closed/).
    """
    line = live_sabotage('live_openblank', live_open_blank, r"pri '' is not one of")
    assert 'only under closed/' in line, line


def test_sabotage_live_enums_closed_bogus():
    """`pri: URGENT` on a live CLOSED record -- optional must not mean unchecked.
    Regex: `pri 'URGENT' is not one of`.

    2026-08-21 observed, subject
    `B1-w3cjobvalid-enumjob2d-star-freeness-hole-closed.md`::

        FAIL: <t>/live/tasks/closed/B1-...md: pri 'URGENT' is not one of ['NOW', 'NEXT',
        'LATER', 'HOLD', 'SOMEDAY'].
    """
    line = live_sabotage('live_closedbogus', live_closed_bogus,
                         r"pri 'URGENT' is not one of")
    assert 'closed' in line, line


def test_sabotage_live_blind_parser():
    """`md_paths()` stops scanning `closed/`, against the LIVE corpus. TWO reds required.

    This is the case that justified the whole live pass. With the floor at its example
    value the fixture said "only check 10 notices"; against the real tree NOTHING noticed.
    With the floor measured AND the independent recount in place, the blind parser must
    produce exactly two violations: the floor (the corpus shrank) and the recount (WHICH
    directory the scanner stopped seeing).

    2026-08-21 observed::

        FAIL: parsed only 91 task file(s), floor min_tasks_parsed=150. Either the tasks
        directory is nearly empty or the parser has gone blind -- and a lint that parses
        nothing passes forever. Fix the parser rather than lowering the floor.
        FAIL: the scan offered 0 closed task file(s) but <t>/live/tasks/closed holds 59
        *.md on disk. The scanner is not seeing the corpus (this is the control, not a
        data problem): fix `Store.md_paths` rather than the count.

    2026-09-05b: "exactly two" was an over-specification of the LIVE corpus, not of the
    guard. Blinding the scanner to `closed/` also dangles every `related:` link from an
    open row to a closed one, and the first such link appeared the day `P3` closed with
    `TK6` still pointing at it (observed, third line alongside the two above)::

        FAIL: <t>/live_blind/tasks/TK6-leaf-family-split-is-storage-true-false-modellab.md:
        related id 'P3' resolves to no task (open or closed). `related` is navigation: ...

    That third red is a CONSEQUENCE of the sabotage, not a weakening of it, so the
    assertion now is: the floor and the recount each fire exactly once, and any other
    violation is a dangling-`related` line -- anything else is still unexplained and fails.
    """
    root = live_copy('live_blind')
    try:
        rc0, base = lint_text(root)
        assert rc0 == 0, 'BASELINE NOT GREEN on the live corpus:\n%s' % base
        blind = _blind_parser_copy('blind_live.py')
        rc1, text = lint_text(root, blind)
        assert rc1 != 0, 'GREEN UNDER SABOTAGE on the LIVE corpus:\n%s' % text
        fails = [l.strip() for l in text.split('\n') if l.strip().startswith('FAIL:')]
        floor = [l for l in fails if 'parsed only' in l]
        recount = [l for l in fails if 'scan offered' in l]
        other = [l for l in fails if l not in floor and l not in recount]
        assert len(floor) == 1, ('the floor must fire exactly once, got %d:\n%s'
                                 % (len(floor), text))
        assert len(recount) == 1, (
            'the independent recount did not fire (exactly once) against the live corpus, '
            'which is the exact hole the live pass was added to close:\n%s' % text)
        unexplained = [l for l in other if 'resolves to no task' not in l]
        assert not unexplained, (
            'violation(s) the blinding does not explain (only dangling `related` links '
            'into closed/ are expected):\n%s' % '\n'.join(unexplained))
        # Restore control.
        rc2, back = lint_text(root)
        assert rc2 == 0, 'RESTORE NOT GREEN:\n%s' % back
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _retired_sync_check_case():
    """One parameter of the refusal test, as a no-arg callable for the harness."""
    test_retired_verbs_refuse_every_old_argv_shape('sync_has_no_delete_path',
                                                   ('sync', '--check'))


def test_sabotage_bprime_check_13_can_go_blind():
    """RE-POINTED at the 2026-09-06 cutover; the name is kept so the 2026-09-06c record
    (three `bprime` cases) stays countable.

    Until the cutover this was `if not report['drift']: return` -> `return` in check 13
    (the check computed the sync report and ignored it; observed `a rewritten item block
    did not redden lint: task lint: clean (13 checks, 7 task file(s) parsed)`). Check
    13 retired with the board, so the sabotage is now the cutover's own: `'sync':
    retired_verb,` deleted from `OPS` -- the parser still knows the verb, dispatch does
    not, and the "refusal" is a traceback with rc 1 that names neither the cutover nor
    the replacement. The guarding test is
    test_retired_verbs_refuse_every_old_argv_shape (the `sync --check` parameter), and
    it must fail on the rc-2 assertion. Observed at the cutover::

        sync_has_no_delete_path: `sync --check` was not refused (rc=1)
    """
    message = writepath_sabotage(
        'sab_retired_sync.py',
        "'ack': retired_verb, 'sync': retired_verb,",
        "'ack': retired_verb,",
        _retired_sync_check_case)
    assert 'was not refused (rc=1)' in message, message


def test_sabotage_bprime_ack_adoption_can_skip_the_flip():
    """RE-POINTED at the 2026-09-06 cutover; the name is kept so the 2026-09-06c record
    stays countable.

    Until the cutover this was `task.fm['source'] = 'board'` deleted from `ack`'s
    adoption branch (observed `ack accepted T5 but did not adopt it (rc=2): task ack:
    REFUSED`). `ack` retired with the board, so the sabotage is now the retirement's
    other failure shape: the refusal message reworded so that it no longer names the
    cutover (`retired at the` -> `removed at the`). The verb still refuses with rc 2 and
    still touches nothing; what is lost is the CITATION -- the phrase the ledger,
    docs/tasktool-spec.md and this module quote, which is what lets a reader who hits
    the refusal find the record. The guarding test is
    test_retired_verbs_refuse_every_old_argv_shape, and it must fail on the message
    assertion. Observed at the cutover (the assertion message is the stderr the test
    was handed)::

        task ack: REFUSED
    """
    def case():
        test_retired_verbs_refuse_every_old_argv_shape('ack_bare', ('ack',))
    message = writepath_sabotage(
        'sab_retired_reworded.py',
        "'`%s` was retired at the %s cutover",
        "'`%s` was removed at the %s cutover",
        case)
    assert 'REFUSED' in message, message


def test_sabotage_bprime_show_can_print_the_log_oldest_first():
    """`list(reversed(parts['log']))` -> `list(parts['log'])` -- the view prints the
    Log in FILE order again, which is the exact complaint the feature answers, while
    the header still says "newest first". The guarding test is
    test_show_renders_the_log_newest_first_and_never_touches_the_file.
    2026-09-06c observed (the assertion message is the `(keys, lines)` tuple; the keys
    the sabotaged view printed, oldest first, are its head)::

        (['2026-08-21a', '2026-08-21b', '2026-08-21c', '2026-08-21d', '2026-08-21e'],
        ['# <t>/shownf/tasks/T2-next-alpha.md  (open)', '', '---', 'id: T2', ...
    """
    message = writepath_sabotage(
        'sab_show_order.py',
        "list(reversed(parts['log']))", "list(parts['log'])",
        test_show_renders_the_log_newest_first_and_never_touches_the_file)
    assert "'%sa'" % KEY in message, message


def sab_rf_path(root):
    """The edit: `tasks/config.json` is renamed and ONE read-first pointer is left behind.

    Deliberately a rename, not a deletion. The corpus defect check 14 was built for is
    exactly this shape -- `migrate.py` went away on 2026-09-07 and 21 of its 22 citations
    stayed -- and it is also the narrowest plausible weakening, since a rename is the edit
    a real session makes while a deletion of a config file is not.
    """
    p = os.path.join(root, 'tasks', 'T2-next-alpha.md')
    write(p, read(p).decode('utf-8').replace('`tasks/config.json`',
                                             '`tasks/settings.json`'))


def sab_rf_symbol(root):
    """The edit: the path stays right and the SYMBOL goes stale, as after a rename."""
    p = os.path.join(root, 'tasks', 'T2-next-alpha.md')
    write(p, read(p).decode('utf-8').replace(
        '`tasks/config.json`', '`tasks/config.json::no_such_key`'))


def test_sabotage_rf_path():
    """check_14, half one: a read-first pointer names a file that is gone.

    2026-09-08 observed, on the fixture tree::

        FAIL: <t>/sab_rf_path/tasks/T2-next-alpha.md:23: read-first pointer
        'tasks/settings.json' resolves to nothing. Tried it against
        <t>/sab_rf_path, <t>/sab_rf_path/tasks, <repo>. A task whose navigation list is
        dead sends a session to a dead end at the moment it is trying to start work --
        fix the pointer or drop the entry.

    THE INSTRUMENT WAS CONTROLLED SEPARATELY, and it had to be: the FIRST version of this
    check reported 22 dead pointers on a clean tree because its token cleaner stripped a
    leading `.` and ate the `../` off every relative link, and a second batch because it
    resolved the code-span LABEL of a markdown link as if it were a path -- the identical
    false-positive that `handoff_lint.py::check_doc_links` records 32 of, read and then
    reproduced anyway. Both are why `sabotage()` asserts a GREEN BASELINE first: a red on a
    tree that was already red proves nothing about the sabotage.
    """
    line = sabotage('sab_rf_path', sab_rf_path, r'resolves to nothing')
    assert 'T2-next-alpha.md' in line, line
    assert 'tasks/settings.json' in line, line


def test_sabotage_rf_symbol():
    """check_14, half two: the path resolves and the SYMBOL does not.

    This is the half that makes the check bite rather than merely tidy -- a renamed
    function leaves the file resolving and the pointer useless, and nothing else in this
    repo resolves a `file::symbol` outside `formal/CORRESPONDENCE.md`.

    2026-09-08 observed::

        FAIL: <t>/sab_rf_symbol/tasks/T2-next-alpha.md:23: read-first pointer
        'tasks/config.json::no_such_key' resolves to a file, but 'no_such_key' does not
        appear in it. A renamed symbol leaves the path green and the pointer useless,
        which is the half of this check that bites. Update the anchor or the name.
    """
    line = sabotage('sab_rf_symbol', sab_rf_symbol, r'does not appear in it')
    assert 'no_such_key' in line, line
    assert 'T2-next-alpha.md' in line, line


def test_the_sabotage_record_is_complete():
    """The module docstring claims 22/22 + 4/4 + 4/4. This counts them. The three
    `test_sabotage_bprime_*` cases (2026-09-06c: check 13, ack adoption, show order;
    the first two RE-POINTED at the 2026-09-06 cutover onto the retired-verb refusal,
    names kept) are counted separately so that the 2026-08-21 record stays what it was.

    A transcribed record is a number in prose, and prose is what rotted in the first
    place: `.scratch/tasktool/sabotage-log.txt` said `22/22` and nothing tied that to the
    cases that produced it, so deleting one was free and invisible. Deleting one now is
    red here -- which is the whole difference between a record and a pin.
    """
    import sys as _sys
    names = [n for n in dir(_sys.modules[__name__]) if n.startswith('test_')]
    fixture = [n for n in names if n.startswith('test_sabotage_check_')]
    writepath = [n for n in names if n.startswith('test_sabotage_wp_')]
    live = [n for n in names if n.startswith('test_sabotage_live_')]
    bprime = [n for n in names if n.startswith('test_sabotage_bprime_')]
    # Check 14's two cases (2026-09-08: a dead PATH, a stale SYMBOL) are counted in their
    # own bucket for the same reason the bprime three are -- so that the 22/22 the
    # 2026-08-21 transcript recorded keeps meaning the twenty-two cases that produced it.
    rf = [n for n in names if n.startswith('test_sabotage_rf_')]
    assert len(fixture) == 22, sorted(fixture)
    assert len(writepath) == 4, sorted(writepath)
    assert len(live) == 4, sorted(live)
    assert len(bprime) == 3, sorted(bprime)
    assert len(rf) == 2, sorted(rf)
    # The `asks` view's two write-path sabotages (TK96, 2026-09-27d), own bucket again.
    ask = [n for n in names if n.startswith('test_sabotage_ask_')]
    assert len(ask) == 2, sorted(ask)
    # And the harness the whole file rests on is the real tool, not a leftover copy.
    assert TASK_PY == REAL_TASK_PY, TASK_PY
    assert os.path.isfile(REAL_TASK_PY), REAL_TASK_PY


# --- `asks`: the ASK-* channel (TK96, 2026-09-27d) -------------------------------------
#
# `task.py asks` lists open `ASK-*` rows (questions only the USER can answer) oldest
# first, with age in days and what each blocks; `board` prints one `asks ...` line under
# `ready ...`. The fail-red half -- the ledger's `asked:` receipt -- is
# `scripts/handoff_lint.py::check_session_receipt`, pinned in
# tests/test_handoff_lint_b_prime.py. Decisions: docs/tk96-ask-channel-2026-09-27.md.

def _days_ago(n):
    return (datetime.date.today() - datetime.timedelta(days=n)).isoformat()


def ask_tree(name):
    """Asks whose order differs under EVERY plausible wrong key, so a sort by the wrong
    field is red rather than lucky:

      * ASK-2  filed 12 days ago, re-ranked TODAY (`moved`), at NEXT, blocks T2 -- first
        by `created`, LAST by `moved`;
      * ASK-5 / ASK-10 filed the same day -- the tie is broken by the id's NUMBER, where a
        string sort puts `ASK-10` first;
      * `ASK-3b` and `TASK-4` are OLDER than all of them and are not asks (the pattern is
        anchored), and a CLOSED `ASK-1` at NEXT is not open.

    Added 2026-09-28 (TK96 fixer; the verifier's W1 / W2 / W3 mutants were GREEN):

      * T3 is a SECOND open dependent of ASK-2, so `blocks` must be a list, not the last
        writer (W3);
      * T8 is CLOSED and still declares `deps: [ASK-2]` (`close` does not refuse that),
        so a `blocks` built from every task rather than the open ones says T8 (W1);
      * ASK-7 sits at HOLD, filed 5 days ago: an open ask at ANY pri is listed and
        counted -- only the nag is pri-gated (W2).
    """
    root = fresh(name)
    os.makedirs(os.path.join(root, 'tasks', 'closed'))
    today = _days_ago(0)
    place(root, 'T1', 'now', title='the now row', pri='NOW')
    place(root, 'T2', 'blocked', title='blocked on the user', deps=['ASK-2'],
          created=today, moved=today)
    place(root, 'T3', 'blocked-too', title='also blocked on the user', deps=['ASK-2'],
          created=today, moved=today)
    place(root, 'T8', 'done', closed_dir=True, title='closed but still naming the ask',
          deps=['ASK-2'], created=_days_ago(20), moved=today, closed=today)
    place(root, 'ASK-7', 'seven', title='ask seven', pri='HOLD', created=_days_ago(5),
          moved=_days_ago(5))
    place(root, 'ASK-2', 'two', title='ask two', pri='NEXT', created=_days_ago(12),
          moved=today)
    place(root, 'ASK-10', 'ten', title='ask ten', created=_days_ago(3), moved=_days_ago(3))
    place(root, 'ASK-5', 'five', title='ask five', created=_days_ago(3),
          moved=_days_ago(3))
    place(root, 'ASK-3b', 'not-an-ask', title='not an ask', created=_days_ago(50),
          moved=_days_ago(50))
    place(root, 'TASK-4', 'not-an-ask', title='not an ask either', created=_days_ago(40),
          moved=_days_ago(40))
    place(root, 'ASK-1', 'answered', closed_dir=True, title='answered', pri='NEXT',
          created=_days_ago(60), moved=today, closed=today)
    return root


def test_asks_lists_open_asks_oldest_first_with_age_and_blockers():
    """The view the row asked for (TK96 step 1). Guarded by two permanent sabotages below
    (`test_sabotage_ask_*`): the sort keyed on `moved`, and the age taken from `moved`."""
    root = ask_tree('asks')
    rc, out, err = run(root, 'asks')
    assert rc == 0, err
    lines = out_lines(out)
    rows = [l for l in lines if re.match(r'ASK-', l)]
    assert [r.split()[0] for r in rows] == ['ASK-2', 'ASK-7', 'ASK-5', 'ASK-10'], (
        'asks are not oldest-first by `created`, id number breaking ties:\n%s'
        % out_text(out))
    assert rows[0].split()[1:4] == ['NEXT', '12', 'days'], rows[0]
    assert rows[1].split()[1:4] == ['HOLD', '5', 'days'], rows[1]
    assert rows[2].split()[1:4] == ['LATER', '3', 'days'], rows[2]
    text = out_text(out)
    # Both OPEN dependents, and not the closed T8 (W1 / W3, 2026-09-28).
    assert [l.strip() for l in lines if 'blocks' in l] == ['blocks T2, T3'], text
    assert 'T8' not in text, text
    assert text.count('raise it with the user') == 1, text
    assert text.count('NEXT: raise it with the user') == 1, text
    assert '4 open ask(s)' in text, text

    rc, data, err = rj(root, 'asks')
    assert rc == 0, err
    assert [(d['id'], d['pri'], d['age_days'], d['blocks']) for d in data] == [
        ('ASK-2', 'NEXT', 12, ['T2', 'T3']), ('ASK-7', 'HOLD', 5, []),
        ('ASK-5', 'LATER', 3, []), ('ASK-10', 'LATER', 3, [])], data


def test_board_prints_one_asks_line_under_ready():
    """TK96 step 2: one line, directly under `ready ...`, naming the count, the OLDEST
    age, and -- when any ask is at NEXT -- that the session owes the user a question."""
    root = ask_tree('asks-board')
    rc, out, err = run(root, 'board')
    assert rc == 0, err
    lines = out_lines(out)
    ready = [i for i, l in enumerate(lines) if l.startswith('ready  ')]
    asks = [i for i, l in enumerate(lines) if l.startswith('asks   ')]
    assert len(ready) == 1 and len(asks) == 1, out_text(out)
    assert asks[0] == ready[0] + 1, 'the asks line is not directly under ready:\n%s' % (
        out_text(out))
    line = lines[asks[0]]
    # 4 open: the HOLD ask counts (W2, 2026-09-28); 1 nagging: it does not nag.
    assert line.startswith('asks   4 open, oldest 12 days, 1 at NEXT or NOW -- raise in '
                           'chat   (python '), line
    assert line.endswith(' asks)'), line

    rc, data, err = rj(root, 'board')
    assert rc == 0, err
    assert data['asks'] == ['ASK-2', 'ASK-7', 'ASK-5', 'ASK-10'], data['asks']
    assert data['asks_next'] == ['ASK-2'], data['asks_next']


def test_an_ask_at_now_nags_like_one_at_next():
    """Decided 2026-09-28 (TK96 fixer): "at NEXT" means at NEXT OR ABOVE
    (`task.py::ASK_NAG_PRIS`, copied as `handoff_lint.py::_ASK_NAG_PRIS`). The nag exists
    so the user is asked, and an ask promoted to NOW is at least as pressing; a promotion
    must never silence it. Board line, `--json` `asks_next`, and the `asks` flag agree."""
    root = fresh('asks-now')
    os.makedirs(os.path.join(root, 'tasks', 'closed'))
    place(root, 'ASK-4', 'four', title='ask four', pri='NOW', created=_days_ago(2),
          moved=_days_ago(2))
    place(root, 'T1', 'later', title='a later row', pri='LATER')
    rc, out, err = run(root, 'board')
    assert rc == 0, err
    asks = [l for l in out_lines(out) if l.startswith('asks   ')]
    assert len(asks) == 1 and asks[0].startswith(
        'asks   1 open, oldest 2 days, 1 at NEXT or NOW -- raise in chat   (python '), asks
    rc, data, err = rj(root, 'board')
    assert rc == 0 and data['asks_next'] == ['ASK-4'], (err, data)
    rc, out, err = run(root, 'asks')
    assert rc == 0, err
    assert out_text(out).count('NOW: raise it with the user') == 1, out_text(out)


def test_asks_line_is_printed_at_zero_too():
    """Decision D4: the line never disappears. A line that vanishes at zero is
    indistinguishable from a board that lost the feature, and a constant line keeps
    BOARD_MAX_LINES a sum of constants. No `at NEXT` clause when nothing is at NEXT."""
    root = good_tree('asks-zero')
    rc, out, err = run(root, 'board')
    assert rc == 0, err
    asks = [l for l in out_lines(out) if l.startswith('asks   ')]
    assert len(asks) == 1 and asks[0].startswith('asks   0 open   (python '), asks
    rc, out, err = run(root, 'asks')
    assert rc == 0, err
    assert '(no open ASK-* rows' in out_text(out), out_text(out)
    rc, data, err = rj(root, 'asks')
    assert rc == 0 and data == [], (err, data)

    # One ask, not at NEXT: count and age, still no `at NEXT` clause.
    place(root, 'ASK-9', 'nine', title='ask nine', created=_days_ago(1), moved=_days_ago(1))
    rc, out, err = run(root, 'board')
    asks = [l for l in out_lines(out) if l.startswith('asks   ')]
    assert asks[0].startswith('asks   1 open, oldest 1 day   (python '), asks


def test_ask_age_is_whole_days_from_created_and_honest_when_malformed():
    today = datetime.date(2026, 9, 27)
    t = TM.Task('x', {'id': 'ASK-1', 'created': '2026-09-15b'}, '', False)
    assert TM.ask_age_days(t, today) == 12
    for bad in ('', '2026-9-15', '2026-02-30', 'yesterday'):
        t = TM.Task('x', {'id': 'ASK-1', 'created': bad}, '', False)
        assert TM.ask_age_days(t, today) is None, bad
    assert [TM.days_text(n) for n in (None, 0, 1, 2)] == [
        '? days', '0 days', '1 day', '2 days']
    assert TM.ASK_ID.match('ASK-12') and not TM.ASK_ID.match('ASK-12b')
    assert not TM.ASK_ID.match('XASK-1') and not TM.ASK_ID.match('ask-1')


def test_sabotage_ask_sort_keyed_on_moved():
    """`open_asks` sorted by `moved` instead of `created` -- the plausible refactor
    ("moved is what the staleness warning reads"). ASK-2 was re-ranked today, so it sinks
    to the bottom and the oldest question stops being first.

    Observed 2026-09-27d::

        AssertionError: asks are not oldest-first by `created`, id number breaking ties:
    """
    message = writepath_sabotage(
        'sab_ask_sort.py',
        "key=lambda t: (t.created or '',", "key=lambda t: (t.moved or '',",
        test_asks_lists_open_asks_oldest_first_with_age_and_blockers)
    assert 'oldest-first' in message, message


def test_sabotage_ask_age_from_moved():
    """`ask_age_days` reading `moved` -- the same plausible confusion one function over.
    A question filed 12 days ago and re-ranked today would report its age as 0.

    Observed 2026-09-27d (the guarding assertion's message is the offending row)::

        AssertionError: ASK-2    NEXT    0 days    ask two
    """
    message = writepath_sabotage(
        'sab_ask_age.py',
        "    created = task.created or ''\n    if not SESSION_KEY.match(created):",
        "    created = task.moved or ''\n    if not SESSION_KEY.match(created):",
        test_asks_lists_open_asks_oldest_first_with_age_and_blockers)
    assert 'NEXT    0 days' in message, message


# --- RETIRED on the record engine's tree (context-engine CE-167, 2026-11-03) -------------
# The engine owns this repo's tasks/ and its records are not task.py's format, so task.py
# refuses a tree with the engine's config (`context.toml`) beside it, before reading anything.
# SABOTAGE (run by the CE-167 import script, restored byte for byte): `refuse_engine_tree`
# made a no-op -> test_an_engine_tree_is_refused_before_anything_is_read red.
def test_an_engine_tree_is_refused_before_anything_is_read():
    root = fresh('engine_tree')
    write(os.path.join(root, 'context.toml'), '[engine]\n')
    before = tree_bytes(root)
    rc, out, err = run(root, 'counts')
    assert rc == 2, (rc, out, err)
    assert 'belongs to the record engine' in err, err
    assert tree_bytes(root) == before


def test_a_tree_without_the_engine_config_is_still_served():
    """The control: the same fixture without `context.toml` is served as before."""
    root = fresh('engine_tree_control')
    rc, out, err = run(root, 'counts')
    assert rc == 0, (rc, out, err)
