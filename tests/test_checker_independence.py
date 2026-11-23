"""What this does: fails the build if any file under src/checker imports the generator, the faults harness or the evaluator.
What it reads: the Python source of every file in src/checker (parsed with ast, never imported).
What it writes: nothing; a failing assert names the file and the import."""
import ast
from pathlib import Path

CHECKER = Path(__file__).resolve().parent.parent / "src" / "checker"
FORBIDDEN = ("factory", "faults", "evaluate")


def imported_modules(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                yield node.module
            elif node.level > 0:  # relative import: `from .. import factory` or `from ..factory import x`
                yield from ([node.module] if node.module and node.level > 1 else [])
                yield from (a.name for a in node.names if node.level > 1)


def test_checker_imports_nothing_from_the_generator_side():
    files = sorted(CHECKER.rglob("*.py"))
    assert files, "no checker files found"
    for f in files:
        for mod in imported_modules(ast.parse(f.read_text(encoding="utf-8"))):
            top = mod.split(".")[0]
            assert top not in FORBIDDEN, f"{f.name} imports {mod}"


def test_checker_files_stay_small_and_explained():
    for f in sorted(CHECKER.rglob("*.py")):
        lines = f.read_text(encoding="utf-8").splitlines()
        assert len(lines) <= 300, f"{f.name} is {len(lines)} lines"
        assert lines[0].startswith('"""What this does'), f"{f.name} lacks the three-line docstring"
