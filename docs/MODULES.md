# MODULES.md — inventario de paquetes y submódulos

Contrato de cada unidad: **función**, **entradas**, **salidas**, **dependencias**, **fase**.

---

## Convención

| Campo | Significado |
|-------|-------------|
| Fase | 1 = implementado; 2–4 = planificado |
| Estado | `done` \| `partial` \| `planned` |

---

## 1. `bbs/` — Motor C: importador de cartillas (Fase 1 · done)

### `bbs/rows.py`
- **Función:** modelo normalizado `BbsRow` (marca, elemento, Ø, qty, cut, shape, A–K, peso, handle, xy, source).
- **Entradas:** datos crudos SDI/CAD.
- **Salidas:** `BbsRow`.
- **Deps:** Pydantic.

### `bbs/sdi.py`
- **Función:** parsear SteelPac/SCORPIO `.SDI` (`MHMEM`, `LDDAT`, peso global `;Weight`).
- **Entradas:** path o texto `.sdi`.
- **Salidas:** `list[BbsRow]` + `file_weight_kg` en `raw`.
- **Deps:** `rows`.

### `bbs/cad_attrs.py`
- **Función:** extraer filas desde INSERT/ATTRIB (`BBS_ROW`); heredar `Element_mark` vacío del grupo.
- **Entradas:** path DXF/DWG o entidades snapshot.
- **Salidas:** `list[BbsRow]` con `weight_cut_kg`, `cad_handle`, `location_xy`.
- **Deps:** `cad.importer._load_document`, `rows`.

### `bbs/convert.py`
- **Función:** rows→`BarInstance`/`Schedule`; merge CAD+SDI; `load_bbs_rows` unificado.
- **Entradas:** `list[BbsRow]` o path (+ `--sdi`).
- **Salidas:** barras, cartilla, totales por elemento, reconciliación de pesos en notes.
- **Deps:** `geometry.figures_factory`, `schedule.builder`, `rows`.

### `bbs/excel_bbs.py`
- **Función:** importador de cartilla (`.xlsx`, `.csv`; `.xls` formulario UK). Busca la hoja con encabezado de BBS y, si hay varias, usa la llamada `Cartilla`. Acepta `Diámetro mm`, `Corte mm` y `A_mm`, y deja el corte en milímetros según esa unidad.
- **Entradas:** path Excel.
- **Salidas:** `list[BbsRow]` con `source=excel`.
- **Deps:** openpyxl, xlrd, `rows`.

### `bbs/schedule_rows.py`
- **Función:** proyecta `Schedule.marks` → `BbsRow` para validación de igual profundidad.
- **Deps:** `rows`, `Schedule`.

### `bbs/__init__.py`
- **Función:** API pública del paquete.

---

## 2. `cad/` — Motor A parcial (Fase 1 · done / Fase 2 amplía)

### `cad/importer.py`
- **Función:** DXF/DWG → `DrawingSnapshot` (capas, textos, cotas, INSERT+attribs, unidades, SOLID/TRACE como `solid`, HATCH aplanado como `hatch` —tope 32 contornos y 600 puntos—, LEADER y xrefs declaradas en `snapshot.xrefs`). Tras leer `$INSUNITS` adjunta `unit_scale` y, si el factor es fiable, `length_mm` / `measurement_mm` / `radius_mm`. No reescribe la magnitud original. Un LEADER guarda la punta en el primer vértice y el aterrizaje en el último. Toda entidad conserva su handle DXF, también las líneas y los textos. Un INSERT guarda, aparte de las primitivas que dibuja el visor, los trazos y textos del bloque (`members`, `block_texts`) para saber si comparten bloque. El líder no se dibuja.
- **Entradas:** path `.dxf`/`.dwg` (ODA opcional).
- **Salidas:** `DrawingSnapshot`.
- **Deps:** ezdxf, `models.drawing`, `cad/units.py`.
- **No hace:** interpretación de refuerzo. No inventa un factor si `$INSUNITS` es 0 o desconocido.

### `cad/units.py`
- **Función:** única conversión de longitudes y distancias CAD a milímetros. Registra unidad original, factor y origen (`$INSUNITS` o `units_hint`).
- **Fiable:** códigos `$INSUNITS` con factor fijo (mm, cm, m, pulgadas, pies y el resto de la tabla INSUNITS) y un `units_hint` que nombra esa misma unidad.
- **No convierte:** archivo sin unidades, unidad desconocida, factor ausente o pista que contradice el registro. En esos casos `factor_to_mm` queda en `None` y `reliable` es falso.
- **Distancias:** la banda de luz (2–15 m) y el radio de búsqueda (5 m, `ASSOCIATION_RADIUS_MM = 5000`) están en milímetros. Ese radio no se acorta: solo decide qué geometría es candidata. El contacto de un líder con el trazo, y la superposición de dos trazos, usan 50 mm (`GEOMETRY_CONTACT_MM`). El aterrizaje del líder junto al texto usa 250 mm. La tolerancia entre longitudes es 1 mm. La ventana de enlace xy se expresa en la unidad del archivo solo cuando el factor es fiable.
- **No hace:** mover las coordenadas del visor (siguen en la unidad del archivo), tratar la proximidad como pertenencia ni aprobar una longitud.

---

## 3. `models/` — dominio (Fase 1 · done; Fase 4 amplía)

### `models/diameters.py`
- Catálogo comercial → mm y `weight_kg_per_m`.
- **Salidas:** `Diameter`, `resolve_diameter`.

### `models/figures.py`
- `FigureCode`, `RebarFigure`, tramos `LEG_LABELS` A–K, `signature()`.

### `models/bar.py`
- `BarInstance`: qty, cut, `original_mark/shape`, `weight_cut_kg`, `cad_handle`, `location_xy`.
- `BarMark`: agrupación + `declared_weight_kg` + peso calculado.
- **Salidas:** `grouping_key`, `to_schedule_dict`.

### `models/schedule.py`
- `Schedule` / `ScheduleRow`.
- Totales: `total_weight_kg` (calc), `total_declared_weight_kg`, `source_file_weight_kg`.
- `weight_reconciliation()`, huellas de aprobación:
  - `approval_content_hash`, `approval_verification_hash`
  - `approval_seal` (HMAC-SHA256). Sin manifiesto sigue `despiece.approval_seal.v2`. Con manifiesto, `despiece.approval_seal.v3`
  - `origin_type` y `provenance`: registro firmado de procedencia, fuera de las notas; la huella ata peso de origen, handles y referencias
  - `geometry_resolutions`: aceptación de la geometría canónica ya escrita, firmada contra la fila y la cartilla de origen
  - `geometry_corrections`: corrección geométrica con responsable, motivo y evidencia. No reescribe `imported_document`
  - `reconciliation_manifest`, `approval_seal_schema`
  - `reviewed_by`, `approved_at`, `approval_engine_version`
- **Estados de cartilla (`status` string):** `draft` \| `reviewed` \| `approved` \| `sent` — **distinto** del estado de verificación.

### `models/drawing.py`
- `DrawingEntity` (kinds incluyen `solid`, `hatch` y `leader`), `DrawingLayer`, `UnitScale`, `DrawingSnapshot` (incluye `xrefs`: `{name, path, inserts, resolved}`; `resolved` es siempre `false`). `unit_scale` puede faltar en un JSON antiguo: la interpretación lo deriva de `units_hint` y no asume metros si la pista es `unitless` o `unknown`.

### `models/proposal.py`
- `ElementProposal`, `InterpretationResult`, `WarningCode`, `needs_review`.
- `InterpretationResult.spec_inventory_hash`: huella del acero reconocido y de las barras ya presentes, congelada al abrir la revisión.

### `models/review.py`
- `ElementDecision`, `ReviewSession`, `validate_decision`, `apply_review`.
- **Sin parámetro `strict`.** CORRECTED exige corrección real; índices inválidos → error.
- `acknowledge_assumptions` no completa longitud, cantidad, geometría ni diámetro.
- `corrections` y `exclusions` documentan el destino de una especificación. `spec_inventory_hash` queda en la sesión.
- **Deps:** proposal, bar, reconciliation.

### `models/reconciliation.py`
- `ReinforcementSpec`, `ReconciliationReport`, `BarAllocation`, `SpecCorrection`, `SpecExclusion`.
- Estados: `MATERIALIZED`, `CORRECTED`, `EXCLUDED`, `UNRESOLVED`.
- Un diámetro vacío o `unknown` no es comodín. Una cantidad ausente, también en un estribo, no se deduce de la separación.
- `SpecCorrection` guarda valor original, valor corregido, unidad, valor normalizado, responsable, motivo, fecha y evidencia. `correction_id` es estable.
- `inventory_hash` cubre la geometría canónica de cada barra (figura, tramos, ángulos y ganchos). `stamp_inventory_hash` la congela al abrir la revisión.

### `models/project.py`  ⚠️ no confundir con Fase 4
- **Hoy:** DTO Pydantic ligero (`name`, drawings, bars, schedules) — contenedor en memoria.
- **No es** el servicio de gestión de proyectos multiusuario.
- **Fase 4** introducirá el **paquete** `projects/` (persistencia, versiones, permisos) que *usará* o *reemplazará* este DTO. Ver PHASE_4_SPEC.

---

## 4. `geometry/` (Fase 1 · done)

### `geometry/figures_factory.py`
- `make_figure` A–K; conserva códigos no estándar (`98`, `9944`); mapea `00`→recta.

### `geometry/lengths.py`
- Longitud desarrollada a partir de figura + diámetro.

---

## 5. `schedule/` (Fase 1 · done)

### `schedule/grouper.py`
- Agrupa por `grouping_key`; preserva `original_mark`; suma `declared_weight_kg`.

### `schedule/builder.py`
- `build_schedule`, carga JSON de barras.

---

## 6. `validation/` — Motor E «Verificar cartilla» (Fase 1 · done)

| Archivo | Códigos típicos | Severidades |
|---------|-----------------|-------------|
| `quantities.py` | `qty.zero_total`, `qty.members_x_each` | PASS/BLOCKED |
| `dimensions.py` | `dim.cut_length`, `dim.negative_legs`, `dim.shaped_without_legs` | PASS/WARNING/BLOCKED |
| `geometry.py` | `geom.figure_compat`, `geom.cut_vs_legs`, `geom.shape51_review` | PASS/WARNING/BLOCKED. La 51 con solo A,B y corte es WARNING, no un bloqueo del archivo |
| `geometry_review.py` | `GEOMETRY_REVIEW_REQUIRED`, `GEOMETRY_CORRECTION_REQUIRED`, `accept_cut_length`, `correct_geometry` | No inventa tramos. La resolución y la corrección usan `canonical_geometry` |
| `origin.py` | `attach_provenance`, `assert_provenance` | HMAC del origen, foto importada y SHA-256 del archivo. No se infiere de las notas |
| `marks.py` | `marks.duplicates`, `marks.missing_element`, `marks.missing_shape` | PASS/WARNING/BLOCKED |
| `weights.py` | `weight.per_mark`, `weight.declared_vs_calculated`, `weight.file_vs_calculated`, `weight.declared_vs_file` | PASS/WARNING/BLOCKED |
| `provenance.py` | `prov.source` | PASS/WARNING |
| `engine.py` | `meta.inventory`, `approval.stale`; `schedule_content_hash`, `mark_schedule_approved` | agrega estado. Antes del HMAC exige conciliación aprobable si la cartilla viene de una interpretación |
| `reconciliation.py` | Exige diámetro conocido, cantidad determinada y asignación exclusiva. Compara la corrección con las barras. Escribe el manifiesto canónico. `UNRESOLVED` impide el sello | gate de fabricación, distinto de verificar pesos y figuras |
| `approval_seal.py` | HMAC-SHA256. v2 se verifica igual. v3 añade la huella del manifiesto: `sign_approval_evidence`, `assert_approval_seal_valid`, **`assert_approved_export_integrity`** | gate de exportación |
| `types.py` | `ValidationProfile`, `VerificationStatus` | umbrales |

**Clave operativa:** env `DESPIECE_APPROVAL_SECRET` (≥16). Obligatoria para aprobar y para exportar `APPROVED`.

Ver matriz completa + sello en **PHASE_1_SPEC.md**.

---

## 7. `intelligence/` — Motor B asistente estructural (Fase 1 · partial)

> **No es importador BBS.** Propone despiece desde anotaciones de texto.

| Archivo | Función |
|---------|---------|
| `annotations.py` | Textos de viga, Ø, estribos, L=/H= y ambos sentidos. Una sección con unidad (`250x250 mm`, `1200x1200x300 mm`) es concreto, no barras. `Ø12` se lee como `12mm`. Una nota `4 barras longitudinales M001 Ø12` conserva cantidad, marca y diámetro |
| `beam.py` | Propuesta de viga (longitudinales + estribos) |
| `column.py` | Propuesta de columna |
| `slab.py` | Losa; `suggest_both_ways` explícito |
| `foundation.py` | Zapata / cimentación |
| `mesh.py` | Utilidad compartida: `mesh_bar_count`, `bars_from_mesh_layer` (malla X/Y) |
| `safety.py` | Reglas `needs_review` / supuestos. `record_warning` guarda código, mensaje, campo, evidencia, condición y estado |
| `association.py` | Une una nota de refuerzo al detalle por líder, bloque, identificador o columna medida en milímetros. La proximidad dentro de 5 m queda pendiente y no asigna |
| `pipeline.py` | `interpret_file` → propuestas → cartilla borrador. La luz geométrica se mide en milímetros y solo con unidad fiable. Dentro de 5 m la geometría es candidata (`proximity_only`): se guarda longitud, distancia, capa y entidad, y no entra en las barras. Se vincula si un LEADER toca ese trazo y aterriza en el texto, o si el texto y un único valor de luz comparten bloque. Dos luces distintas, o un trazo ya vinculado a otro elemento, no se adoptan. La capa (VIGAS, COLUMNAS, ESTRUCTURA, ACERO, 0) solo habilita la candidata; no prueba pertenencia. Cada propuesta recibe `proposal_id`, handles, ubicación y contexto. Una sugerencia (altura, sección, L de arranque) no se guarda como medida ni genera la barra. Si una barra llega a la cartilla con un diámetro desconocido, `ScheduleBuildError` detiene el armado |

**Entradas:** textos CAD / anotaciones.  
**Salidas:** `InterpretationResult` con assumptions/warnings.  
**Límite:** no sustituye cartilla BBS certificada.

---

## 8. `review/` (Fase 1 · done)

### `review/io.py`
- Cargar/guardar interpretación y sesión de revisión JSON.

La lógica de negocio de aprobación está en `models/review.py`.

---

## 9. `export/` (Fase 1 · done / Fase 4 amplía)

Todas las salidas que puedan presentar `APPROVED` llaman a
`assert_approved_export_integrity()` (sello HMAC + hashes). Los borradores
salen como **`BORRADOR — NO FABRICAR`** (`fabrication_allowed=false`).

### `export/excel.py`
- Cartilla ingeniero (peso calc/decl. + meta de aprobación / sello).
- Gate central si `status==approved`.

### `export/json_export.py`
- Serialización cartilla / drawing + `document_status` / `fabrication_allowed`.
- Gate central si `status==approved`.

### `export/supplier.py`  ⚠️ no confundir con Fase 4
- Pedido genérico (cm, CSV, JSON, Excel) — digitación asistida tipo DL-NET.
- `assert_supplier_export_allowed` → mismo control central + reglas de proveedor
  + `export_package_hash`.
- **No es** conector certificado a un proveedor concreto.
- **Fase 4** `suppliers/profiles/*` especializará columnas/figuras/redondeo.

---

## 10. `web/` + `cli.py` (adaptadores · done)

| Unidad | Función |
|--------|---------|
| `cli.py` | Typer: orquesta motores; sin reglas de negocio profundas |
| `web/app.py` | FastAPI + UI Jinja |
| `web/session_store.py` | Sesiones locales en disco (`session.json`: cartilla, aprobada, archivos y `versions` del historial) |
| `web/templates`, `static` | UI revisión (`app.js`) y visor (`view.html`, `view.js`, `view.css`) |

API detallada: **API.md**.

---

## 11. Paquetes planificados

### Fase 2 — `visualization/` (MVP done)
Paquete `visualization/` (Fase 2 MVP):

| Módulo | Rol |
|--------|-----|
| `linking/index.py` + `resolve.py` | `by_mark` / `by_handle`, orphans, handle→xy fallback |
| `selection/sync.py` | Focus único mark/handle (puro) |
| `overlays/highlight.py` | Handles / marcador xy |
| `cad_viewer/renderer.py` | SVG: línea, polilínea, círculo, arco, cota y geometría de bloque (tope 64). TEXT/MTEXT a la altura del CAD. SOLID/HATCH como relleno. Punto a escala del texto si el bloque viene vacío (punteado si es una xref) |
| `cad_viewer/camera.py` | Pan/zoom. `fit_bbox` usa la geometría y bloques, textos y rellenos cercanos (margen 10 %) |
| `cad_viewer/zones.py` | Zonas de encuadre: agrupa la geometría por densidad (rejilla 64 × 64, componentes conexas) y ofrece `build_fit` (todo, capas visibles, zonas, vista inicial). No interpreta plantas: una zona es un conjunto de entidades próximas |
| `versions.py` | Historial de versiones por marca: fotos compactas de la cartilla (`record_version`) y `mark_history`. No está firmado ni sirve para aprobar |
| `schedule_viewer/table.py` | Filas de la cartilla + filtros |
| `schedule_viewer/detail_panel.py` | Detalle de la marca seleccionada (tres pesos, A–K, vínculo) |
| `cad_viewer/layers.py` | Visibilidad y listado de capas (presets y overrides desde el visor) |
| `read_only_guard/policy.py` | Deny mutaciones si `approved`; draft revision |
| `discrepancies.py` | Comparación CAD ↔ cartilla: cantidades, diámetros, handles duplicados y ausentes, elementos, pendientes de revisión. Severidad `conflict` o `review` |
| `session_plan.py` | Lee el plan guardado de la sesión con sello HMAC y SHA-256 (`load_verified_plan`) |
| `cut_plan_svg.py` | Dibuja un plan ya calculado (piezas, kerf, remanente, scrap) |
| `traceability.py` | Cadena de una marca: plano → cartilla → comparación → verificación → revisión → aprobación → plan |
| `api.py` | `build_view_model` |

`compare/revision_diff.py` queda MVP+. Ver **PHASE_2_SPEC.md**.

### Fase 3 — `optimization/` (MVP 1D implementado, no congelado)
Ver **PHASE_3_SPEC.md**: `cutting_stock`, `waste`, `kerf`, `constraints`, `plan_export`, `validate_input`.

### Fase 4 — `projects/`, `suppliers/`, `audit/`, `api/`, `integrations/` (planned)
Ver **PHASE_4_SPEC.md**.

---

## Matriz de dependencia (simplificada)

```
cad ──► bbs.cad_attrs ──► bbs.convert ──► schedule ──► export
sdi ──► bbs.convert ───────────────────────┘
                              │
                              ▼
                         validation
                              │
models.review ◄── intelligence (flujo asistente)
                              │
                         web / cli
```
