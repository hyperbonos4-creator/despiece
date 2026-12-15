"""
Pruebas de navegador sobre view.js real (Playwright).

Requieren: uv sync --group dev && uv run playwright install chromium
Si Playwright o Chromium no están disponibles, se omiten.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pw_geometry import (
    assert_container_hscroll,
    assert_desktop_no_mobile_priority_sticky,
    assert_no_sticky_overlap,
    assert_page_no_hscroll,
)

ROOT = Path(__file__).resolve().parents[1]


def _default_schedule_rows(n: int = 2) -> list[dict]:
    """Filas de cartilla; n=2 conserva link_id a/b para tests de ambigüedad."""
    if n <= 2:
        return [
            {
                "mark": "01",
                "link_id": "a",
                "diameter": "12",
                "figure": "00",
                "cut_length_m": 1,
                "quantity": 1,
                "total_weight_kg": 1,
                "declared_weight_kg": None,
                "element": "E1",
                "link_status": "ok",
            },
            {
                "mark": "02",
                "link_id": "b",
                "diameter": "12",
                "figure": "00",
                "cut_length_m": 1,
                "quantity": 1,
                "total_weight_kg": 1,
                "declared_weight_kg": None,
                "element": "E2",
                "link_status": "ok",
            },
        ][:n]
    return [
        {
            "mark": f"{i:02d}",
            "link_id": f"lid-{i}",
            "diameter": "12mm",
            "figure": "00",
            "cut_length_m": 1.0,
            "quantity": 1,
            "total_weight_kg": 1.0,
            "declared_weight_kg": None,
            "element": f"E{i}",
            "link_status": "ok",
        }
        for i in range(1, n + 1)
    ]


def _stub_viewer_apis(
    page,
    *,
    ambiguous_first: bool = True,
    rows: int = 2,
    discrepancies=None,
    xrefs=None,
    trace=None,
    fit=None,
    view_box=None,
):
    """Intercepta view-model / selection; sirve el view.js real del servidor."""

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="100%" height="100%">'
        '<g class="modelspace">'
        '<circle class="ent" data-handle="H1" data-layer="0" cx="18" cy="18" r="8" fill="#4a6fa5"/>'
        "</g></svg>"
    )
    table_rows = _default_schedule_rows(rows)

    def view_model(route):
        req = route.request
        url = req.url
        # Tras elegir mark=b explícitamente → inequívoco
        if "mark=b" in url or "mark=a" in url:
            body = {
                "schema_version": 1,
                "schedule": {"project_name": "PW", "marks_count": 2, "status": "draft"},
                "read_only": False,
                "svg": svg,
                "view_box": "0 0 100 100",
                "table": table_rows,
                "orphans": {"schedule": [], "cad": []},
                "layers": [
                    {"name": "0", "on": True, "entity_count": 1},
                    {"name": "A-MUROS", "on": True, "entity_count": 0},
                ],
                "selection": {
                    "link_id": "b" if "mark=b" in url else "a",
                    "mark": "02" if "mark=b" in url else "01",
                    "marks": ["b"] if "mark=b" in url else ["a"],
                    "handle": "H1",
                    "ambiguous": False,
                },
                "highlight": {"handles": ["H1"], "points": [], "ambiguous": False},
                "detail": {
                    "mark": "02" if "mark=b" in url else "01",
                    "link_id": "b" if "mark=b" in url else "a",
                    "diameter": "12",
                    "figure": "00",
                    "cut_length_m": 1,
                    "quantity": 1,
                    "elements": [],
                    "source_refs": [],
                    "link_status": "ok",
                    "dims": {},
                    "weights": {},
                },
            }
        elif "handle=H1" in url and ambiguous_first:
            body = {
                "schema_version": 1,
                "schedule": {"project_name": "PW", "marks_count": len(table_rows), "status": "draft"},  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
                "read_only": False,
                "svg": svg,
                "view_box": "0 0 100 100",
                "table": table_rows,
                "orphans": {"schedule": [], "cad": []},
                "layers": [
                    {"name": "0", "on": True, "entity_count": 1},
                    {"name": "A-MUROS", "on": True, "entity_count": 0},
                ],
                "selection": {
                    "link_id": None,
                    "mark": None,
                    "marks": ["a", "b"],
                    "handle": "H1",
                    "ambiguous": True,
                },
                "highlight": {"handles": ["H1"], "points": [], "ambiguous": True},
                "detail": None,
            }
        else:
            body = {
                "schema_version": 1,
                "schedule": {"project_name": "PW", "marks_count": len(table_rows), "status": "draft"},  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
                "read_only": False,
                "svg": svg,
                "view_box": "0 0 100 100",
                "table": table_rows,
                "orphans": {"schedule": [], "cad": []},
                "layers": [
                    {"name": "0", "on": True, "entity_count": 1},
                    {"name": "A-MUROS", "on": True, "entity_count": 0},
                ],
                "selection": {
                    "link_id": None,
                    "mark": None,
                    "marks": [],
                    "handle": None,
                    "ambiguous": False,
                },
                "highlight": {"handles": [], "points": [], "ambiguous": False},
                "detail": None,
            }
        if discrepancies is not None:
            body["discrepancies"] = discrepancies
        if xrefs is not None:
            body["drawing"] = {"xrefs": xrefs, "units_hint": "m"}
        if fit is not None:
            body.setdefault("drawing", {"units_hint": "m"})["fit"] = fit
        if view_box is not None:
            body["view_box"] = view_box
        if trace is not None and "mark=" in url:
            body["trace"] = trace
        route.fulfill(status=200, content_type="application/json", body=__import__("json").dumps(body))  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra

    def selection(route):
        import json

        payload = route.request.post_data_json or {}
        mark = payload.get("mark")
        handle = payload.get("handle")
        if mark in ("a", "b"):
            body = {
                "schema_version": 1,
                "selection": {
                    "link_id": mark,
                    "mark": "01" if mark == "a" else "02",
                    "marks": [mark],
                    "handle": "H1",
                    "ambiguous": False,
                },
                "highlight": {"handles": ["H1"], "points": [], "ambiguous": False},
                "detail": {
                    "mark": "01" if mark == "a" else "02",
                    "link_id": mark,
                    "diameter": "12",
                    "figure": "00",
                    "cut_length_m": 1,
                    "quantity": 1,
                    "elements": [],
                    "source_refs": [],
                    "link_status": "ok",
                    "dims": {},
                    "weights": {},
                },
                "read_only": False,
            }
        elif handle == "H1":
            body = {
                "schema_version": 1,
                "selection": {
                    "link_id": None,
                    "mark": None,
                    "marks": ["a", "b"],
                    "handle": "H1",
                    "ambiguous": True,
                },
                "highlight": {"handles": ["H1"], "points": [], "ambiguous": True},
                "detail": None,
                "read_only": False,
            }
        else:
            body = {
                "schema_version": 1,
                "selection": {
                    "link_id": None,
                    "mark": None,
                    "marks": [],
                    "handle": handle,
                    "ambiguous": False,
                },
                "highlight": {"handles": [], "points": [], "ambiguous": False},
                "detail": None,
                "read_only": False,
            }
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    page.route("**/api/sessions/*/view-model*", view_model)
    page.route("**/api/sessions/*/selection", selection)


def test_playwright_ambiguity_banner_persists_until_row_chosen(browser_server):
    browser = browser_server["browser"]
    base = browser_server["base"]
    page = browser.new_page()
    _stub_viewer_apis(page)
    page.goto(f"{base}/view?session=pw-ambig", wait_until="networkidle")
    page.wait_for_selector("#schedBody tr")

    # Clic en entidad CAD con handle ambiguo (force: SVG hit-testing)
    page.locator('[data-handle="H1"]').click(force=True)
    banner = page.locator("#ambigBanner")
    banner.wait_for(state="visible", timeout=5000)
    assert "ambigua" in (banner.inner_text() or "").lower()

    # Aún visible tras el refresco SVG (no auto-elige el primer link_id)
    page.wait_for_timeout(300)
    assert banner.is_visible()
    assert page.locator("#schedBody tr.selected").count() == 0

    # Elección explícita en cartilla
    page.click('#schedBody tr[data-link-id="b"]')
    page.wait_for_selector('#schedBody tr[data-link-id="b"].selected', timeout=5000)
    assert page.locator("#ambigBanner").is_hidden()
    page.close()


def test_playwright_discrepancy_categories_open_the_mark(browser_server):
    browser = browser_server["browser"]
    base = browser_server["base"]
    page = browser.new_page()
    _stub_viewer_apis(
        page,
        ambiguous_first=False,
        discrepancies={
            "counts": {
                "unlinked_mark": 0,
                "cad_unassociated": 0,
                "quantity": 1,
                "diameter": 0,
                "duplicate_link": 0,
                "pending_review": 0,
                "element_mismatch": 0,
            },
            "conflicts": 1,
            "to_review": 0,
            "review_note": "Esta sesión no tiene decisiones de revisión por marca.",
            "items": [
                {
                    "code": "quantity",
                    "severity": "conflict",
                    "subject": "02",
                    "detail": "Cartilla 1 barras; el plano dice 9.",
                    "link_id": "b",
                }
            ],
        },
    )
    page.goto(f"{base}/view?session=pw-disc", wait_until="networkidle")
    page.wait_for_selector("#discrepancyPanel")
    panel = page.locator("#discrepancyPanel")
    for heading in (
        "Marcas sin vincular",
        "CAD sin asociar",
        "Cantidades distintas",
        "Diámetros incompatibles",
        "Asociaciones duplicadas",
        "Pendientes de revisión",
        "Elementos que no coinciden",
        "Handles que ya no existen",
    ):
        assert heading.casefold() in (panel.inner_text() or "").casefold()
    assert "el plano dice 9" in (panel.inner_text() or "")
    assert "no tiene decisiones de revisión" in (panel.inner_text() or "")
    assert panel.locator("#discSummary").get_attribute("data-state") == "conflict"
    assert "1 conflictos" in (panel.locator("#discSummary").inner_text() or "").replace("\n", " ")
    assert panel.locator('[data-code="quantity"]').get_attribute("data-state") == "conflict"
    assert panel.locator('[data-code="diameter"]').get_attribute("data-state") == "clear"
    assert panel.locator('[data-code="unlinked_mark"]').get_attribute("data-state") == "clear"
    page.locator('#discrepancyPanel [data-link-id="b"]').click()
    page.wait_for_selector('#schedBody tr[data-link-id="b"].selected', timeout=5000)
    page.close()


def test_playwright_discrepancy_review_items_use_review_state(browser_server):
    browser = browser_server["browser"]
    base = browser_server["base"]
    page = browser.new_page()
    _stub_viewer_apis(
        page,
        ambiguous_first=False,
        discrepancies={
            "counts": {
                "unlinked_mark": 2,
                "cad_unassociated": 0,
                "quantity": 0,
                "diameter": 0,
                "duplicate_link": 0,
                "pending_review": 0,
                "element_mismatch": 0,
            },
            "conflicts": 0,
            "to_review": 2,
            "review_note": "",
            "items": [
                {"code": "unlinked_mark", "severity": "review", "subject": "N1", "detail": "x", "link_id": "a"},  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
                {"code": "unlinked_mark", "severity": "review", "subject": "N2", "detail": "x", "link_id": "b"},  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
            ],
        },
    )
    page.goto(f"{base}/view?session=pw-disc-review", wait_until="networkidle")
    page.wait_for_selector("#discSummary")
    assert page.locator("#discSummary").get_attribute("data-state") == "review"
    assert page.locator('[data-code="unlinked_mark"]').get_attribute("data-state") == "review"
    assert page.locator('[data-code="quantity"]').get_attribute("data-state") == "clear"
    page.close()


def test_playwright_corte_page_shows_only_the_verified_session_plan(
    browser_server, tmp_path, monkeypatch
):
    from pathlib import Path

    from test_cut_plan_svg import _approved

    import despiece.web.app as web_app
    from despiece.web import session_store as session_store_mod
    from despiece.web.session_store import SessionStore

    browser = browser_server["browser"]
    base = browser_server["base"]
    monkeypatch.setattr(session_store_mod, "ROOT", tmp_path)
    store = SessionStore()
    monkeypatch.setattr(web_app, "store", store)

    session = store.create(project_name="Obra PW", source_filename="plano.dxf")
    session.approved_schedule = _approved("Obra PW")
    store.save(session)

    page = browser.new_page()
    page.goto(f"{base}/corte", wait_until="networkidle")
    assert "Falta la sesión" in page.inner_text("body")
    assert page.locator("svg.plan-svg").count() == 0

    page.goto(f"{base}/corte?session={session.id}", wait_until="networkidle")
    assert "no tiene plan de corte" in page.inner_text("body")
    assert page.locator("svg.plan-svg").count() == 0

    import httpx

    created = httpx.post(f"{base}/api/sessions/{session.id}/plan-corte", timeout=30)
    assert created.status_code == 200, created.text
    page.goto(f"{base}/corte?session={session.id}", wait_until="networkidle")
    page.wait_for_selector('svg.plan-svg rect[data-mark="A"]')
    assert "sello y huella verificados" in page.inner_text("body")
    assert page.locator('a#backToView').get_attribute("href") == f"/view?session={session.id}"

    plan_path = Path(store.load(session.id).files["plan_corte_json"])
    original = plan_path.read_bytes()
    plan_path.write_bytes(original.replace(b'"Obra PW"', b'"Obra XX"'))
    page.goto(f"{base}/corte?session={session.id}", wait_until="networkidle")
    assert "integridad no verificada" in page.inner_text("body")
    assert page.locator("svg.plan-svg").count() == 0
    plan_path.write_bytes(original)
    page.close()


def test_playwright_pan_zoom_fit(browser_server):
    browser = browser_server["browser"]
    base = browser_server["base"]
    page = browser.new_page()
    _stub_viewer_apis(page, ambiguous_first=False)
    page.goto(f"{base}/view?session=pw-cam", wait_until="networkidle")
    page.wait_for_selector("#cadCanvas svg")

    vb0 = page.locator("#cadCanvas svg").get_attribute("viewBox")
    assert vb0

    box = page.locator("#cadCanvas").bounding_box()
    assert box
    cx = box["x"] + box["width"] / 2
    cy = box["y"] + box["height"] / 2

    # Zoom con rueda
    page.mouse.move(cx, cy)
    page.mouse.wheel(0, 400)
    page.wait_for_timeout(100)
    vb_zoom = page.locator("#cadCanvas svg").get_attribute("viewBox")
    assert vb_zoom != vb0

    # Pan
    page.mouse.move(cx, cy)
    page.mouse.down()
    page.mouse.move(cx + 40, cy + 20)
    page.mouse.up()
    page.wait_for_timeout(100)
    vb_pan = page.locator("#cadCanvas svg").get_attribute("viewBox")
    assert vb_pan != vb_zoom

    # Fit restaura
    page.click("#btnFit")
    page.wait_for_timeout(100)
    vb_fit = page.locator("#cadCanvas svg").get_attribute("viewBox")
    assert vb_fit == vb0
    page.close()


def _open_tools_page(browser, base, session):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    _stub_viewer_apis(page, ambiguous_first=False)
    page.goto(f"{base}/view?session={session}", wait_until="networkidle")
    page.wait_for_selector("#cadCanvas svg")
    page.wait_for_selector('#layerSelect input[data-layer]')
    return page


def test_playwright_cursor_coordinates_follow_the_drawing(browser_server):
    page = _open_tools_page(browser_server["browser"], browser_server["base"], "pw-coords")
    box = page.locator("#cadCanvas").bounding_box()
    px, py = box["x"] + box["width"] * 0.3, box["y"] + box["height"] * 0.6
    page.mouse.move(px, py)
    page.wait_for_timeout(80)
    text = page.locator("#cursorCoords").inner_text()
    expected = page.evaluate(
        """([x, y]) => {
          const svg = document.querySelector('#cadCanvas svg');
          const pt = svg.createSVGPoint(); pt.x = x; pt.y = y;
          const p = pt.matrixTransform(svg.getScreenCTM().inverse());
          return [p.x, -p.y];
        }""",
        [px, py],
    )
    import re

    nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", text)]
    assert abs(nums[0] - expected[0]) < 0.06 and abs(nums[1] - expected[1]) < 0.06, (text, expected)
    # Y del dibujo crece hacia arriba: el SVG la invierte, el rótulo la devuelve.
    assert (nums[1] > 0) == (expected[1] > 0)
    page.mouse.move(box["x"] - 40, box["y"] - 40)
    page.wait_for_timeout(80)
    assert "—" in page.locator("#cursorCoords").inner_text()
    page.close()


def test_playwright_window_zoom_and_escape(browser_server):
    page = _open_tools_page(browser_server["browser"], browser_server["base"], "pw-window")
    vb0 = page.locator("#cadCanvas svg").get_attribute("viewBox")
    w0 = float(vb0.split()[2])
    box = page.locator("#cadCanvas").bounding_box()

    page.click("#btnWindowZoom")
    assert page.locator("#btnWindowZoom").get_attribute("aria-pressed") == "true"
    page.keyboard.press("Escape")
    assert page.locator("#btnWindowZoom").get_attribute("aria-pressed") == "false"

    page.click("#btnWindowZoom")
    x0, y0 = box["x"] + box["width"] * 0.25, box["y"] + box["height"] * 0.25
    page.mouse.move(x0, y0)
    page.mouse.down()
    page.mouse.move(x0 + box["width"] * 0.2, y0 + box["height"] * 0.2)
    assert page.locator("#zoomRect").is_visible()
    page.mouse.up()
    page.wait_for_timeout(100)
    vb1 = page.locator("#cadCanvas svg").get_attribute("viewBox")
    assert float(vb1.split()[2]) < w0 * 0.5
    assert page.locator("#zoomRect").is_hidden()
    assert page.locator("#btnWindowZoom").get_attribute("aria-pressed") == "false"

    # Un clic sin arrastre no cambia la cámara
    page.click("#btnWindowZoom")
    page.mouse.click(x0, y0)
    assert page.locator("#cadCanvas svg").get_attribute("viewBox") == vb1

    page.click("#btnFit")
    assert page.locator("#cadCanvas svg").get_attribute("viewBox") == vb0

    # Mayús + arrastre hace lo mismo sin activar el botón
    page.keyboard.down("Shift")
    page.mouse.move(x0, y0)
    page.mouse.down()
    page.mouse.move(x0 + box["width"] * 0.2, y0 + box["height"] * 0.2)
    page.mouse.up()
    page.keyboard.up("Shift")
    page.wait_for_timeout(100)
    assert float(page.locator("#cadCanvas svg").get_attribute("viewBox").split()[2]) < w0 * 0.5
    page.close()


def test_playwright_layer_lock_color_and_saved_configs(browser_server):
    page = _open_tools_page(browser_server["browser"], browser_server["base"], "pw-layers")
    page.evaluate("localStorage.clear()")
    page.reload(wait_until="networkidle")
    page.wait_for_selector('#layerSelect input[data-layer]')
    circle = page.locator('#cadCanvas circle[data-handle="H1"]')

    assert circle.evaluate("el => getComputedStyle(el).pointerEvents") != "none"
    page.locator('input[data-lock="0"]').check()
    assert circle.evaluate("el => getComputedStyle(el).pointerEvents") == "none"

    page.locator('input[data-color="0"]').evaluate(
        "el => { el.value = '#ff0000'; el.dispatchEvent(new Event('input', {bubbles: true})); }"
    )
    assert circle.evaluate("el => getComputedStyle(el).stroke") == "rgb(255, 0, 0)"

    page.locator('input[data-layer][value="A-MUROS"]').uncheck()
    page.fill("#layerConfigName", "Solo bloqueado")
    page.click("#btnConfigSave")
    assert "Solo bloqueado" in page.locator("#layerConfigs").inner_text()

    # Cambia el estado y recupera la configuración guardada
    page.locator('input[data-lock="0"]').uncheck()
    page.locator('input[data-layer][value="A-MUROS"]').check()
    page.click("#btnColorsReset")
    assert circle.evaluate("el => getComputedStyle(el).stroke") != "rgb(255, 0, 0)"

    page.reload(wait_until="networkidle")
    page.wait_for_selector('#layerSelect input[data-layer]')
    assert "Solo bloqueado" in page.locator("#layerConfigs").inner_text()
    page.select_option("#layerConfigs", "Solo bloqueado")
    page.click("#btnConfigApply")
    page.wait_for_function(
        "() => !document.querySelector('input[data-layer][value=\"A-MUROS\"]').checked"
    )
    assert page.locator('input[data-lock="0"]').is_checked()
    assert page.locator('input[data-color="0"]').input_value() == "#ff0000"
    assert page.locator('input[data-layer][value="0"]').is_checked()

    page.click("#btnConfigDelete")
    assert "Sin configuraciones" in page.locator("#layerConfigs").inner_text()
    page.close()


def test_playwright_xref_note_declares_unresolved_xrefs(browser_server):
    browser = browser_server["browser"]
    base = browser_server["base"]
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    _stub_viewer_apis(
        page,
        ambiguous_first=False,
        xrefs=[{"name": "PLANTA_EXT", "path": "x.dwg", "inserts": 2, "resolved": False}],
    )
    page.goto(f"{base}/view?session=pw-xref", wait_until="networkidle")
    note = page.locator("#xrefNote")
    note.wait_for(state="visible", timeout=5000)
    assert "PLANTA_EXT" in note.inner_text()
    assert "no se dibujan" in note.inner_text()
    page.close()


def test_playwright_trace_chain_appears_for_the_selected_mark(browser_server):
    browser = browser_server["browser"]
    base = browser_server["base"]
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    _stub_viewer_apis(
        page,
        ambiguous_first=False,
        trace={
            "link_id": "b",
            "mark": "02",
            "complete": False,
            "next": "Aprobación",
            "stages": [
                {"id": "cad", "title": "Plano CAD", "state": "ok",
                 "summary": "1 bloque(s) del plano respaldan la marca.",
                 "facts": [["Handle", "H1"], ["Capa", "BBS"]]},
                {"id": "compare", "title": "Comparación CAD ↔ cartilla", "state": "conflict",
                 "summary": "1 conflicto(s) y 0 punto(s) por revisar.",
                 "facts": [["quantity", "Cartilla 1 barras; el plano dice 9."]]},
                {"id": "approval", "title": "Aprobación", "state": "pending",
                 "summary": "La cartilla aún no está aprobada.", "facts": []},
                {"id": "plan", "title": "Plan de corte", "state": "blocked",
                 "summary": "huella inválida", "facts": []},
            ],
        },
    )
    page.goto(f"{base}/view?session=pw-trace", wait_until="networkidle")
    assert page.locator("#traceBox").count() == 0
    page.click('#schedBody tr[data-link-id="b"]')
    page.wait_for_selector("#traceBox .trace-step", timeout=5000)
    steps = page.locator("#traceBox .trace-step")
    assert steps.count() == 4
    states = [steps.nth(i).get_attribute("data-state") for i in range(4)]
    assert states == ["ok", "conflict", "pending", "blocked"]
    head = page.locator("#traceBox .trace-head")
    assert "Aprobación" in head.inner_text()
    assert head.get_attribute("data-complete") == "0"
    steps.nth(1).locator("summary").click()
    assert "el plano dice 9" in steps.nth(1).inner_text()
    # Etapas sin hechos no ofrecen un «Detalle» vacío
    assert steps.nth(2).locator("details").count() == 0
    page.close()


_FIT = {
    "all": "0 0 200 200",
    "visible": "0 0 200 200",
    "layers_hidden": False,
    "initial": "z1",
    "note": "Vista inicial: Zona 1 · abajo izquierda (90% de la geometría). «Todo el plano» muestra el resto.",  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    "zones": [
        {"id": "z1", "label": "Zona 1 · abajo izquierda", "view_box": "0 0 60 60",
         "entities": 90, "share": 0.9},
        {"id": "z2", "label": "Zona 2 · arriba derecha", "view_box": "150 150 40 40",
         "entities": 10, "share": 0.1},
    ],
}


def _fit_page(browser_server, session):
    page = browser_server["browser"].new_page(viewport={"width": 1440, "height": 900})
    _stub_viewer_apis(page, ambiguous_first=False, fit=_FIT, view_box="0 0 60 60")
    page.goto(f"{browser_server['base']}/view?session={session}", wait_until="networkidle")
    page.wait_for_selector("#fitMode option", state="attached")
    return page


def _viewbox(page):
    return [float(v) for v in page.locator("#cadCanvas svg").get_attribute("viewBox").split()]


def test_playwright_fit_modes_initial_all_and_zones(browser_server):
    page = _fit_page(browser_server, "pw-fit")
    assert _viewbox(page) == [0, 0, 60, 60]
    note = page.locator("#fitNote")
    assert note.is_visible() and "Todo el plano" in note.inner_text()
    labels = page.locator("#fitMode option").all_inner_texts()
    assert labels[0].startswith("Vista inicial") and "Todo el plano" in labels
    assert any("Zona 2" in label for label in labels)
    assert "Capas visibles" not in labels  # ninguna capa apagada

    page.select_option("#fitMode", "all")
    assert _viewbox(page) == [0, 0, 200, 200]
    page.select_option("#fitMode", "zone:z2")
    assert _viewbox(page) == [150, 150, 40, 40]

    # La rueda cambia la cámara; Fit vuelve a la opción elegida.
    page.mouse.move(700, 450)
    page.mouse.wheel(0, -400)
    page.wait_for_timeout(100)
    assert _viewbox(page)[2] < 40
    page.click("#btnFit")
    assert _viewbox(page) == [150, 150, 40, 40]
    page.select_option("#fitMode", "initial")
    assert _viewbox(page) == [0, 0, 60, 60]
    page.close()


def test_playwright_selection_keeps_zoom_and_fit_selection_finds_the_mark(browser_server):
    page = _fit_page(browser_server, "pw-fit-sel")
    assert page.locator("#btnFitSel").is_disabled()

    # Marca visible en la zona inicial: seleccionar no cambia el encuadre.
    page.click('#schedBody tr[data-link-id="b"]')
    page.wait_for_function("() => !document.getElementById('btnFitSel').disabled")
    assert _viewbox(page) == [0, 0, 60, 60]

    # Con la cámara en otra zona, seleccionar acerca a la marca fuera de pantalla.
    page.select_option("#fitMode", "zone:z2")
    assert _viewbox(page) == [150, 150, 40, 40]
    page.click('#schedBody tr[data-link-id="a"]')
    page.wait_for_function("() => document.querySelector('#cadCanvas svg').getAttribute('viewBox') !== '150 150 40 40'")  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    x, y, w, h = _viewbox(page)
    assert x <= 10 and x + w >= 26 and y <= 10 and y + h >= 26  # el círculo H1 (18,18; r=8)

    # «Fit selección» devuelve la marca al centro tras mover la cámara.
    page.select_option("#fitMode", "all")
    page.click("#btnFitSel")
    x, y, w, h = _viewbox(page)
    assert x <= 10 and x + w >= 26 and w < 100
    page.close()


def _trace_with_history(history):
    return {
        "link_id": "b",
        "mark": "02",
        "complete": False,
        "next": "Aprobación",
        "stages": [
            {"id": "approval", "title": "Aprobación", "state": "pending",
             "summary": "La cartilla aún no está aprobada.", "facts": []},
        ],
        "history": history,
    }


def test_playwright_mark_history_lists_versions_and_changes(browser_server):
    page = browser_server["browser"].new_page(viewport={"width": 1440, "height": 900})
    _stub_viewer_apis(
        page,
        ambiguous_first=False,
        trace=_trace_with_history(
            {
                "versions": 3,
                "changed": True,
                "note": "",
                "entries": [
                    {"version": 1, "event": "importada", "label": "Importada",
                     "at": "2026-12-02T10:00:00+00:00", "status": "draft",
                     "change": "added", "diffs": []},
                    {"version": 2, "event": "aprobada", "label": "Aprobada",
                     "at": "2026-12-02T11:00:00+00:00", "status": "approved",
                     "change": "unchanged", "diffs": []},
                    {"version": 3, "event": "borrador_desde_aprobada",
                     "label": "Borrador creado desde la aprobada",
                     "at": "2026-12-02T12:00:00+00:00", "status": "draft",
                     "change": "changed", "diffs": [["quantity", "4", "7"]]},
                ],
            }
        ),
    )
    page.goto(f"{browser_server['base']}/view?session=pw-hist", wait_until="networkidle")
    assert page.locator("#traceHistory").count() == 0
    page.click('#schedBody tr[data-link-id="b"]')
    page.wait_for_selector("#traceHistory .hist-item", timeout=5000)
    box = page.locator("#traceHistory")
    assert box.get_attribute("data-state") == "changed"
    assert "Hubo cambios" in box.inner_text()
    items = page.locator("#traceHistory .hist-item")
    assert [items.nth(i).get_attribute("data-change") for i in range(3)] == [
        "added", "unchanged", "changed",
    ]
    assert "quantity: 4 → 7" in items.nth(2).inner_text()
    assert "2026-12-02 12:00" in items.nth(2).inner_text()
    page.close()


def _real_history(scenario: str) -> dict:
    """Historial calculado por `mark_history` real (no escrito a mano) para cada escenario."""
    from dataclasses import dataclass, field

    from test_cut_plan_svg import _approved

    from despiece.models.schedule import effective_link_id
    from despiece.visualization.versions import mark_history, record_version

    @dataclass
    class _S:
        versions: list = field(default_factory=list)

    schedule = _approved("HistUI")
    key = effective_link_id(schedule.marks[0], 1)
    first = schedule.marks[0]
    session = _S()
    if scenario == "aparece":
        schedule.marks = schedule.marks[1:]
        record_version(session, schedule, "importada")
        schedule.marks = [first, *schedule.marks]
        record_version(session, schedule, "aprobada")
    elif scenario == "cambia":
        record_version(session, schedule, "importada")
        first.quantity += 3
        record_version(session, schedule, "borrador_desde_aprobada")
    elif scenario == "igual":
        record_version(session, schedule, "importada")
        record_version(session, schedule, "aprobada")
    elif scenario == "desaparece":
        record_version(session, schedule, "importada")
        schedule.marks = schedule.marks[1:]
        record_version(session, schedule, "borrador_desde_aprobada")
    else:  # pragma: no cover
        raise ValueError(scenario)
    return mark_history(session.versions, key)


@pytest.mark.parametrize(
    "scenario,state,changes,head",
    [
        ("aparece", "changed", ["added"], "Hubo cambios"),
        ("cambia", "changed", ["added", "changed"], "Hubo cambios"),
        ("igual", "stable", ["added", "unchanged"], "Sin cambios entre versiones"),
        ("desaparece", "changed", ["added", "removed"], "Hubo cambios"),
    ],
)
def test_playwright_mark_history_four_real_scenarios(browser_server, scenario, state, changes, head):  # noqa: E501  # el enunciado no cabe en 100 sin cortar una palabra
    """Los cuatro casos del historial, pintados por el view.js real con datos de `mark_history`."""
    history = _real_history(scenario)
    if scenario == "aparece":
        # la marca no existía en la v1: el historial arranca en la v2, sin inventar una v1
        assert [e["version"] for e in history["entries"]] == [2]
    page = browser_server["browser"].new_page(viewport={"width": 1440, "height": 900})
    _stub_viewer_apis(page, ambiguous_first=False, trace=_trace_with_history(history))
    page.goto(f"{browser_server['base']}/view?session=pw-hist-{scenario}", wait_until="networkidle")
    page.click('#schedBody tr[data-link-id="b"]')
    page.wait_for_selector("#traceHistory .hist-item", timeout=5000)
    box = page.locator("#traceHistory")
    assert box.get_attribute("data-state") == state
    assert head in box.inner_text()
    items = page.locator("#traceHistory .hist-item")
    assert [items.nth(i).get_attribute("data-change") for i in range(items.count())] == changes
    if scenario == "cambia":
        assert "quantity:" in items.nth(1).inner_text()
    page.close()


def test_playwright_mark_history_without_versions_says_so(browser_server):
    page = browser_server["browser"].new_page(viewport={"width": 1440, "height": 900})
    note = "Esta sesión no tiene versiones registradas: se creó antes del registro."
    _stub_viewer_apis(
        page,
        ambiguous_first=False,
        trace=_trace_with_history({"versions": 0, "changed": False, "entries": [], "note": note}),
    )
    page.goto(f"{browser_server['base']}/view?session=pw-hist0", wait_until="networkidle")
    page.click('#schedBody tr[data-link-id="b"]')
    page.wait_for_selector("#traceHistory", timeout=5000)
    box = page.locator("#traceHistory")
    assert box.get_attribute("data-state") == "none"
    assert note in box.inner_text()
    assert page.locator("#traceHistory .hist-item").count() == 0
    page.close()


def test_view_js_source_is_what_playwright_exercises():
    """Garantiza que el contrato UI vive en el view.js servido (no en un duplicado)."""
    js = (ROOT / "src/despiece/web/static/view.js").read_text(encoding="utf-8")
    assert "pendingAmbiguity" in js
    assert "Asociación ambigua" in js
    assert "fitViewBox" in js
    assert "addEventListener(\"wheel\"" in js or "addEventListener('wheel'" in js
    # La simulación duplicada ya no es la fuente de verdad
    sim = ROOT / "tests/js/sim_ambiguity_select.mjs"
    if sim.exists():
        text = sim.read_text(encoding="utf-8")
        assert "DEPRECATED" in text or "view.js real" in text.lower()


@pytest.mark.parametrize(
    "width,height",
    [(390, 844), (600, 800), (768, 1024), (900, 700), (1100, 800), (1440, 900)],
)
def test_playwright_responsive_column_priority(browser_server, width, height):
    """UX 1d: sin solape sticky; scroll horizontal real ≤900; desktop intacto."""
    browser = browser_server["browser"]
    base = browser_server["base"]
    page = browser.new_page(viewport={"width": width, "height": height})
    _stub_viewer_apis(page, ambiguous_first=False, rows=80)
    page.goto(f"{base}/view?session=pw-ux1d", wait_until="networkidle")
    page.wait_for_selector("#schedBody tr")

    headers = [t.strip() for t in page.locator("#schedTable thead th").all_text_contents()]
    assert headers[:3] == ["Marca", "Ø", "Link"]
    assert page.locator("#schedBody tr").count() >= 80

    schedule = page.locator(".schedule-pane").bounding_box()
    table_scroll = page.locator(".table-scroll").bounding_box()
    assert schedule and table_scroll

    assert_page_no_hscroll(page)

    if width <= 900:
        assert schedule["height"] >= 240
        assert table_scroll["height"] >= 180
        assert "is-collapsed" in (page.locator("#detailDrawer").get_attribute("class") or "")
        metrics = assert_no_sticky_overlap(page, "#schedTable", 3)
        assert [round(m["width"]) for m in metrics] == [48, 52, 72]
        for idx in (1, 2, 3):
            box = page.locator(f"#schedTable thead th:nth-child({idx})").bounding_box()
            assert box is not None
            assert box["x"] + box["width"] <= width + 1

        assert_container_hscroll(page, ".table-scroll", table_sel="#schedTable")
        sticky_x = page.locator("#schedTable thead th.col-sticky").bounding_box()["x"]
        wrap_x = page.locator(".table-scroll").bounding_box()["x"]
        assert abs(sticky_x - wrap_x) <= 2
    else:
        cols = page.locator(".view-layout").evaluate(
            "el => getComputedStyle(el).gridTemplateColumns"
        )
        parts = [p for p in cols.strip().split(" ") if p]
        assert len(parts) >= 2, cols
        assert "is-collapsed" not in (page.locator("#detailDrawer").get_attribute("class") or "")
        assert_desktop_no_mobile_priority_sticky(page, "#schedTable")
        assert_page_no_hscroll(page)

    page.close()
