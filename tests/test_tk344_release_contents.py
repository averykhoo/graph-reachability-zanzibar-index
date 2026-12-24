"""TK-344 (2026-12-23): the wheel and the sdist hold the library, and not the prototype.

``src/zanzibar/bitmapengine`` is an unfinished prototype with a declared stale-ALLOW limit. It
stays in the repository and must not reach a user: not in either artifact, not imported by
anything that ships, not named in the user docs. ``pyproject.toml`` (``packages.find`` exclude)
keeps it out of both artifacts and ``MANIFEST.in`` (``prune``) out of the sdist a second time.

Both artifacts are really BUILT here, from a copy of the files a build reads, by calling the
build backend directly: no build isolation, so no network. The expected contents are derived
from ``src/`` on disk, so a new module needs no edit here and a package that falls out of the
build is red.

Sabotage evidence (2026-12-23), each applied alone to the real file and reverted; control
``4 passed``:

    S1 pyproject.toml's ``exclude`` line deleted -> ``2 failed, 2 passed``:
         AssertionError: the prototype is in the wheel
         assert not ['zanzibar/bitmapengine/evaluator.py', 'zanzibar/bitmapengine/models.py',
                     'zanzibar/bitmapengine/storage.py', ...]
         AssertionError: shipped modules name the prototype: ['zanzibar/bitmapengine/__init__.py']
       (the sdist stays clean: MANIFEST.in still prunes it)
    S2 ``exclude`` keeps only ``zanzibar.bitmapengine.*`` (the package itself comes back)
         -> ``2 failed, 2 passed``, the same two messages.
    S3 S1 plus MANIFEST.in's ``prune src/zanzibar/bitmapengine`` deleted -> ``3 failed, 1 passed``:
         AssertionError: the prototype is in the sdist
         assert not ['src/zanzibar/bitmapengine/storage.py', ...]
    S4 ``exclude`` also takes ``zanzibar.s*`` (real packages lost) -> ``3 failed, 1 passed``:
         Extra items in the right set:
    S5 ``from zanzibar.bitmapengine import BitmapEngine`` in setengine/__init__.py
         -> ``1 failed, 3 passed``:
         AssertionError: shipped modules name the prototype: ['zanzibar/setengine/__init__.py']
    S6 "bitmap engine" in the title of userdocs/how-to/index.md -> ``1 failed, 3 passed``:
         AssertionError: user pages mention the unreleased prototype: ['userdocs/how-to/index.md']
    S7 src/zanzibar/py.typed moved away -> ``1 failed, 3 passed``:
         AssertionError: assert 'zanzibar/py.typed' in {'zanzibar/__init__.py', ...}
    INERT, both green (``4 passed``): the MANIFEST.in ``prune`` deleted alone (the exclude already
    covers the sdist; it is a second lock), and ``package-data`` emptied (setuptools 84 ships
    ``py.typed`` without being told).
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
UNRELEASED = "bitmapengine"
#: The front door of the bitmap engine, finished before the rest of it. It ships as a file and
#: cannot be imported without the prototype; nothing that ships imports it or names it. The stage
#: that releases the engine empties this set and lifts the two exclusions.
WAITING = {"zanzibar/store/bitmap.py"}
#: What the build reads besides ``src/``. ``README.md`` is here because setuptools adds one to
#: an sdist on its own.
BUILD_INPUTS = ("pyproject.toml", "MANIFEST.in", "LICENSE", "PYPI_README.md", "README.md",
                "CHANGELOG.md")

_BUILD = """
import sys
from setuptools import build_meta
out = sys.argv[1]                    # read first: the backend rewrites sys.argv
print("WHEEL=" + build_meta.build_wheel(out))
print("SDIST=" + build_meta.build_sdist(out))
"""


def _package_files() -> set[str]:
    """Every file of the package on disk, as ``zanzibar/...``, the prototype left out."""
    files = {p.relative_to(SRC).as_posix() for p in (SRC / "zanzibar").rglob("*")
             if p.is_file() and "__pycache__" not in p.parts}
    released = {f for f in files if not f.startswith(f"zanzibar/{UNRELEASED}/")}
    assert files - released, "the prototype is gone from src/: delete this module's exclusions"
    return released


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> dict[str, Path]:
    tree = tmp_path_factory.mktemp("build")
    out = tmp_path_factory.mktemp("dist")
    for name in BUILD_INPUTS:
        shutil.copy2(ROOT / name, tree / name)
    shutil.copytree(SRC, tree / "src",
                    ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
    r = subprocess.run([sys.executable, "-c", _BUILD, str(out)], cwd=tree,
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, ("the build failed (setuptools>=77 is in requirements.txt)\n"
                               + r.stdout[-2000:] + r.stderr[-4000:])
    names = dict(line.split("=", 1) for line in r.stdout.splitlines()
                 if line.startswith(("WHEEL=", "SDIST=")))
    return {kind: out / name for kind, name in names.items()}


def test_the_wheel_is_the_package_without_the_prototype(built):
    with zipfile.ZipFile(built["WHEEL"]) as z:
        names = {n for n in z.namelist() if not n.endswith("/")}
    package = {n for n in names if ".dist-info/" not in n}
    assert not [n for n in names if UNRELEASED in n], "the prototype is in the wheel"
    assert package == _package_files()
    assert "zanzibar/py.typed" in package


def test_the_sdist_is_the_package_without_the_prototype(built):
    top = f"zanzibar_index-{zanzibar.__version__}/"
    with tarfile.open(built["SDIST"]) as t:
        names = {m.name.removeprefix(top) for m in t.getmembers() if m.isfile()}
        sources = t.extractfile(top + "src/zanzibar_index.egg-info/SOURCES.txt")
        assert sources is not None
        listed = sources.read().decode()
    assert not [n for n in names if UNRELEASED in n], "the prototype is in the sdist"
    assert UNRELEASED not in listed
    in_src = {n.removeprefix("src/") for n in names
              if n.startswith("src/") and ".egg-info/" not in n}
    assert in_src == _package_files()
    outside = {n for n in names if not n.startswith("src/")}
    assert outside == {*BUILD_INPUTS, "PKG-INFO", "setup.cfg"}


def test_what_ships_works_without_the_prototype(built, tmp_path):
    """No shipped module names it but those that wait for it, every other shipped module imports
    from the wheel alone, and one that waits says what is missing."""
    with zipfile.ZipFile(built["WHEEL"]) as z:
        z.extractall(tmp_path / "site")
        naming = [n for n in z.namelist() if n.endswith(".py") and UNRELEASED.encode() in z.read(n)]
        modules = sorted(n.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
                         for n in z.namelist() if n.endswith(".py"))
    assert set(naming) == WAITING, f"shipped modules name the prototype: {naming}"
    waiting = sorted(n.removesuffix(".py").replace("/", ".") for n in WAITING)
    modules = [m for m in modules if m not in waiting]
    code = ("import importlib, importlib.util, sys, zanzibar\n"
            f"for m in {modules!r}: importlib.import_module(m)\n"
            f"for m in {waiting!r}:\n"
            "    assert m not in sys.modules, m\n"
            "    try:\n"
            "        importlib.import_module(m)\n"
            "    except ModuleNotFoundError as e:\n"
            f"        assert e.name == 'zanzibar.{UNRELEASED}', e\n"
            "    else:\n"
            "        raise AssertionError(m + ' imports: take it out of WAITING')\n"
            f"assert importlib.util.find_spec('zanzibar.{UNRELEASED}') is None\n"
            "print('FROM', zanzibar.__file__)\n")
    r = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": str(tmp_path / "site")}, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    assert str(tmp_path / "site") in r.stdout, "imported another copy: " + r.stdout


def test_the_user_docs_do_not_mention_the_prototype():
    pages = [ROOT / "PYPI_README.md",
             *(p for p in (ROOT / "userdocs").rglob("*.md") if "_build" not in p.parts)]
    assert len(pages) > 20, pages
    hits = [str(p.relative_to(ROOT)) for p in pages
            if any(w in p.read_text(encoding="utf-8").lower()
                   for w in (UNRELEASED, "bitmap engine", "zanzibar_bm_"))]
    assert not hits, f"user pages mention the unreleased prototype: {hits}"
    # The refused-shapes page renders every such block under src/zanzibar/.
    blocks = [p.name for p in (SRC / "zanzibar" / UNRELEASED).glob("*.py")
              if "# REFUSED SHAPE" in p.read_text(encoding="utf-8")]
    assert not blocks, f"the docs site would publish refusals of the prototype: {blocks}"
