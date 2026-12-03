"""The progress log runs on the runner's own python3 with nothing installed, so it imports only the standard library and itself."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2] / "progress_log"
MODULES = sorted(PACKAGE.glob("*.py"), key=lambda path: path.name)


def _imported(tree: ast.AST) -> list[str]:
    modules = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            modules.append(node.module or "")
    return modules


def test_every_module_imports_the_standard_library_or_itself_only():
    allowed = sys.stdlib_module_names | {"progress_log"}
    assert [f"{path.name} imports {name}" for path in MODULES for name in _imported(ast.parse(path.read_text())) if name.split(".")[0] not in allowed] == []


def test_the_package_has_modules_to_check():
    assert len(MODULES) >= 5
