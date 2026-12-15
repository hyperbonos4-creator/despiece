# TESTING.md — pruebas, regresiones y certificación

## Cómo ejecutar

```bash
uv sync --group dev
uv run playwright install chromium   # solo primera vez / CI
uv run pytest
uv run pytest -q --tb=short
```

Desde un ZIP desempaquetado: mismo comando en la raíz del proyecto (con `uv` o el venv del entorno).

**Referencia vigente (2026-12-15, procedencia, laboratorio CASA y correcciones de la auditoría):** **395 passed**, 0 omitidas.  
El cierre UX 1d se certificó en **147 passed**. Antes del interior de los bloques la referencia fue **162 passed**. Un entorno sin `xlrd` o sin Chromium no reproduce el 223. Las pruebas de Playwright que cubren las funciones nuevas son: categorías y estados del panel de discrepancias (conflicto, revisar, limpio) y la página `/corte` (sin sesión, sin plan, con plan verificado, JSON alterado). `tests/test_cli_view_approved.py` ejecuta `despiece view` con una cartilla aprobada y sigue el camino completo (view-model, `plan-corte`, `/corte`, cuatro descargas y bloqueo al alterar la cartilla). `tests/test_discrepancies.py` cubre `handle_missing`, incluido el caso sin plano o sin handles. `tests/test_cad_fills_xrefs.py` importa SOLID, HATCH y una xref desde un DXF generado y comprueba el orden de dibujo y que un relleno lejano no mueva el Fit. `tests/test_traceability.py` cubre cada etapa de la traza (también plan alterado y sin selección). Playwright cubre además coordenadas del cursor, zoom por ventana (botón, Mayús y Esc), bloqueo y color de capa, configuraciones guardadas, aviso de xrefs y la cadena de trazabilidad. `tests/test_fit_zones.py` cubre las zonas (agrupación, línea larga que no une zonas, vista inicial, capas apagadas, texto cercano y lejano, view-model). `tests/test_versions.py` cubre el historial por marca (añadida, cambiada, igual, quitada, sesión sin versiones, `/apply` correcto y bloqueado, borrador desde aprobada). Playwright cubre además los modos de encuadre, la cámara que se conserva al seleccionar, «Fit selección» y el historial de versiones.

**Portabilidad de las pruebas CLI.** `tests/test_cli_view_approved.py` ya no lee el id de sesión de la salida de Rich. Con color forzado (CI, `FORCE_COLOR`, un terminal real) Rich mete códigos ANSI dentro de la URL y `session=` deja de aparecer junto al id; el parseo anterior fallaba solo en esos entornos. Ahora el id sale del almacén de sesiones (la carpeta nueva) y una prueba fuerza la consola con color para vigilar el caso.

### Limitaciones de entorno (auditoría)

| Condición | Efecto |
|-----------|--------|
| Python ≠ 3.12 | El proyecto fija `requires-python >=3.12`; 3.13 puede variar |
| Sin `xlrd` | Falla `test_excel_bbs` (`.xls`); `xlrd` está en dependencias de producto |
| Sin Chromium de Playwright | Tests de navegador se **omiten** al fallar el launch |
| Navegación a `127.0.0.1` bloqueada | Playwright falla (no es skip); la geometría puede validarse offline con CSS |

La suite completa reproducible exige: `uv sync --group dev` + Chromium Playwright + red para deps si faltan.

---

## Inventario de tests (actual)

| Archivo | Cubre |
|---------|--------|
| `test_bbs_sdi_regression.py` | 80/4260/5 elementos, shapes, G, pesos archivo |
| `test_bbs_weights.py` | Declarado CAD 22972.50; propagación a Schedule |
| `test_validation.py` | REVIEW_REQUIRED, ack, geom BLOCKED, stale, missing element, qty |
| `test_review_gate.py` | Sin `strict`, JSON tampered, API put/apply, CORRECTED |
| `test_approval_flow_p0.py` | `/apply` WARNING→409; ACK supuestos; contrato JS |
| `test_review.py` | Accept/reject/patch básico |
| `test_safety.py` | needs_review en beam/column/slab |
| `test_beam_interpret.py` / `test_column.py` / `test_slab_foundation.py` | Inteligencia estructural |
| `test_cad_units.py` | Misma geometría en mm, cm, m y pulgadas (tolerancia 1 mm); sin unidades no convierte y exige revisión; `L=` sin unidad no se toma por metros; geometría ambigua sin longitud; un número dentro de la banda 2–15 sigue la unidad del archivo; a 4 m la luz queda candidata y a 6 m no entra; snapshot antiguo con `units_hint`; pista contradictoria; una cartilla aprobada no cambia |
| `test_geometry_association.py` | El radio sigue en 5 m. Línea de otro elemento, dos elementos separados, líder conectado (ignora un señuelo), varias luces sin líder, candidata a 4 m, fuera de radio, trazos coincidentes y solapados, capas y bloques; una cartilla aprobada no cambia |
| `test_annotations.py` | Parser textos. Una sección `250x250 mm` no es una barra; `Ø12` queda `12mm` |
| `test_casa_acceptance.py` | Expediente CASA: sin acero falso, notas M001–M005 unidas al detalle, handles, cartilla Excel/CSV y error 400 si el diámetro no existe |
| `test_detail_association.py` | Dos o más detalles: la nota no cambia de elemento; orden, rotación, hueco vertical, títulos repetidos, nota sin título; la cartilla del detalle queda en borrador y la API no la acepta |
| `test_spatial_association.py` | Asociación en milímetros: nota próxima, nota lejana, misma X, marcos superpuestos, texto rotado, líder, bloque, identificador, mm/cm/m, unidad desconocida y nota fuera del detalle |
| `test_proposal_identity.py` | Dos `C-1` con `proposal-A` y `proposal-B`: aceptar una y rechazar la otra sobrevive al cierre, en CLI, API y estación; `accept-all` no aprueba la incompleta; una sesión vieja sin `proposal_id` no se migra |
| `test_warning_coherence.py` | C-1 avisa solo la altura, V-1 no clasifica M003 por orden y Z-1 no dice que no hay refuerzo cuando reconoce M005 |
| `test_reconciliation_integrity.py` | C-1, V-1 y Z-1 reconocidos y sin longitud no se aprueban aunque otra propuesta tenga cuatro barras válidas. Un diámetro desconocido, un estribo sin cantidad, una corrección de 1,20 m sobre barras de 9,00 m y un cambio de figura no quedan satisfechos. La corrección que coincide con las barras y la exclusión justificada sí cierran, con manifiesto y sello v3. El sello v2 histórico sigue verificando. API, CLI y estación bloquean el sello |
| `audit_paths.py` | Rutas del expediente para las pruebas traídas de la auditoría |
| `test_h1_audit.py` | Identidad duplicada, MTEXT, líder, marcos, avisos C-1/V-1/Z-1, laboratorio de 86 elementos, DXF de 5,80 m, archivo sin unidades, corredor ciego, informe de interpretación, al menos 12 casos de asociación, id de sesión sin recorrido de directorios y ruta `import-bbs` |
| `test_h2h3_audit.py` | Casos A–L de conciliación y sello v2 de un BBS genuino |
| `test_h4_audit.py` | Procedencia y sello: quitar notas, manifiesto ajeno, correcciones incompatibles, suplantar un BBS, exportar con pendientes |
| `test_parsing_audit.py` | El espesor y el índice del elemento no son cantidad de barras. C-101 con 8#5 concilia el longitudinal |
| `test_cli_errores.py` | La CLI no imprime traza: DXF vacío o basura, SDI/CSV/Excel rotos, JSON ilegible, importación de `1001.SDI` hasta el plan, y la figura 51 de la cartilla maestra en `REVIEW_REQUIRED` hasta la resolución |
| `test_cierre_huecos.py` | Quitar o copiar la procedencia no sella una cartilla derivada. La figura 51 no se completa añadiendo tramos, escribiendo la resolución a mano ni copiándola de otra cartilla. Cambiar el peso de origen, el edificio, los handles o las referencias rompe la huella. `import-bbs` de un DWG sin ODA no imprime traza. Cubre función directa, CLI, API, estación y exportación |
| `test_geometria_procedencia.py` | La huella importada y la resolución cubren tramos, orden, ángulos y ganchos. Casos A–K: cambio antes de aprobar, corrección con evidencia, copia entre filas, sello v2/v3 y las reproducciones de `1001.SDI` y `cartilla_maestra.xlsx` |
| `test_cad_import.py` | Snapshot DXF |
| `test_schedule.py` / `test_lengths.py` | Agrupación / longitudes |
| `test_supplier_export.py` | Export genérico |
| `test_web_api.py` | Humo API + apply→export sellado (+ `acknowledge_warnings`) |
| `test_schedule_export_integrity.py` | Excel/JSON generales + digest/sello |
| `test_approval_integrity.py` | Manipulación hashes / ganchos / cruces |
| `test_bar_cad_handles.py` | Preservación handles/xy al agrupar |
| `test_visualization_linking.py` | link_index ≥95%, sync, read-only, view-model |
| `test_viewer_playwright.py` | Ambigüedad, pan/zoom, sticky viewer 390–1440, herramientas CAD (cursor, zoom por ventana, bloqueo/color/configuraciones de capas, aviso de xrefs), modos de encuadre, «Fit selección», cámara conservada al seleccionar, discrepancias, `/corte`, trazabilidad e historial de versiones (incluye los cuatro escenarios del historial —aparece, cambia, igual, desaparece— pintados por el `view.js` real con datos de `mark_history`) |
| `test_camera_extents.py` | Fit: bloque lejano no mueve la planta; solo-bloques conserva el encuadre |
| `test_fit_zones.py` | Zonas por densidad, línea larga que no las une, vista inicial y su nota, capas apagadas, texto cercano/lejano, `view_box` del view-model |
| `test_versions.py` | Historial por marca: añadida/cambiada/igual/quitada, renombrado de marca comercial, marca incorporada o reaparecida, sesión sin versiones, `/apply` correcto y bloqueado, borrador desde aprobada |
| `test_docs_sync.py` | Guardia de documentación: cada test está en este inventario, cada módulo de `visualization/` y `web/` en MODULES.md, cada ruta HTTP en API.md, el contador de pruebas coincide en todos los documentos y la versión `?v=wsN` del visor figura en DESIGN_SYSTEM.md |
| `test_traceability.py` | Las 7 etapas de la traza, plan alterado, sin selección |
| `test_discrepancies.py` | Conflictos vs pendientes de revisión, `handle_missing`, atributo vacío no es conflicto |
| `test_cad_fills_xrefs.py` | SOLID/HATCH/xref desde un DXF generado, orden de dibujo, relleno lejano fuera del Fit |
| `test_cad_render.py` | Círculos, arcos, cotas y bloques; el texto usa la altura del CAD, no 12 unidades |
| `test_cut_plan_svg.py` | Gráfico del plan por sesión: piezas/kerf/remanente, JSON alterado, plan revocado, banner DEMO |
| `test_cli_view_approved.py` | `despiece view` con cartilla aprobada → plan → descargas; borrador fuera de la ranura aprobada; consola con color forzado (el id sale del almacén, no de la salida de Rich) |
| `test_view_model.py` | View-model API, `read_only_guard`, selección, borrador desde aprobada |
| `test_link_index.py` | Índice mark ↔ handle / xy (≥95 % en uk_sample) |
| `test_excel_bbs.py` | Importador Excel BBS: fidelidad geométrica y campos |
| `test_phase2_audit_fixes.py` / `test_phase2_reaudit_fixes.py` / `test_phase2_r8_r9.py` | Regresiones de las auditorías de Fase 2 (H1–H6, R1–R9) |
| `test_phase3_cutting.py` | Plan 1D, HMAC, descargas, estado `approved`, desempate, presupuesto, PDF con caracteres fuera de Latin-1 (no tumba la exportación ni altera el plan ni el JSON) |
| `test_app_playwright.py` | Sticky propuestas/cartilla 390–1440 |
| `test_ux_column_priority.py` | Orden columnas + tokens sticky (sin navegador) |
| `pw_geometry.py` | Helpers anti-solape / scroll / doc width |
| `conftest.py` | HMAC de prueba + fixture `browser_server` |

---

## Regresión oficial (certificación Fase 1)

**Golden:** `examples/real/1001.SDI` + `examples/real/dxf/uk_sample.dxf`

| Check | Esperado |
|-------|----------|
| Marcas / barras / elementos | 80 / 4260 / 5 |
| Calc / archivo | 22964.78 / 22972.5 |
| CAD declared sum | 22972.50 |
| verificar SDI | REVIEW_REQUIRED, file_only |
| verificar DXF+SDI | per_mark PASS, decl total 22972.50 |
| apply_review bypass | imposible |
| hash con hooks/ángulos | mutar gancho ⇒ stale BLOCKED |
| informe inyectado BLOCKED | `mark_schedule_approved` rechaza |
| `require_verification=False` | parámetro eliminado |
| revisor N/A / anonymous / A | `ReviewValidationError` |
| figura 21 solo A+B | `BbsGeometryError` en import |
| ALFA→BETA mismo acero | rechazo (hash + project_name) |
| mutar `BarMark.notes` | stale BLOCKED |
| mutar `verified_at` | integridad del informe falla |
| shape vacío + cut | `BbsGeometryError` (no inventa 00) |
| approved + notes mutadas → export | `ReviewValidationError` (CLI exit 2) |
| approved + otro proveedor | bloqueado |
| draft export | `BORRADOR — NO FABRICAR` + package hash |
| gate antiguo + schedule mutado | export JSON/Excel/CSV bloqueado |
| mutar `reviewed_by` tras approve | export bloqueado |
| `approval_verification_hash` basura | export bloqueado |
| digest `a`×64 (hex válido) | sello HMAC bloquea export |
| revisor + `schedule_content_hash` recalculado | sello bloquea export |
| aprobar sin `DESPIECE_APPROVAL_SECRET` | `ReviewValidationError` |
| Excel/JSON general + digest `a`×64 | bloqueado (mismo control central) |
| Excel/JSON general + revisor falsificado | bloqueado |
| Excel/JSON general sin sello / sin clave | bloqueado |
| borrador Excel/JSON | `BORRADOR — NO FABRICAR` |
| API `/apply` legítimo | `acknowledge_warnings` si hay WARNING → `aprobada_*` + seal |
| API `/apply` sin WARNING ack | HTTP 409 + `requires_acknowledge_warnings` |
| API `/apply` sin secreto | HTTP 400 (`DESPIECE_APPROVAL_SECRET`) |
| accept-all + PUT sin campo ACK | conserva `acknowledge_assumptions` |

Comando manual:
```bash
uv run despiece verificar examples/real/1001.SDI
uv run despiece verificar examples/real/dxf/uk_sample.dxf --sdi examples/real/1001.SDI
```

Exit codes `verificar`: `0` PASS elegible, `2` BLOCKED, `3` REVIEW_REQUIRED.

---

## Criterios de aceptación por fase

### Fase 1 / 1b
- Suite completa verde.
- Matriz PHASE_1_SPEC casos límite cubierta por tests.
- ZIP **sin** `.pyc` / `__pycache__` anidados.

### Fase 2
- Test link_index uk_sample ≥95% marcas linkeadas.
- Test read_only_guard sobre approved.
- E2E selection mark↔entity (puede ser unitario del índice + smoke UI).
- UX 1d: Playwright geométrico app + viewer (sticky + scroll contenedor).
- P0: `test_approval_flow_p0.py` verde.
- Fit: `test_camera_extents.py` (geometría + bloque cercano; dibujo solo de bloques) y `test_fit_zones.py` (zonas, vista inicial, capas visibles).
- Estación de trabajo: `test_discrepancies.py`, `test_traceability.py`, `test_versions.py`, `test_cut_plan_svg.py`, `test_cli_view_approved.py` y los tests de Playwright de herramientas, encuadre, trazabilidad e historial.

### Fase 3
- Rechazo no-approved/stale (`test_phase3_cutting.py`).
- Caso sintético 12 m reproducible (300×2.35 + 180×3.15 + 120×1.80).
- Smoke cartilla UK approved.
- Export `Plan_de_Corte` xlsx/pdf/csv/json; solver exacto y FFD multi-longitud.
- Descarga rechazada si el estado deja de ser `approved` o si el archivo no coincide con su SHA-256.

### Fase 4
- Audit trail redondo import→verify→approve→export.
- Perfil generic idéntico a export actual.
- OpenAPI paths projects documentados.

---

## Añadir corpus real

1. Colocar archivos en `examples/real/<proyecto>/`.  
2. Fijar expected JSON (marcas, barras, pesos, elementos).  
3. Test `test_regression_<proyecto>.py`.  
4. No subir binarios enormes sin `.gitattributes`/LFS si aplica.

---

## Empaquetado limpio

```powershell
powershell -ExecutionPolicy Bypass -File scripts\make_zip.ps1
```

Debe excluir: `.venv`, `.git`, `output`, **todo** `__pycache__`, `*.pyc`, `.pytest_cache`, `dist`, `*.egg-info`.


---

## Línea base del motor protegido

El ZIP no lleva metadatos Git, así que no se puede hacer `git diff` contra una versión anterior. Para que una auditoría pueda comprobar que el solver, el sello HMAC y los exportadores no cambiaron, esta tabla registra el SHA-256 (primeros 16 hex) de cada archivo protegido. El hash se calcula con los fines de línea normalizados a LF (`CRLF → LF`), de modo que da lo mismo en disco y en el ZIP:

```powershell
uv run python -c "import hashlib,pathlib; print(hashlib.sha256(pathlib.Path('src/despiece/optimization/cutting_stock.py').read_bytes().replace(b'\r\n', b'\n')).hexdigest()[:16])"
```

| Archivo (bajo `src/despiece/`) | SHA-256 (16) |
|---|---|
| `export/__init__.py` | `2b364b0f4ea50d8e` |
| `export/excel.py` | `9c40dd879ab2ce76` |
| `export/json_export.py` | `c93ed94119e8f161` |
| `export/supplier.py` | `81fbbe44e02fddb6` |
| `optimization/__init__.py` | `23bb099526435f0b` |
| `optimization/constraints.py` | `68c83372d8391113` |
| `optimization/cutting_stock.py` | `809836f7838d33a7` |
| `optimization/kerf.py` | `ba73ec91cd9764e6` |
| `optimization/plan.py` | `376ee01da25b6466` |
| `optimization/plan_export.py` | `3bf9185b0a49f18c` |
| `optimization/types.py` | `8715573bafd3f8e6` |
| `optimization/validate_input.py` | `38cc27b70ba86efc` |
| `optimization/waste.py` | `9d7ca2a3ed364d17` |
| `validation/approval_seal.py` | `6815e243d82ff145` |
| `validation/artifacts.py` | `470a65e54f98f38f` |

Cualquier diferencia con esta tabla es un cambio en un módulo que no se toca sin pedirlo (ver `AGENTS.md`) y debe explicarse y registrarse aquí. Frente al paquete `despiece_torre_parque_viewfix.zip` (anterior a esta fase), el único archivo protegido que difiere es `optimization/plan_export.py`: el PDF del plan convierte el texto a Latin-1 (`_pdf_text`) y fija el salto de línea de `multi_cell`, para que un carácter fuera de Latin-1 no tumbe la exportación. No cambia ningún número del plan. Lo cubre `test_pdf_survives_characters_outside_latin1_without_touching_the_plan` (nombre de proyecto y marcas con CJK, símbolos y comillas tipográficas; el JSON conserva el texto original).
