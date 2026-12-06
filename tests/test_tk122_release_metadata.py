"""TK122 (2026-10-07): the release-facing text cannot drift from the code.

* The PyPI README's quickstart is EXECUTED here, with every line commented `# True` /
  `# False` turned into an assertion. A README example nobody runs is the doc-shaped
  version of a test that fails by passing.
* `CHANGELOG.md`'s newest version heading equals `zanzibar.__version__`, which is the
  single source of the package version (`pyproject.toml` reads it dynamically).

Sabotage evidence (2026-10-07, TK122), each applied alone and reverted:

    Q1 flip the README's final `# False` to `# True`   -> 1 failed, 2 passed
    Q2 bump CHANGELOG's newest heading to 0.1.1        -> 1 failed, 2 passed
    Q3 add a static `version = "0.1.0"` to [project]   -> 1 failed, 2 passed

TK123 item 22 (2026-10-15), after retargeting `_EXPECT` to the `print(...)` form:

    Q4 flip the README's `print(...)  # True` to `# False`      -> AssertionError: store.check("user:alice", ...) (red)
    Q5 unwrap both print(...) lines back to bare store.check() -> "the quickstart lost its checked expectations" (red)

Sabotage record (TK-309, 2026-12-07; the quickstart test and the publish-smoke test claim AC-5 of
docs/criteria.md). Mutant: the first `print(store.check("user:alice", "viewer", "doc:d1"))  # True`
line of PYPI_README.md edited to `# False` (anchored byte replace, anchor count asserted 2 before and
the first one flipped; restored from a copy, sha256 d12bf93a26a1... checked equal, `git diff` clean).
Control: `4 passed`. Mutated: `2 failed, 2 passed`, rc 1, the two claiming tests red, `AssertionError:
store.check("user:alice", "viewer", "doc:d1")`; the changelog and pyproject tests stayed green.
"""
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

import zanzibar

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "PYPI_README.md"
CHANGELOG = ROOT / "CHANGELOG.md"
PYPROJECT = ROOT / "pyproject.toml"

# TK123 item 22: the quickstart PRINTS its checks (a pasted script shows output), so a
# checked line is `print(store.check(...))  # True`. A bare `store.check(...)  # True` no
# longer counts, so reverting to the old form drops below the n >= 2 floor (red).
_EXPECT = re.compile(r"^(\s*)print\((store\.check\(.*\))\)\s*#\s*(True|False)\s*$")


def _quickstart() -> str:
    blocks = re.findall(r"```python\n(.*?)```", README.read_text(encoding="utf-8"), re.S)
    assert len(blocks) == 1, f"expected exactly one python block, found {len(blocks)}"
    out, n = [], 0
    for line in blocks[0].splitlines():
        m = _EXPECT.match(line)
        if m:
            indent, expr, want = m.groups()
            line = f"{indent}assert ({expr}) is {want}, {expr!r}"
            n += 1
        out.append(line)
    assert n >= 2, "the quickstart lost its checked expectations"
    return "\n".join(out) + "\nprint('QUICKSTART-OK')\n"


@pytest.mark.criterion("AC-5")
def test_the_pypi_readme_quickstart_runs_and_its_comments_are_true(tmp_path):
    # Its own process and cwd: the example writes perms.db and touches the global
    # SQLModel metadata, neither of which may leak into the tile.
    r = subprocess.run([sys.executable, "-c", _quickstart()], cwd=tmp_path,
                       capture_output=True, text=True, env=os.environ.copy(), timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.strip().endswith("QUICKSTART-OK"), r.stdout


PUBLISH = ROOT / ".github" / "workflows" / "publish.yml"
_SITE_PACKAGES_GUARD = 'assert "site-packages" in zanzibar.__file__, zanzibar.__file__'


def _publish_smoke_script() -> str:
    """The python heredoc of publish.yml's wheel smoke step, minus its site-packages guard.

    TK171 (2026-10-30): the step carried its OWN copy of `_EXPECT`, which TK123 item 22
    retargeted here but not there. The 0.1.0 publish dry run then died at the smoke step
    (`AssertionError: 0`, run 40913645340), after the gate and fuzz had passed.
    """
    text = PUBLISH.read_text(encoding="utf-8")
    m = re.search(r"python - <<'PY'\n(.*?)\n\s*PY\n", text, re.S)
    assert m, "publish.yml lost its smoke-test heredoc"
    lines = m.group(1).splitlines()
    indent = min(len(l) - len(l.lstrip()) for l in lines if l.strip())
    lines = [l[indent:] for l in lines]
    assert lines.count(_SITE_PACKAGES_GUARD) == 1, "smoke step's site-packages guard changed"
    lines.remove(_SITE_PACKAGES_GUARD)
    return "\n".join(lines) + "\n"


@pytest.mark.criterion("AC-5")
def test_the_publish_smoke_step_runs_on_the_current_readme(tmp_path):
    """Run publish.yml's own wheel smoke script against the current PYPI_README.md.

    Sabotage (2026-10-30, TK171): with publish.yml's regex put back to the bare
    `store.check(...)` form that broke the 0.1.0 dry run -> red, `AssertionError: 0`.
    """
    (tmp_path / "PYPI_README.md").write_bytes(README.read_bytes())
    r = subprocess.run([sys.executable, "-c", _publish_smoke_script()], cwd=tmp_path,
                       capture_output=True, text=True, env=os.environ.copy(), timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "wheel smoke test OK: " + zanzibar.__version__ in r.stdout, r.stdout


def test_changelog_newest_version_is_the_package_version():
    versions = re.findall(r"^## \[(\d+\.\d+\.\d+[^\]]*)\]", CHANGELOG.read_text(encoding="utf-8"),
                          re.M)
    assert versions, "no released version heading in CHANGELOG.md"
    assert versions[0] == zanzibar.__version__, (versions[0], zanzibar.__version__)


def test_pyproject_takes_its_version_from_the_package():
    meta = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    assert "version" not in meta["project"], "a second, static copy of the version"
    assert "version" in meta["project"]["dynamic"]
    assert meta["tool"]["setuptools"]["dynamic"]["version"] == {"attr": "zanzibar.__version__"}
