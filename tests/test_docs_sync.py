"""La documentación sigue al código: lo que se añade sin documentar rompe esta prueba.

No juzga la calidad de los textos; solo vigila que lo nuevo aparezca y que los
contadores no se contradigan entre documentos.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_every_test_file_is_listed_in_testing_md():
    testing = _read(DOCS / "TESTING.md")
    missing = [
        p.name
        for p in sorted((ROOT / "tests").glob("*.py"))
        if p.name != "__init__.py" and p.name not in testing
    ]
    assert not missing, f"Añada a docs/TESTING.md (inventario de tests): {missing}"


def test_every_visualization_and_web_module_is_listed_in_modules_md():
    modules = _read(DOCS / "MODULES.md")
    roots = [ROOT / "src/despiece/visualization", ROOT / "src/despiece/web"]
    missing = sorted(
        {
            p.name
            for base in roots
            for p in base.rglob("*.py")
            if p.name != "__init__.py" and p.name not in modules
        }
    )
    assert not missing, f"Añada a docs/MODULES.md: {missing}"


def test_current_suite_count_is_the_same_in_every_document():
    found: dict[str, int] = {}
    for rel in (
        "README.md",
        "docs/ROADMAP.md",
        "docs/TESTING.md",
        "docs/PHASE_2_DELIVERY.md",
        "docs/DESIGN_SYSTEM.md",
    ):
        text = _read(ROOT / rel)
        match = re.search(r"(?:vigente|posterior)[^\n]*?(\d+) passed", text)
        assert match, f"{rel} no declara el contador vigente de pruebas"
        found[rel] = int(match.group(1))
    assert len(set(found.values())) == 1, f"Contadores distintos entre documentos: {found}"


def test_view_assets_cache_version_matches_design_system():
    html = _read(ROOT / "src/despiece/web/templates/view.html")
    versions = set(re.findall(r"view\.(?:js|css)\?v=(ws\d+)", html))
    assert len(versions) == 1, f"view.js y view.css deben llevar la misma versión: {versions}"
    assert versions.pop() in _read(DOCS / "DESIGN_SYSTEM.md")


def test_every_http_route_is_mentioned_in_api_md():
    app_src = _read(ROOT / "src/despiece/web/app.py")
    api = _read(DOCS / "API.md")
    routes = set(re.findall(r'@app\.(?:get|post|put)\("([^"]+)"', app_src))
    missing = []
    for route in sorted(routes):
        # `{session_id}` y `{id}` son el mismo parámetro en los documentos
        base = re.sub(r"\{[^}]+\}", "", route).rstrip("/")
        if base and base not in api.replace("{session_id}", "").replace("{id}", ""):
            missing.append(route)
    assert not missing, f"Rutas sin documentar en docs/API.md: {missing}"
