import ast
from pathlib import Path

import pytest
import workstation_audit

PACKAGE = Path(workstation_audit.__file__).parent
MODULES = sorted(PACKAGE.glob("*.py"))


def unparenthesized_excepts(path: Path) -> list[int]:
    """The lines of `except A, B:` handlers, which only Python 3.14 reads; the formatter writes one for a tuple it may unwrap."""
    source = path.read_text()
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.ExceptHandler) and isinstance(node.type, ast.Tuple) and not (ast.get_source_segment(source, node.type) or "").startswith("(")
    ]


def test_the_modules_are_found():
    assert len(MODULES) >= 5


@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.name)
def test_no_module_catches_several_exceptions_without_parentheses(path):
    # The audit runs on the laptop's own Python, which may be older than the repo's.
    assert unparenthesized_excepts(path) == []


def test_the_check_sees_the_form_it_looks_for(tmp_path):
    sample = tmp_path / "sample.py"
    sample.write_text("try:\n    pass\nexcept ValueError, KeyError:\n    pass\ntry:\n    pass\nexcept (ValueError, KeyError):\n    pass\n")
    assert unparenthesized_excepts(sample) == [3]
