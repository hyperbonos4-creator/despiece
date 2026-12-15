/**
 * DEPRECATED — no ejecutar como fuente de verdad.
 *
 * La ambigüedad del viewer se valida con Playwright sobre view.js real:
 *   tests/test_viewer_playwright.py
 *
 * Este archivo solo documenta el anti-patrón (duplicar lógica de UI).
 */
console.log(
  JSON.stringify({
    deprecated: true,
    use: "tests/test_viewer_playwright.py (view.js real)",
    bannerHidden: false,
    selectedLinkId: null,
    bannerText: "use Playwright",
  })
);
