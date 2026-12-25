"""TK-344 (2026-12-23): the wheel and the sdist hold the whole library and nothing else.

Until 2026-12-25 this module kept ``src/zanzibar/bitmapengine`` out of both artifacts, as an
unfinished prototype. It ships in 0.1.4, so the rule is now the plain one: what is under
``src/zanzibar`` ships, all of it, and works from the wheel alone; tests, benchmarks (the
prototypes in them included), scripts, proofs and docs do not ship.

Both artifacts are really BUILT here, from a copy of the files a build reads, by calling the
build backend directly: no build isolation, so no network. The copy also holds a small file in
each directory that must stay out, so that leaving them out is seen and not assumed. The
expected contents are derived from ``src/`` on disk, so a new module needs no edit here and a
package that falls out of the build is red.

Sabotage (2026-12-25, pytest's own summary):

* ``exclude = ["zanzibar.bitmapengine", "zanzibar.bitmapengine.*"]`` put back in
  ``pyproject.toml`` -> ``3 failed, 1 passed``: the wheel and the sdist miss the package's files, and
  the wheel alone dies with ``ModuleNotFoundError: No module named 'zanzibar.bitmapengine'``.
* ``prune src/zanzibar/bitmapengine`` put back in ``MANIFEST.in`` -> ``1 failed, 3 passed``, the sdist.
* ``graft tests`` added to ``MANIFEST.in`` -> ``1 failed, 3 passed``, the sdist.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

import zanzibar

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
#: What the build reads besides ``src/``. ``README.md`` is here because setuptools adds one to
#: an sdist on its own.
BUILD_INPUTS = ("pyproject.toml", "MANIFEST.in", "LICENSE", "PYPI_README.md", "README.md",
                "CHANGELOG.md")
#: Directories of the repository that no artifact holds.
STAYS_HOME = ("tests", "formal", "benchmarks", "scripts", "docs", "tasks", "userdocs")

_BUILD = """
import sys
from setuptools import build_meta
out = sys.argv[1]                    # read first: the backend rewrites sys.argv
print("WHEEL=" + build_meta.build_wheel(out))
print("SDIST=" + build_meta.build_sdist(out))
"""


def _package_files() -> set[str]:
    """Every file of the package on disk, as ``zanzibar/...``."""
    files = {p.relative_to(SRC).as_posix() for p in (SRC / "zanzibar").rglob("*")
             if p.is_file() and "__pycache__" not in p.parts}
    assert {"zanzibar/store/bitmap.py", "zanzibar/bitmapengine/storage.py"} <= files
    return files


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> dict[str, Path]:
    tree = tmp_path_factory.mktemp("build")
    out = tmp_path_factory.mktemp("dist")
    for name in BUILD_INPUTS:
        shutil.copy2(ROOT / name, tree / name)
    shutil.copytree(SRC, tree / "src",
                    ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
    for name in STAYS_HOME:
        assert (ROOT / name).is_dir(), name
        (tree / name).mkdir()
        for file in ("__init__.py", "note.md"):
            (tree / name / file).write_text("# not for a release\n", encoding="utf-8")
    r = subprocess.run([sys.executable, "-c", _BUILD, str(out)], cwd=tree,
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, ("the build failed (setuptools>=77 is in requirements.txt)\n"
                               + r.stdout[-2000:] + r.stderr[-4000:])
    names = dict(line.split("=", 1) for line in r.stdout.splitlines()
                 if line.startswith(("WHEEL=", "SDIST=")))
    return {kind: out / name for kind, name in names.items()}


def test_the_wheel_is_the_package(built):
    with zipfile.ZipFile(built["WHEEL"]) as z:
        names = {n for n in z.namelist() if not n.endswith("/")}
    assert {n for n in names if ".dist-info/" not in n} == _package_files()
    assert "zanzibar/py.typed" in names


def test_the_sdist_is_the_package_and_its_build_files(built):
    top = f"zanzibar_index-{zanzibar.__version__}/"
    with tarfile.open(built["SDIST"]) as t:
        names = {m.name.removeprefix(top) for m in t.getmembers() if m.isfile()}
    in_src = {n.removeprefix("src/") for n in names
              if n.startswith("src/") and ".egg-info/" not in n}
    assert in_src == _package_files()
    outside = {n for n in names if not n.startswith("src/")}
    assert outside == {*BUILD_INPUTS, "PKG-INFO", "setup.cfg"}


_USE = """
import importlib, warnings
import zanzibar
for m in MODULES: importlib.import_module(m)
from sqlmodel import SQLModel, Session, create_engine
from zanzibar.store.bitmap import BitmapStore
engine = create_engine("sqlite://")
SQLModel.metadata.create_all(engine)
store = BitmapStore(Session(engine), "s", schema=(
    "type user\\ntype doc\\n  relations\\n    define viewer: [user]\\n"))
store.add_tuple("user:alice", "viewer", "doc:1")
assert store.check("user:alice", "viewer", "doc:1") is True
assert store.check("user:bob", "viewer", "doc:1") is False
print("FROM", zanzibar.__file__)
"""


def test_the_wheel_works_alone(built, tmp_path):
    """Every module imports from the wheel, with nothing of the repository on the path, and the
    bitmap store in it stores and answers."""
    with zipfile.ZipFile(built["WHEEL"]) as z:
        z.extractall(tmp_path / "site")
        modules = sorted(n.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
                         for n in z.namelist() if n.endswith(".py"))
    assert "zanzibar.store.bitmap" in modules
    r = subprocess.run([sys.executable, "-c", _USE.replace("MODULES", repr(modules))],
                       cwd=tmp_path, capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": str(tmp_path / "site")}, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    assert str(tmp_path / "site") in r.stdout, "imported another copy: " + r.stdout


def test_the_user_docs_present_what_ships():
    """The bitmap store has its page, and no page still calls it unreleased."""
    pages = [ROOT / "PYPI_README.md",
             *(p for p in (ROOT / "userdocs").rglob("*.md") if "_build" not in p.parts)]
    assert len(pages) > 20, pages
    texts = {p.relative_to(ROOT).as_posix(): " ".join(p.read_text(encoding="utf-8").split())
             for p in pages}
    assert "BitmapStore" in texts["userdocs/how-to/bitmap-store.md"]
    old = [p for p, text in texts.items() if "not part of a release" in text]
    assert not old, f"user pages call something that ships unreleased: {old}"
