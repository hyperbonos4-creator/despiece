# Arquitectura DESPIECE

> Complementos: [MODULES.md](MODULES.md) (cada archivo) · [ROADMAP.md](ROADMAP.md) · specs `PHASE_*_SPEC.md`  
> Aprobaciones (verificar ≠ elegible ≠ approved): [PHASE_1_SPEC §2](PHASE_1_SPEC.md)  
> `models/project.py` ≠ `projects/` y `export/supplier.py` ≠ `suppliers/`: [PHASE_4_SPEC §2](PHASE_4_SPEC.md)

## Principios

1. **No inventar en silencio** — supuestos explícitos + `needs_review`.  
2. **Validación ≠ importación** — `validation/` no interpreta planos.  
3. **BBS ≠ estructural** — cartilla embebida vs. propuesta desde anotaciones.  
4. **Un solo núcleo** — CLI, web, futura desktop/API usan los mismos motores.  
5. **Aprobación humana** — WARNING ≠ APPROVED; cambios post-aprobación invalidan.

## Mapa de paquetes actuales

```
src/despiece/
├── __init__.py                 # versión
├── cli.py                      # Typer: orquestación solamente
├── bbs/                        # Motor C — importador de cartillas
│   ├── rows.py                 # BbsRow
│   ├── sdi.py                  # .SDI SCORPIO
│   ├── cad_attrs.py            # INSERT/ATTRIB BBS
│   └── convert.py              # normalización, merge, schedule_from_rows
├── cad/                        # Motor A (parcial)
│   ├── importer.py             # DrawingSnapshot + unit_scale
│   └── units.py                # longitudes a mm; sin factor si la unidad no es fiable
├── models/
│   ├── diameters.py
│   ├── figures.py              # A–K, FigureCode + códigos libres
│   ├── bar.py                  # BarInstance, BarMark (+ declared_weight)
│   ├── schedule.py             # Schedule, manifiesto de conciliación y huella de aprobación
│   ├── drawing.py
│   ├── proposal.py             # propuestas + warnings
│   ├── identity.py             # proposal_id, ubicación y contexto
│   ├── reconciliation.py       # inventario, asignaciones y geometría de cada especificación
│   ├── review.py               # apply_review por proposal_id, sin bypass
│   └── project.py
├── geometry/
│   ├── figures_factory.py
│   └── lengths.py
├── schedule/
│   ├── grouper.py
│   └── builder.py
├── validation/                 # Motor E — Verificar cartilla
│   ├── types.py
│   ├── engine.py
│   ├── reconciliation.py       # atributos obligatorios, asignación y manifiesto, antes del HMAC
│   ├── approval_seal.py        # v2 se verifica igual; v3 firma el manifiesto
│   ├── origin.py               # procedencia firmada, fuera de las notas
│   ├── geometry_review.py      # figura 51 incompleta: resolución del ingeniero
│   ├── quantities.py
│   ├── dimensions.py
│   ├── geometry.py
│   ├── marks.py
│   ├── weights.py
│   └── provenance.py
├── intelligence/               # Motor B (asistente; no es BBS)
│   ├── annotations.py
│   ├── beam.py | column.py | slab.py | foundation.py | mesh.py
│   ├── safety.py
│   ├── association.py          # líder, bloque, identificador o columna en mm
│   └── pipeline.py             # candidata ≠ vinculada; sección de concreto ≠ barra
├── review/
│   └── io.py
├── export/
│   ├── excel.py
│   ├── json_export.py
│   └── supplier.py
├── visualization/              # Motor G — MVP + estación de trabajo
│   ├── cad_viewer/             # renderer SVG, camera.fit_bbox, zones.py (zonas y encuadres)
│   ├── linking/  selection/  overlays/  schedule_viewer/
│   ├── read_only_guard/
│   ├── discrepancies.py        # CAD ↔ cartilla: conflictos y pendientes de revisión
│   ├── traceability.py         # cadena de 7 etapas por marca (+ history)
│   ├── versions.py             # historial de versiones por marca (no firmado)
│   ├── session_plan.py         # lee el plan de la sesión con HMAC + SHA-256
│   ├── cut_plan_svg.py         # dibuja un plan ya calculado
│   └── api.py                  # build_view_model
├── optimization/               # Motor H — MVP 1D, alcance 1.0 congelado
│   ├── cutting_stock.py        # exact_dp | heuristic_ffd
│   ├── plan.py  plan_export.py  validate_input.py
│   └── waste.py  kerf.py  constraints.py
└── web/
    ├── app.py
    ├── session_store.py
    ├── templates/
    └── static/
```

## Flujos

### A) Cartilla BBS (camino principal de fabricación)

```
.SDI / .DXF / .DWG
    → load_bbs_rows[+merge]
    → schedule_from_rows
    → verify_bbs / despiece verificar
    → (REVIEW_REQUIRED → acknowledge) 
    → revisión ingeniero
    → mark_schedule_approved
    → export Excel / proveedor
```

### B) Interpretación estructural asistida

```
.DXF anotado
    → interpret_file
    → propuestas (assumptions / needs_review)
    → review-init / UI
    → apply_review (acknowledge obligatorio si needs_review)
    → conciliación (toda especificación reconocida: materializada, corregida o excluida)
    → cartilla aprobada solo si no queda ninguna UNRESOLVED
```

### C) Visor y plan de corte

```
DWG/DXF (ODA si es DWG)
    → DrawingSnapshot
    → /view  (encuadre: vista inicial, todo, capas visibles, zonas, selección;
              relleno SOLID/HATCH; xrefs declaradas; coordenadas, zoom por ventana,
              bloqueo/color de capas en el navegador)
    → inspector por marca: traza de 7 etapas + historial de versiones
Cartilla APPROVED + sello v2
    → plan-corte
    → Excel / PDF / CSV / JSON
    → descarga solo si status=approved, HMAC y SHA-256 coinciden
```

Un DWG sin cartilla BBS no alimenta el plan de corte.

`/corte?session=ID` dibuja el `Plan_de_Corte.json` guardado en esa sesión (`session_plan.load_verified_plan`): exige cartilla `approved`, HMAC vigente y SHA-256 del JSON, y no vuelve a ejecutar el optimizador.

### D) Sesión de trabajo y historial

`web/session_store.py` guarda `output/web_sessions/<id>/session.json` con la cartilla, la aprobada, los archivos y `versions`: fotos compactas de la cartilla (`importada`, `aprobada`, `borrador_desde_aprobada`) que alimentan `trace.history`. El historial **no está firmado**: no sustituye al sello HMAC, no se usa para aprobar ni para el plan, y una sesión anterior al registro no lo tiene.

## Datos clave de trazabilidad

| Campo | Dónde | Uso |
|-------|-------|-----|
| `original_mark` | BarInstance | Identidad proveedor |
| `original_shape` | BarInstance | Bend_Type / shape |
| `weight_cut_kg` | BarInstance | Peso declarado fila |
| `declared_weight_kg` | BarMark / Schedule | Suma preservada |
| `source_file_weight_kg` | Schedule | Peso global archivo |
| `cad_handle`, `location_xy` | BarInstance | Fase 2 linking |
| `cad_handles`, `locations_xy` | BarMark | Unión ordenada al agrupar; entra en content_hash |
| `approval_content_hash` | Schedule | Invalidar si muta |
| `approval_verification_hash` | Schedule | Informe usado al aprobar |
| `approval_seal` | Schedule | HMAC-SHA256 del registro de aprobación |
| `spec_inventory_hash` | InterpretationResult, ReviewSession | Inventario de acero congelado al abrir la revisión |
| `despiece.reconciliation.v1` | `Schedule.notes` | Resumen legible del destino de cada especificación |
| `reconciliation_manifest` | Schedule | Manifiesto canónico: estados, asignaciones, correcciones, exclusiones y geometría. Entra en la huella cuando no está vacío |
| `approval_seal_schema` | Schedule | Vacío conserva `despiece.approval_seal.v2`. Con manifiesto, las aprobaciones nuevas usan `despiece.approval_seal.v3` |
| `source` en BbsRow | cad \| sdi \| merged | Procedencia |

**Integridad vs autenticidad:** SHA-256 detecta cambios si se conserva la huella;
`approval_seal` (HMAC con `DESPIECE_APPROVAL_SECRET`) incluye el `status`.
Una cartilla sin manifiesto sigue en `despiece.approval_seal.v2` y se verifica igual que antes.
`origin_type` y `provenance` se asignan al crear la cartilla (`INTERPRETATION_DERIVED` o `IMPORTED_BBS`) y se firman aparte. La huella y la foto `imported_document` usan `canonical_geometry`: figura, tramos, orden, ángulos, ganchos, radio si la figura lo trae, corte, diámetro, cantidad, fila, elementos y traza. No cubren las notas. La foto importada no se reescribe. Una geometría distinta exige `corregir-geometria` (responsable, motivo y evidencia). La resolución de una figura 51 firma la misma geometría canónica, la fila y la cartilla. El SHA-256 del archivo origen queda en el registro cuando el archivo está disponible. Un sello nuevo exige ese registro; quitarlo no autoriza la aprobación ni migra el archivo. El payload v2/v3 no cambia.
Una aprobación con manifiesto usa `despiece.approval_seal.v3`: el registro añade
`reconciliation_manifest_hash` y no altera los bytes del registro v2.
Antes de firmar se reconstruye la conciliación. Un diámetro desconocido, una cantidad
que no se puede calcular, una corrección que no coincide con las barras o un cambio
de geometría dejan la especificación `UNRESOLVED` y no hay sello.
El resumen en `notes` sigue siendo legible; la protección está en el manifiesto.
La descarga de artefactos exige `status=approved` además del sello y del SHA-256 del archivo.
Los sellos emitidos con `despiece.approval_seal.v1` no verifican: hay que re-aprobar.
El sello v2 ata el estado actual, no las transiciones: volver a `approved` sin borrar la evidencia reactiva el HMAC anterior. `create_draft_revision()` sí borra esa evidencia.
Tras comprobar la huella, `FileResponse` lee el path de nuevo; esa ventana queda documentada en PHASE_3_SPEC.
Identidad autenticada / firma asimétrica → Fase 4.

**Exportación:** cualquier salida `APPROVED` (Excel/JSON generales + proveedor) pasa por
`assert_approved_export_integrity`. Borradores → `BORRADOR — NO FABRICAR`.

## Pruebas

```bash
# Requiere DESPIECE_APPROVAL_SECRET (la suite lo inyecta vía tests/conftest.py)
uv run pytest
```

Regresiones críticas:
- `tests/test_bbs_sdi_regression.py`
- `tests/test_bbs_weights.py`
- `tests/test_validation.py`
- `tests/test_review_gate.py`
- `tests/test_approval_integrity.py`
- `tests/test_reconciliation_integrity.py`
- `tests/test_supplier_export.py`
- `tests/test_schedule_export_integrity.py`
- `tests/test_web_api.py` (apply → export sellado)
- `tests/test_cut_plan_svg.py` · `tests/test_cli_view_approved.py` (plan por sesión, integridad)
- `tests/test_discrepancies.py` · `tests/test_traceability.py` · `tests/test_versions.py` · `tests/test_fit_zones.py` (estación de trabajo)

## ZIP de entrega

```powershell
powershell -ExecutionPolicy Bypass -File scripts\make_zip.ps1
```

Genera/reemplaza `Desktop\despiece.zip` (excluye `.venv`, `.git`, `output`).
Entradas con rutas **POSIX** (`/`); sin `.pyc` / `__pycache__`.
