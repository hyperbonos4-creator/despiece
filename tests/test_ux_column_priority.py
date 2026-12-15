"""UX 1d — orden de columnas prioritarias (sin navegador)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src" / "despiece" / "web"


def _thead_labels(html: str, table_id: str) -> list[str]:
    m = re.search(
        rf'id="{re.escape(table_id)}"[\s\S]*?<thead>[\s\S]*?<tr>([\s\S]*?)</tr>',
        html,
    )
    assert m, f"thead de #{table_id} no encontrado"
    return re.findall(r"<th[^>]*>(.*?)</th>", m.group(1))


def test_proposals_priority_column_order():
    html = (WEB / "templates" / "index.html").read_text(encoding="utf-8")
    assert _thead_labels(html, "proposalsTable")[:3] == [
        "Elemento",
        "Estado",
        "Advertencias",
    ]
    js = (WEB / "static" / "app.js").read_text(encoding="utf-8")
    # Orden de celdas en renderProposals: sticky → status → source → secondary…
    block = js[js.index("function renderProposals") : js.index("function renderCartilla")]
    sticky = block.index("col-sticky")
    status = block.index("status-select")
    source = block.index('class="col-priority source"')
    secondary = block.index("col-secondary")
    assert sticky < status < source < secondary


def test_viewer_cartilla_priority_column_order():
    html = (WEB / "templates" / "view.html").read_text(encoding="utf-8")
    assert _thead_labels(html, "schedTable")[:3] == ["Marca", "Ø", "Link"]
    js = (WEB / "static" / "view.js").read_text(encoding="utf-8")
    # Marca sticky, luego Ø y Link priority, luego secondary
    assert js.index("col-sticky") < js.index('class="col-priority"')
    assert "SIN LINK" in js
    assert "linkLabel" in js


def test_mobile_priority_sticky_css():
    tokens = (WEB / "static" / "tokens.css").read_text(encoding="utf-8")
    app = (WEB / "static" / "app.css").read_text(encoding="utf-8")
    view = (WEB / "static" / "view.css").read_text(encoding="utf-8")
    for key in (
        "--sticky-app-1",
        "--sticky-app-2-left",
        "--sticky-app-3-left",
        "--table-app-min",
        "--sticky-view-1",
        "--sticky-view-2-left",
        "--sticky-view-3-left",
        "--table-view-min",
    ):
        assert key in tokens
    # left acumulado = suma de anchos previos (contrato auditor)
    assert "--sticky-app-2-left: 72px" in tokens
    assert "--sticky-app-3-left: 168px" in tokens
    assert "--sticky-view-2-left: 48px" in tokens
    assert "--sticky-view-3-left: 100px" in tokens
    for css in (app, view):
        assert "max-width: 900px" in css
        assert "col-priority:nth-child(2)" in css
        assert "col-priority:nth-child(3)" in css
        assert "position: sticky" in css
        assert "table-layout: fixed" in css
    assert "var(--sticky-app-2-left)" in app
    assert "var(--table-app-min)" in app
    assert "var(--sticky-view-3-left)" in view
    assert "var(--table-view-min)" in view
