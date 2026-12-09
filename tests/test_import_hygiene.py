"""Import hygiene for the test path.

``pythonpath = ["src", "."]`` puts ``src`` and the repository root ahead of the standard
library for every import the suite makes, and pytest's prepend import mode puts each test
module's basedir there too. A file or package in any of those places that shares a name
with a stdlib module silently wins over it — a root ``json.py`` would make the injection
test assert against a parser that is not the one in production.

It also covers the names the Makefile imports with ``python3 -m`` (``pip``, ``pytest``,
``ruff``, ``coverage``): with the repository root first on ``sys.path``, a root
``ruff.py`` would make ``make lint`` exit 0 without linting anything.

``scan_dirs`` is derived from what pytest actually prepends (the directory of every
``test_*.py`` and ``conftest.py``), not from every file under ``tests/``, so a fixture
directory that never lands on ``sys.path`` is not flagged. The scan set is pinned, and
the derivation is tested against a fake tree, so narrowing it has to be an explicit edit.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Stdlib names, plus the modules the build targets import by name.
WATCHED = set(sys.stdlib_module_names) | {
    "pip", "pytest", "_pytest", "ruff", "coverage", "pytest_cov",
}


def scan_dirs(root: Path) -> list[Path]:
    """Directories pytest puts ahead of the standard library for this tree."""
    dirs = [root, root / "src"]
    tests = root / "tests"
    if tests.is_dir():
        dirs.append(tests)
        for pattern in ("test_*.py", "conftest.py"):
            for path in sorted(tests.rglob(pattern)):
                dirs.append(path.parent)
    seen: set[Path] = set()
    out: list[Path] = []
    for directory in dirs:
        if directory not in seen:
            seen.add(directory)
            out.append(directory)
    return out


SCANNED = scan_dirs(ROOT)


def shadowing(directory: Path) -> list[str]:
    """Module and package names in ``directory`` that would shadow a watched name."""
    if not directory.is_dir():
        return []
    modules = {p.stem for p in directory.glob("*.py")}
    packages = {p.name for p in directory.iterdir() if (p / "__init__.py").is_file()}
    return sorted((modules | packages) & WATCHED)


def test_root_is_the_repository():
    # Pins ROOT, so a moved file cannot make the guard scan the wrong directory.
    assert (ROOT / "pyproject.toml").is_file()
    assert (ROOT / "src" / "aegis").is_dir()


def test_scan_set_is_pinned():
    # Narrowing the scan set has to be an explicit edit that breaks this assertion.
    assert SCANNED == [ROOT, ROOT / "src", ROOT / "tests"]


def test_scan_dirs_follows_pytest_prepend(tmp_path):
    unit = tmp_path / "tests" / "unit"
    fixtures = tmp_path / "tests" / "fixtures"
    unit.mkdir(parents=True)
    fixtures.mkdir()
    (unit / "test_x.py").write_text("")
    (unit / "json.py").write_text("loads = lambda s: {}\n")
    (fixtures / "secrets.py").write_text("")

    dirs = scan_dirs(tmp_path)
    assert unit in dirs          # has a test module, so pytest prepends it
    assert fixtures not in dirs  # a fixture directory never lands on sys.path
    assert shadowing(unit) == ["json"]
    # The fixture's secrets.py is never scanned because fixtures/ is not a sys.path entry;
    # that is what "fixtures not in dirs" buys.


def test_no_module_shadows_a_watched_name():
    for directory in SCANNED:
        assert shadowing(directory) == [], f"{directory} shadows a watched name"


def test_every_python_m_module_in_the_makefile_is_watched():
    # A later `python3 -m black` cannot drift past the guard without an edit here.
    # mcp_server is a package directory in the root, so it is not a shadow risk.
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    named = set(re.findall(r"python3 -m ([A-Za-z_][A-Za-z0-9_]*)", makefile))
    assert named - {"mcp_server"} <= WATCHED, f"unwatched: {sorted(named - WATCHED)}"


def test_shadow_guard_is_falsifiable(tmp_path):
    # Plant every shape the guard must catch: a stdlib module, tool modules, a package.
    (tmp_path / "json.py").write_text("loads = lambda s: {}\n")
    (tmp_path / "ruff.py").write_text("import sys; sys.exit(0)\n")
    (tmp_path / "pip.py").write_text("import sys; sys.exit(0)\n")
    (tmp_path / "secrets").mkdir()
    (tmp_path / "secrets" / "__init__.py").write_text("")
    # And one that must not be flagged, so a guard that flags everything fails too.
    (tmp_path / "notwatched.py").write_text("")
    assert shadowing(tmp_path) == ["json", "pip", "ruff", "secrets"]
