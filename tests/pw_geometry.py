"""Helpers geométricos compartidos para Playwright (viewer + app)."""

from __future__ import annotations


def assert_no_sticky_overlap(page, table_sel: str, n: int = 3, tol: float = 1.0):
    """Anchuras reales ≡ left sticky; sin solapamiento entre columnas prioritarias."""
    metrics = page.evaluate(
        """([tableSel, n]) => {
          const ths = [...document.querySelectorAll(tableSel + ' thead th')].slice(0, n);
          return ths.map((th) => {
            const r = th.getBoundingClientRect();
            const cs = getComputedStyle(th);
            return {
              text: th.textContent.trim(),
              width: r.width,
              leftCss: cs.left,
              position: cs.position,
              x: r.x,
              right: r.right,
            };
          });
        }""",
        [table_sel, n],
    )
    assert len(metrics) == n
    for i, m in enumerate(metrics):
        assert m["position"] == "sticky", m
        if i > 0:
            prev = metrics[i - 1]
            assert m["x"] + tol >= prev["right"], (prev, m)
            expected_left = sum(metrics[j]["width"] for j in range(i))
            left_px = float(str(m["leftCss"]).replace("px", "") or 0)
            assert abs(left_px - expected_left) <= tol + 0.5, (left_px, expected_left, m)
    return metrics


def assert_page_no_hscroll(page, *, tol: float = 1.0):
    """El documento/página no tiene scroll horizontal propio."""
    width = page.viewport_size["width"]
    doc = page.evaluate(
        """() => ({
          htmlWidth: document.documentElement.scrollWidth,
          bodyWidth: document.body.scrollWidth,
          viewportWidth: window.innerWidth,
          pageScrollX: window.scrollX,
        })"""
    )
    assert doc["htmlWidth"] <= width + tol, doc
    assert doc["bodyWidth"] <= width + tol, doc
    assert abs(doc["viewportWidth"] - width) <= tol, doc
    assert abs(doc["pageScrollX"]) <= tol, doc
    return doc


def assert_container_hscroll(
    page,
    wrap_sel: str,
    *,
    min_max: int = 80,
    table_sel: str | None = None,
):
    """Scroll horizontal en el contenedor; el documento no se ensancha (antes y después)."""
    assert_page_no_hscroll(page)

    scroll = page.evaluate(
        """(sel) => {
          const el = document.querySelector(sel);
          const max = el.scrollWidth - el.clientWidth;
          return {
            client: el.clientWidth,
            scroll: el.scrollWidth,
            max,
            canScroll: el.scrollWidth > el.clientWidth + 1,
          };
        }""",
        wrap_sel,
    )
    assert scroll["canScroll"], scroll
    assert scroll["max"] >= min_max, scroll
    target = min(120, int(scroll["max"]))
    page.evaluate(
        "([sel, t]) => { document.querySelector(sel).scrollLeft = t; }",
        [wrap_sel, target],
    )
    page.wait_for_timeout(50)
    after = page.evaluate(
        "(sel) => document.querySelector(sel).scrollLeft",
        wrap_sel,
    )
    assert after >= target - 1

    # Tras desplazar la tabla, la página sigue sin scroll-X
    assert_page_no_hscroll(page)

    if table_sel:
        assert_no_sticky_overlap(page, table_sel)

    return scroll


def assert_desktop_no_mobile_priority_sticky(page, table_sel: str):
    """En >900px la 2.ª/3.ª columna no usan left de prioridad móvil."""
    for idx in (2, 3):
        info = page.locator(f"{table_sel} thead th:nth-child({idx})").evaluate(
            """el => {
              const cs = getComputedStyle(el);
              return { position: cs.position, left: cs.left };
            }"""
        )
        if info["position"] == "sticky":
            assert info["left"] in ("auto", "0px"), (table_sel, idx, info)
        else:
            assert info["position"] in ("static", "relative"), (table_sel, idx, info)
