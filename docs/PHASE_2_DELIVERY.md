# PHASE_2_DELIVERY — Fase 2 MVP cerrada

**Referencia aceptada:** ZIP 10 (`despiece` · 2026-12-02) tras auditoría independiente R1–R9.

## Estado definitivo

| Componente | Estado |
|------------|--------|
| Fase 1 | **Cerrada** |
| Fase 2 MVP funcional | **Aceptada / cerrada** |
| Auditoría R1–R9 | **Aceptada** |
| Playwright (Windows) | **3/3 PASSED** (certificado en entorno de desarrollo) |
| Fase 2 administrativa | **Cerrada** (MVP; sin ampliar alcance CAD) |
| Fase 2 UX (Engineering Workstation) | **Cerrada** — UX 1d aceptado; ver [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md) |
| P0 aprobación (warnings/ACK) | **Integrado** — ver [PHASE_1_SPEC.md](PHASE_1_SPEC.md) / [API.md](API.md) |
| Fase 2 MVP+ | Pendiente, **no bloqueante** |
| Fase 3 | **Cerrada en alcance 1.0** — P0 de descargas cerrado; evidencia de laboratorio P15 y limitaciones abiertas en [DESPIECE_1.0_CIERRE.md](DESPIECE_1.0_CIERRE.md) §7 |

## Qué está terminado (MVP + UX)

Abrir DXF/DWG · vincular CAD↔cartilla · selección bidireccional · resaltado · huérfanos · detalle A–K / tres pesos · capas · pan/zoom/Fit · read-only + borrador · integridad de lecturas/descargas · UX 1d (prioridad móvil + scroll) · P0 aprobación.  
Después del cierre del MVP, ya integrado: círculos, arcos, cotas e interior de bloques; SOLID/TRACE y HATCH como relleno; xrefs declaradas (no cargadas); zoom por ventana, coordenadas del cursor, bloqueo/color de capas y configuraciones guardadas en el navegador; encuadre por vista inicial, todo, capas visibles, zonas y selección; panel de discrepancias; gráfico del plan por sesión; trazabilidad de 7 etapas e historial de versiones por marca.  
La suite del cierre UX 1d fue **147 passed**. La suite vigente, con cámara, Fase 3, visor, estación, unidades CAD, asociación geométrica, interpretación de la casa, integridad técnica de la conciliación y procedencia firmada, es **395 passed**.

## Qué no bloquea el MVP (MVP+ / evolución)

1. Renderer CAD más completo. Ya dibuja círculos, arcos, cotas, bloques (tope 64 primitivas) y rellenos planos. Siguen pendientes: cargar xrefs, reproducir patrones de sombreado y superar el tope de primitivas.  
2. `compare/` — diff de revisiones de plano.  
3. Manifiesto firmado externo de artefactos.  
4. Rendimiento en planos grandes. El Fit ya no se deja arrastrar por bloques lejanos (`fit_bbox`, margen 10 %).  
5. Reproducción Playwright en entornos con bloqueo administrativo del navegador.

**No** mezclar el “visor tipo AutoCAD” con el cierre del MVP: ampliaría el alcance a un proyecto aparte.

## Certificación Windows

```
tests/test_viewer_playwright.py + test_app_playwright.py — geometría 390–1440
tests/test_approval_flow_p0.py — warnings/ACK
Suite del cierre UX 1d (Windows) — 147 passed
Suite vigente (2026-12-15) — 395 passed
```

Nota: `pytest` solo hace *skip* si falla el **lanzamiento** de Chromium. Un `ERR_BLOCKED_BY_ADMINISTRATOR` en navegación cuenta como fallo, no como omisión. Entornos sin `xlrd` o sin Chromium de Playwright reportarán fallos/omisiones parciales; ver [TESTING.md](TESTING.md).

## Después del cierre MVP

- **Fit.** `camera.fit_bbox` ignora inserciones aisladas. En TORRE PARQUE el encuadre pasó de ~2,6 millones de unidades a 971 × 711. Pruebas en `tests/test_camera_extents.py`.
- **Fit por zonas.** `cad_viewer/zones.py` agrupa la geometría por densidad y el visor ofrece vista inicial, todo, capas visibles, zonas y selección. Es una ayuda de navegación, no identifica plantas. Pruebas en `tests/test_fit_zones.py`.
- **Historial por marca.** `visualization/versions.py` guarda fotos compactas de la cartilla por sesión (no firmadas) y el inspector las muestra. Pruebas en `tests/test_versions.py`.
- **Piloto TORRE PARQUE.** DWG arquitectónico de 6,4 MB: 16 567 entidades, 182 capas, 0 marcas. Zoom, arrastre, Fit y la capa `A-MUROS` se comprobaron en el visor (puerto 8001). No es un despiece.
- El DWG se lee con ODA File Converter (`ODAFC_PATH` o la instalación de usuario). Si ODA no está, hace falta un DXF.

## Regla de avance

- No convertir el visor en AutoCAD: sin edición, sin cargar xrefs externas, sin patrones de sombreado.  
- Fase 3 está cerrada en el alcance 1.0. La prueba de laboratorio P15 está en el acta, sección 7. Siguen abiertas la figura 00 en un plan aislado y la comprobación del HMAC sin la clave. La validación con una planta real queda fuera de ese cierre.  
- Fase 4 no está iniciada.
