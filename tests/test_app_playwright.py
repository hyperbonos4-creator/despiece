"""
Playwright: tablas de revisión (#proposalsTable, #cartillaTable).

Requieren: uv sync --group dev && uv run playwright install chromium
"""

from __future__ import annotations

import pytest

from pw_geometry import (
    assert_container_hscroll,
    assert_desktop_no_mobile_priority_sticky,
    assert_no_sticky_overlap,
    assert_page_no_hscroll,
)


def _seed_review_tables(page) -> None:
    """Filas con las mismas clases que genera app.js (CSS real)."""
    page.evaluate(
        """() => {
          const proposals = Array.from({ length: 12 }, (_, i) => {
            const id = `VIGA-${i + 1}`;
            return `<tr>
              <td class="col-sticky"><strong>${id}</strong></td>
              <td class="col-priority">
                <select class="status-select pending">
                  <option selected>Pendiente</option>
                </select>
              </td>
              <td class="col-priority source">Advertencia de validacion geometria</td>
              <td class="col-secondary">beam</td>
              <td class="col-secondary"><span class="badge medium">medium</span></td>
              <td class="col-secondary">4</td>
              <td class="col-secondary"><span class="badge high">ok</span></td>
            </tr>`;
          }).join("");
          document.getElementById("proposalsBody").innerHTML = proposals;

          const cartilla = Array.from({ length: 24 }, (_, i) => {
            const m = String(i + 1).padStart(2, "0");
            return `<tr>
              <td class="col-sticky">${m}</td>
              <td class="col-priority">12mm</td>
              <td class="col-priority">${i + 1}</td>
              <td class="col-priority">${(1.25 * (i + 1)).toFixed(2)}</td>
              <td class="col-secondary">00</td>
              <td class="col-secondary">1.200</td>
              <td class="col-secondary">E${i + 1}</td>
            </tr>`;
          }).join("");
          document.getElementById("cartillaBody").innerHTML = cartilla;
        }"""
    )


@pytest.mark.parametrize(
    "width,height",
    [(390, 844), (600, 800), (768, 1024), (900, 700), (1100, 800), (1440, 900)],
)
def test_playwright_proposals_cartilla_sticky_geometry(browser_server, width, height):
    """UX 1d: propuestas/cartilla sin solape; scroll en .table-wrap; sin overflow de página."""
    browser = browser_server["browser"]
    base = browser_server["base"]
    page = browser.new_page(viewport={"width": width, "height": height})
    page.goto(f"{base}/", wait_until="networkidle")
    page.wait_for_selector("#proposalsTable")
    _seed_review_tables(page)

    prop_headers = [
        t.strip() for t in page.locator("#proposalsTable thead th").all_text_contents()
    ]
    cart_headers = [
        t.strip() for t in page.locator("#cartillaTable thead th").all_text_contents()
    ]
    assert prop_headers[:3] == ["Elemento", "Estado", "Advertencias"]
    assert cart_headers[:3] == ["Marca", "Ø", "Cant"]

    assert_page_no_hscroll(page)

    if width <= 900:
        prop_m = assert_no_sticky_overlap(page, "#proposalsTable", 3)
        assert [round(m["width"]) for m in prop_m] == [72, 96, 128]

        cart_m = assert_no_sticky_overlap(page, "#cartillaTable", 3)
        assert [round(m["width"]) for m in cart_m] == [72, 96, 128]

        wraps = page.locator(".table-wrap").count()
        assert wraps >= 2
        page.evaluate(
            """() => {
              document.querySelector('#proposalsTable').closest('.table-wrap').id = 'proposalsWrap';
              document.querySelector('#cartillaTable').closest('.table-wrap').id = 'cartillaWrap';
            }"""
        )
        assert_container_hscroll(page, "#proposalsWrap", table_sel="#proposalsTable")
        page.evaluate("() => { document.querySelector('#proposalsWrap').scrollLeft = 0; }")
        assert_container_hscroll(page, "#cartillaWrap", table_sel="#cartillaTable")
        sticky_x = page.locator("#cartillaTable thead th.col-sticky").bounding_box()["x"]
        wrap_x = page.locator("#cartillaWrap").bounding_box()["x"]
        assert abs(sticky_x - wrap_x) <= 2

        for table_id in ("#proposalsTable", "#cartillaTable"):
            for idx in (1, 2, 3):
                box = page.locator(f"{table_id} thead th:nth-child({idx})").bounding_box()
                assert box is not None
                assert box["x"] + box["width"] <= width + 1
    else:
        assert_page_no_hscroll(page)
        for table_id in ("#proposalsTable", "#cartillaTable"):
            assert_desktop_no_mobile_priority_sticky(page, table_id)

    page.close()
