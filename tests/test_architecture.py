"""Architecture fitness test: enforce the layer dependency rule (DESIGN §2).

    api, infrastructure  ->  application  ->  domain        (main.py wires them)

Parses every module under src/waitlist and fails if a layer imports something it must
not. This keeps the boundaries real as the code evolves, not just documented.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PACKAGE_ROOT = Path(__file__).resolve().parents[1] / "src" / "waitlist"
FRAMEWORKS = ("fastapi", "starlette", "pydantic", "uvicorn")

FORBIDDEN: dict[str, tuple[str, ...]] = {
    # Pure rules: no other layer, no frameworks, no concurrency primitives.
    "domain": (
        "waitlist.application",
        "waitlist.infrastructure",
        "waitlist.api",
        "waitlist.main",
        "threading",
        *FRAMEWORKS,
    ),
    # Use cases: domain + ports only; never a concrete adapter or the web framework.
    "application": ("waitlist.infrastructure", "waitlist.api", "waitlist.main", *FRAMEWORKS),
    # Adapters: may use the domain (and ports), never the use cases or the web layer.
    "infrastructure": ("waitlist.application.service", "waitlist.api", "waitlist.main"),
    # HTTP: talks to the application service; must not reach into storage adapters.
    "api": ("waitlist.infrastructure", "waitlist.main"),
}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return names


def _violations(layer: str) -> list[str]:
    found = []
    for path in sorted((PACKAGE_ROOT / layer).rglob("*.py")):
        found.extend(
            f"{path.relative_to(PACKAGE_ROOT)} imports {name}"
            for name in _imports(path)
            for banned in FORBIDDEN[layer]
            if name == banned or name.startswith(banned + ".")
        )
    return found


@pytest.mark.parametrize("layer", ["domain", "application", "infrastructure", "api"])
def test_layer_exists(layer):
    assert (PACKAGE_ROOT / layer / "__init__.py").is_file()


@pytest.mark.parametrize("layer", sorted(FORBIDDEN))
def test_layer_respects_dependency_rule(layer):
    assert _violations(layer) == []


def test_no_relative_imports_hide_dependencies():
    offenders = [
        str(path.relative_to(PACKAGE_ROOT))
        for path in PACKAGE_ROOT.rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.ImportFrom) and node.level > 0
    ]
    assert offenders == []
