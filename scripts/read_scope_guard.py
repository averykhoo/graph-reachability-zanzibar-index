"""The read-scope guard (TK-319, 2026-12-11): a test may not read what its tile's key leaves out.

WHY. The pytest tiles are keyed on the CODE scope (`scripts/gate_status.py::_in_scope`,
`t2c`), which leaves out `benchmarks/`, the engine's `context.toml` and `docs/ledger/`, and
every `*.md` outside `CODE_SCOPE_MD_KEEP`. An exclusion fails OPEN: an excluded file can no
longer make a green tile stale, so a test that reads one can go red on an edit the gate calls
COVERED. That happened (2026-09-03c: a test began linting the live `tasks/` board twelve days
after "no test reads markdown" was surveyed), and a literal grep survey cannot see an indirect
read (a module constant, a glob). This guard does not survey: it WATCHES.

HOW. An audit hook (`sys.addaudithook`) is armed for the whole pytest session and attributes
every event to the test (or the collector, for module-level reads at collection) that is
running. While one runs, an `open` of a file the code scope leaves out, or an `os.listdir` /
`os.scandir` of a directory that directly holds such a file, is recorded; at the end of that
test (teardown report) or collector the report is turned FAILED, naming the path, unless
`gate_status.RECORDS_READERS` names the test (by node id without parameters, or by module).
Readers are what the `records` phase re-runs on the ALL scope, so their reads cannot go stale.

The excluded set is computed once per process from `git ls-files --cached --others
--exclude-standard` (exactly what `tree_id` hashes), filtered by `_in_scope(..., SCOPE_CODE)`:
the guard and the key use ONE rule, so they cannot drift.

NOT SEEN (reviewed by hand, the same limits as the engine's context_engine.scope_guard):
a read by a child process (git, a python subprocess: the hook is per process), an existence
check (`Path.exists`, `os.stat` raise no audit event), C extensions that open files without
Python's audit events, and `shutil.copy2` on Windows, which copies through the C-level
CopyFile2 and raises no `open` event (a test that copies an excluded file and reads the copy
is not seen; found by the TK-319 verifier, 2026-12-11, which saw `shutil.copyfile` caught). `ZANZIBAR_SCOPE_GUARD=off` disarms it for one run (the sabotage switch).

Pinned, sabotage included, by `tests/test_read_scope_guard.py`.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts import gate_status  # noqa: E402

ENV = "ZANZIBAR_SCOPE_GUARD"


class _Guard:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.prefix = os.path.normcase(str(root)) + os.sep
        files = gate_status._tree_files(root)   # raises TreeIdError: never guess
        excluded = [os.fsdecode(f).replace("\\", "/") for f in files
                    if not gate_status._in_scope(f, gate_status.SCOPE_CODE)]
        # normcase'd key -> the repo-relative spelling, for the message
        self.excluded = {os.path.normcase(e.replace("/", os.sep)): e for e in excluded}
        self.dirs: dict[str, str] = {}
        self.children: dict[str, list[str]] = {}   # normcase'd dir -> its excluded file names
        for e in excluded:
            parent, _, name = e.rpartition("/")
            key = os.path.normcase(parent.replace("/", os.sep))
            self.dirs[key] = parent or "."
            self.children.setdefault(key, []).append(name)
        self.stack: list[str | None] = []   # None: a collector pytest itself walks
        self.seen: dict[str, set[str]] = {}

    def _rel(self, path) -> str | None:
        try:
            p = os.fsdecode(path)
        except TypeError:
            return None
        p = os.path.normcase(os.path.abspath(p))
        if p == self.prefix[:-1]:
            return ""
        return p[len(self.prefix):] if p.startswith(self.prefix) else None

    def hook(self, event: str, args) -> None:
        if not self.stack or self.stack[-1] is None:
            return
        if event == "open":
            path = args[0]
            if isinstance(path, int):
                return
            rel = self._rel(path)
            if rel is not None and rel in self.excluded:
                self.seen.setdefault(self.stack[-1], set()).add(f"open {self.excluded[rel]}")
        elif event in ("os.listdir", "os.scandir"):
            path = args[0]
            if isinstance(path, int):
                return
            rel = self._rel("." if path is None else path)
            if (rel is not None and rel in self.dirs and not self._by_the_import_system()
                    and not self._by_importlib_metadata()
                    and not self._glob_cannot_yield(self.children[rel])):
                self.seen.setdefault(self.stack[-1], set()).add(
                    f"list {self.dirs[rel]}/ (holds an excluded file)")

    @staticmethod
    def _glob_cannot_yield(names: list[str]) -> bool:
        """The listing is a `glob` / `Path.glob` / `Path.rglob` step whose filter provably drops
        every excluded file in this directory, so its result cannot depend on them.

        Found by the first counted gate run (2026-12-11, tests-tile:3/4): two tests that scan
        the repo with `rglob('*.py')` were failed for listing `docs/`, `tasks/` and the root;
        they read only `.py`, all inside the code scope. The stdlib (`glob._Globber`, Python
        3.13) filters by a compiled regex `match` in the selector closure: `select_wildcard`
        applies it to the entry name and skips files when `dir_only`; `select_recursive_step`
        uses only directories when `dir_only`, else applies `match(entry_path, match_pos)`.
        Anything else (no glob frame, an unknown selector, a `match` of None that keeps every
        entry) counts as a read: the conservative direction.
        """
        frame = sys._getframe(2)            # 0: here, 1: hook, 2: the caller of os.scandir
        while frame is not None and not frame.f_code.co_filename.endswith("glob.py"):
            frame = frame.f_back
        if frame is None:
            return False
        loc = frame.f_locals
        name, match, dir_only = frame.f_code.co_name, loc.get("match"), loc.get("dir_only")
        if dir_only is True and name in ("select_wildcard", "select_recursive_step"):
            return True                     # only directories are kept; files are skipped
        if match is None:
            return False
        if name == "select_wildcard":
            return not any(match(n) for n in names)
        if name == "select_recursive_step" and isinstance(loc.get("path"), str) \
                and isinstance(loc.get("match_pos"), int):
            return not any(match(os.path.join(loc["path"], n), loc["match_pos"]) for n in names)
        return False

    @staticmethod
    def _by_the_import_system() -> bool:
        """The listing came from importlib's path finder (FileFinder fills a cache of each
        directory on sys.path), which resolves module NAMES and reads no excluded content.
        Safe to ignore only because no excluded path is importable: the code scope excludes
        no `.py` (pinned by tests/test_read_scope_guard.py::test_the_guard_and_the_key_use_one_rule).
        That pin is what made benchmarks/ come back into the code scope (2026-12-11)."""
        frame = sys._getframe(2)            # 0: here, 1: hook, 2: the caller of os.listdir
        return frame.f_code.co_filename.startswith("<frozen importlib")

    @staticmethod
    def _by_importlib_metadata() -> bool:
        """The listing is `importlib.metadata.FastPath.children`, which lists every `sys.path`
        directory (the repo root among them) to find `*.dist-info` / `*.egg-info` NAMES, and
        re-lists one whenever its mtime changed (`FastPath.lookup` is cached per mtime).
        TK-337 (2026-12-23): which test made the first such call in a tile depended on the
        partition, so `tests/test_tk185_lint_gate_versions.py` failed with `list ./`. The
        result cannot depend on an excluded file unless one is NAMED like a distribution
        directory, which `tests/test_read_scope_guard.py::test_the_guard_and_the_key_use_one_rule`
        pins. Only the one `children` frame of that module is exempt, not the calling test: a
        test that lists the root itself, or through any other library, is still a read."""
        frame = sys._getframe(2)            # 0: here, 1: hook, 2: the caller of os.listdir
        return (frame.f_code.co_name == "children"
                and frame.f_code.co_filename.replace("\\", "/").endswith("/importlib/metadata/__init__.py"))

    @staticmethod
    def reader(nodeid: str) -> bool:
        base = nodeid.split("[", 1)[0]
        return any(r in (base, base.split("::", 1)[0]) for r in gate_status.RECORDS_READERS)

    def verdict(self, nodeid: str) -> str | None:
        got = self.seen.pop(nodeid, None)
        if not got or self.reader(nodeid):
            return None
        return (
            "READ-SCOPE GUARD (scripts/read_scope_guard.py, TK-319): this test touched a path the\n"
            "pytest tiles' key (t2c) leaves out, so an edit to it would NOT re-run this test and a\n"
            "red would hide behind a COVERED gate:\n"
            + "".join(f"    {g}\n" for g in sorted(got))
            + "Fix one of: stop reading the live file (use tmp_path / git objects); or add the test\n"
              "to scripts/gate_status.py::RECORDS_READERS (the `records` phase re-runs it on every\n"
              "file); or put the path back in the code scope (CODE_SCOPE_MD_KEEP) and redo its survey.")


_GUARD: _Guard | None = None


def _armed() -> bool:
    return os.environ.get(ENV, "").strip().lower() not in ("off", "0", "false")


def pytest_configure(config) -> None:
    global _GUARD
    if not _armed() or _GUARD is not None:
        return
    _GUARD = _Guard(ROOT)
    sys.addaudithook(_GUARD.hook)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item, nextitem):
    if _GUARD is None:
        return (yield)
    _GUARD.stack.append(item.nodeid)
    try:
        return (yield)
    finally:
        _GUARD.stack.pop()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    rep = yield
    if _GUARD is not None and rep.when == "teardown":
        msg = _GUARD.verdict(item.nodeid)
        if msg is not None:
            rep.outcome = "failed"
            rep.longrepr = msg
    return rep


@pytest.hookimpl(wrapper=True)
def pytest_make_collect_report(collector):
    if _GUARD is None:
        return (yield)
    # Only a test MODULE's collection is attributed (its import and module-level reads):
    # directory collectors are pytest walking the tree, which reads nothing's content.
    watched = isinstance(collector, pytest.Module)
    _GUARD.stack.append(collector.nodeid if watched else None)
    try:
        rep = yield
    finally:
        _GUARD.stack.pop()
    msg = _GUARD.verdict(collector.nodeid) if watched else None
    if msg is not None and rep.outcome != "failed":
        rep.outcome = "failed"
        rep.longrepr = msg
    return rep
