# API.md — HTTP API (FastAPI)

Base: `uv run despiece ui` → `http://127.0.0.1:8000`  
OpenAPI interactivo: `/docs` (FastAPI automático).

Todas las rutas de sesión usan el **mismo núcleo** que la CLI (`apply_review`, `verify_*`).

---

## Salud

### `GET /api/health`
**Respuesta 200**
```json
{ "ok": true, "version": "0.1.0" }
```

---

## Sesiones

### `POST /api/sessions`
Multipart: `file` (`.dxf`/`.dwg`), opcional `project_name`.

**Efecto:** crea sesión, interpreta (motor B), genera propuesta + revisión + Excel borrador.

**Errores:** `400` formato o fallo de interpretación. Si una barra no puede armar cartilla, el cuerpo es JSON:

```json
{
  "detail": {
    "code": "INTERPRETATION_REQUIRES_CORRECTION",
    "message": "Diámetro desconocido: '250mm'",
    "element_id": "C-1",
    "source_text": "DETALLE COLUMNA C1 - 250x250 mm",
    "diameter_code": "250mm"
  }
}
```

La estación muestra ese mensaje. No interpreta la página de error como si fuera la sesión.

**Respuesta:** payload de sesión (ver abajo).

### `GET /api/sessions/{session_id}`
**Respuesta 200:** estado actual de la sesión.  
**404:** no existe.

### Payload común de sesión
```json
{
  "id": "...",
  "project_name": "...",
  "source_filename": "...",
  "created_at": "...",
  "proposals": [
    {
      "proposal_id": "proposal-abc123",
      "element_id": "V-101",
      "element_type": "viga",
      "source_handles": ["1A"],
      "location": {"x_mm": 0, "y_mm": 0, "rotation_deg": 0},
      "source_context": {"drawing": "plano.dxf", "layer": "D-TEXTO", "block": "", "unit": "mm", "detail": "V-101"},
      "confidence": "medium",
      "source_text": "...",
      "needs_review": true,
      "assumptions": ["..."],
      "warnings": [{"code": "...", "message": "...", "field": "length_m", "evidence": "...", "condition": "missing_length", "resolution": "open"}],
      "bar_count": 12,
      "status": "pending",
      "reviewer_note": "",
      "acknowledge_assumptions": false
    }
  ],
  "review_summary": { "total": 1, "pending": 1, "...": "..." },
  "cartilla_rows": [],
  "totals": { "bars": 0, "weight_kg": 0.0, "status": "draft" },
  "files": { "propuesta_xlsx": "...", "...": "..." },
  "has_approved": false
}
```

---

## Revisión

### `PUT /api/sessions/{session_id}/review`
Body:
```json
{
  "reviewed_by": "Ingeniero",
  "decisions": [
    {
      "proposal_id": "proposal-abc123",
      "element_id": "V-101",
      "status": "accepted",
      "reviewer_note": "",
      "acknowledge_assumptions": false
    }
  ]
}
```
La búsqueda es por `proposal_id`. `element_id` no elige la decisión. **400** si `accepted` con `needs_review` y `acknowledge_assumptions=false`, o si falta `proposal_id`. **409** `IDENTITY_UNRESOLVED` si la sesión guardada no trae `proposal_id`: no se rellena sola.  
Si se **omite** `acknowledge_assumptions` en una decision, el servidor **conserva** el valor ya persistido (p. ej. tras `accept-all`).

### `POST /api/sessions/{session_id}/accept-all?acknowledge_assumptions=false`
Acepta pendientes por `proposal_id`. Omite `needs_review` salvo `acknowledge_assumptions=true` (marca ack en esas decisiones). `accept_all_skipped` lista `proposal_id`, no el rótulo del plano.

### `POST /api/sessions/import-bbs`
Form multipart: `file` (`.sdi`, `.xls`, `.xlsx`, `.csv`, `.json`) y `project_name`. Crea una sesión con cartilla `IMPORTED_BBS`. Una figura 51 con solo A y B queda en `geometry_reviews` y no se aprueba sola. El id de sesión no acepta `..` ni separadores.

### `POST /api/sessions/{session_id}/resolve-geometry`
JSON: `mark`, `reviewer`, `reason`, y `row_id` si la marca comercial está repetida. Registra que el ingeniero acepta la geometría ya escrita (tramos, orden, ángulos, ganchos y corte). No añade tramos.

### `POST /api/sessions/{session_id}/correct-geometry`
JSON: `mark` o `row_id`, `reviewer`, `reason`, `evidence`. Acepta la geometría actual de esa fila. No reescribe la foto importada. **400** si no hay cambio, si falta la evidencia o si cambió la identidad o la traza.

### `POST /api/sessions/{session_id}/approve-bbs`
Form: `reviewed_by`, `acknowledge_warnings`. Sella la cartilla importada. **400** si falta la resolución de geometría, el revisor o el sello. **409** si la verificación sigue en revisión. El plan de corte de esa sesión es `POST /api/sessions/{session_id}/plan-corte`.

### `POST /api/sessions/{session_id}/apply`
Form: `reviewed_by` (identidad con formato; **no** es login) · `acknowledge_warnings` (default `false`).  
Orden: valida secreto HMAC → `apply_review` → conciliación de todo el acero reconocido → `verify_schedule` → si la conciliación no es aprobable **409** `RECONCILIATION_UNRESOLVED` o `RECONCILIATION_TAMPERED` → si la verificación no es elegible **409** (`requires_acknowledge_warnings` / BLOCKED) → `mark_schedule_approved` + exports.  
`acknowledge_warnings` y `acknowledge_assumptions` no completan una longitud, cantidad, geometría o diámetro que sigue faltando.  
El 409 de conciliación trae `pending_specs` (`reinforcement_spec_id`, `element_id`, `mark`, `missing`, cantidades). No pide reconocer WARNING. La estación lo muestra y no reintenta. El borrador de las barras que sí existen se conserva; no hay sello ni versión `aprobada`.  
`PUT /review` puede enviar, por `proposal_id`, `bars_override`, `corrections` y `exclusions` (`justification`, `reviewer`, `evidence`). Si el campo no viene, no se borra lo ya guardado.  
Una corrección que declara `CORRECTED` necesita `reinforcement_spec_id`, `proposal_id`, `field`, `previous` o `original_value`, `value` o `corrected_value`, `unit`, `reviewer`, `reason`, `timestamp` y `source_evidence`. El valor normalizado se compara con las barras: 1 mm de tolerancia en longitud (`LENGTH_TOLERANCE_MM`). Sin evidencia o sin responsable no queda `CORRECTED`.  
La UI pide confirmación y reintenta con `acknowledge_warnings=true` solo ante 409 de WARNING.  
**400** revisor / sello / export. **409** conciliación pendiente o verificación no elegible.  
Genera `aprobada.xlsx/json` + bundle proveedor solo si `assert_approved_export_integrity` pasa. La cartilla guarda `reconciliation_manifest` (especificaciones, asignaciones, correcciones, exclusiones y geometría) y el resumen `despiece.reconciliation.v1` en las notas. Con manifiesto, el sello es `despiece.approval_seal.v3`. Una cartilla BBS sin manifiesto conserva `despiece.approval_seal.v2`.  
Una aprobación correcta registra la versión `aprobada` en el historial de la sesión; una bloqueada (400/409) no registra nada.

---

## Verificar cartilla

### `POST /api/sessions/{session_id}/verificar`
Verifica `approved_schedule` o `schedule` borrador.  
Guarda `verificacion.json` en la sesión.  
**Respuesta:** payload sesión + `verification` (`VerificationReport`).

Campos clave de `verification`:
- `status`: `pass` | `review_required` | `blocked`
- `approval_eligible`, `warnings_acknowledged`
- `totals.calculated_weight_kg`, `declared_weight_kg`, `source_file_weight_kg`, `weight_coverage`
- `checks[]`

> Verificar ≠ aprobar.

### `POST /api/sessions/{session_id}/plan-corte`
Solo si hay `approved_schedule` con hash y sello HMAC vigentes.  
Al generar, registra el SHA-256 de los cuatro archivos en la evidencia y re-firma el sello (`merge`, sin borrar las huellas de la cartilla).  
**404** sesión inexistente. **409** no hay cartilla aprobada. **400** sello o hash de contenido inválidos. **422** corte infactible.  
JSON del plan conserva metros. Excel, PDF y CSV respetan `export_unit`.

### Descargas del plan
`GET .../download/plan-corte` | `plan-corte-pdf` | `plan-corte-csv` | `plan-corte-json`  
Cada una exige `status=approved`, el HMAC vigente (el sello incluye el estado) y el SHA-256 del archivo.  
**400** si el estado deja de ser `approved`, si la cartilla cambió o si el archivo fue alterado, aunque queden las huellas anteriores. No se sirve un plan obsoleto.  
Un sello `despiece.approval_seal.v1` no verifica: la sesión hay que aprobarla de nuevo.  
La comprobación lee el archivo y `FileResponse` lo vuelve a abrir; esa ventana está descrita en PHASE_3_SPEC y no cambia este contrato.

---

## Descargas

### `GET /api/sessions/{session_id}/download/{kind}`

| `kind` | Archivo |
|--------|---------|
| `propuesta` | Excel propuesta |
| `aprobada` | Excel aprobada |
| `proveedor` | Excel pedido |
| `proveedor-csv` | CSV pedido |
| `proveedor-json` | JSON pedido |
| `plan-corte` | Excel del plan de corte |
| `plan-corte-pdf` | PDF del plan |
| `plan-corte-csv` | CSV del plan |
| `plan-corte-json` | JSON del plan (metros) |

**404** si kind desconocido o aún no generado.

---

## Visualizador CAD ↔ cartilla (Fase 2)

### `GET /view`
UI del viewer (plano SVG + cartilla + detalle).  
Query: `?session={id}` (creada por `despiece view` o sesión existente).

### `GET /api/sessions/{session_id}/view-model`

Query opcional: `mark`, `handle`, `include_svg` (default `true`).

**Respuesta 200** (`schema_version: 1`):
```json
{
  "schema_version": 1,
  "drawing": {
    "source_path": "...",
    "units_hint": "mm",
    "unit_scale": {
      "original_unit": "mm",
      "factor_to_mm": 1.0,
      "source": "$INSUNITS",
      "reliable": true,
      "insunits": 4
    },
    "stats": {},
    "entity_count": 0
  },
  "schedule": {
    "project_name": "...",
    "status": "draft",
    "total_bars": 0,
    "total_weight_kg": 0,
    "total_declared_weight_kg": null,
    "source_file_weight_kg": null,
    "marks_count": 0
  },
  "link_index": {
    "by_mark": { "01": { "handles": ["..."], "points": [[x, y]], "link_ok": true } },
    "by_handle": { "...": ["01"] },
    "orphans_cad": [],
    "orphans_schedule": []
  },
  "table": [{ "mark": "01", "diameter": "10mm", "figure": "01", "origin_shape": "00", "dims": {"A": 6.45}, "link_status": "ok", "...": "..." }],
  "detail": {
    "mark": "01",
    "dims": { "A": 1.2 },
    "weights": { "calculated_kg": 1.0, "declared_kg": 1.0, "source_file_kg": 10.0 }
  },
  "selection": { "mark": null, "handle": null, "event": "Clear" },
  "highlight": { "handles": [], "points": [], "orphan_kind": null },
  "layers": [{ "name": "0", "on": true, "entity_count": 0 }],
  "svg": "<svg>...</svg>",
  "read_only": false,
  "association": { "unlinked_marks": 0, "cad_unassociated": 0 },
  "notice": null,
  "discrepancies": {
    "counts": { "unlinked_mark": 0, "cad_unassociated": 0, "quantity": 0, "diameter": 0,
                "duplicate_link": 0, "pending_review": 0, "element_mismatch": 0,
                "handle_missing": 0 },
    "conflicts": 0,
    "to_review": 0,
    "review_note": "",
    "items": [{ "code": "quantity", "severity": "conflict", "subject": "N1",
                "detail": "Cartilla 4 barras; el plano dice 9.", "link_id": "N1::E::1" }]
  },
  "orphans": { "cad": [], "schedule": [] },
  "trace": null,
  "verification": null
}
```

`drawing.fit` ofrece los encuadres: `{ all, visible, layers_hidden, initial, note, zones: [{ id, label, view_box, entities, share }] }`. `all` abarca todas las capas; `visible`, solo las encendidas; cada zona es un conjunto de entidades próximas (rejilla de densidad, sin interpretar plantas). `initial` es `visible` o el id de la zona principal; solo salta a una zona si esta reúne al menos el 80 % de la geometría y ocupa como máximo el 40 % del área. Cuando eso pasa, `note` lo dice y `all` sigue disponible. `view_box` (y el `viewBox` del SVG) corresponde a `initial`. La cámara que reconstruye el cliente al elegir una opción del selector es `view_box` de esa opción; «Fit selección» se calcula en el navegador con lo resaltado.  
`drawing.xrefs` lista las referencias externas que declara el plano: `{ name, path, inserts, resolved: false }`. No se abren.  
Cada fila de `table` trae `dims` (tramos nominados, en metros) y `origin_shape` (código escrito en la procedencia; vacío si el archivo no lo trae). Si `origin_shape` es `00` y `figure` es `01`, el 01 es la recta del catálogo, no una longitud de stock.  
`trace` es `null` si no hay una marca seleccionada (`mark`, `handle` o `x`/`y`). Con selección trae `{ link_id, mark, complete, next, stages: [{ id, title, state, summary, facts }] }`. La etapa `compare`, cuando hay contradicción, escribe en `summary` el detalle del valor distinto y deja claro que el vínculo puede existir igual. Un punto por revisar no es una contradicción. Las etapas, en orden: `cad`, `schedule`, `compare`, `verification`, `review`, `approval`, `plan`. `state` es `ok`, `warn`, `conflict`, `pending`, `missing` o `blocked`. La etapa `plan` lee el plan de la sesión con el mismo control que la descarga (sello HMAC y SHA-256); con un plan alterado queda `blocked`. Una etapa sin dato queda `missing` o `pending`, nunca `ok`.  
`trace.history` es aparte de las etapas y no condiciona `complete`: `{ versions, changed, note, entries: [{ version, event, label, at, status, change, diffs }] }`. `change` es `added`, `unchanged`, `changed` o `removed`; `changed` es verdadero si la marca cambia o desaparece en alguna versión, o si aparece después de la primera versión (marca incorporada, o que vuelve a aparecer); aparecer en la primera foto es el punto de partida y no cuenta. `diffs` lista `[campo, antes, después]` (marca comercial —la misma fila puede cambiar de nombre—, diámetro, figura, A–K, longitudes, cantidad, pesos, elementos, notas). Los eventos que crean versión son `importada` (subida web o `despiece view` de un borrador), `aprobada` (`/apply` correcto o `despiece view` de una cartilla `approved`) y `borrador_desde_aprobada`. Una aprobación bloqueada no crea versión. El historial vive en `session.json` (`versions`), no está firmado y no se usa para aprobar ni para el plan. Una sesión anterior al registro responde `entries: []` con una `note` que lo dice; no se reconstruye un pasado que no se guardó.

**400** sin cartilla. **404** sesión inexistente.

`GET /corte?session=ID` dibuja el `Plan_de_Corte.json` guardado en **esa** sesión. No llama al optimizador y no lee archivos de otra carpeta ni de otra corrida. Aplica el mismo control que la descarga: cartilla `approved`, sello HMAC vigente y huella SHA-256 del JSON. Sin `session` responde **400**. Sin plan guardado explica que falta `POST /plan-corte`. Con huella o sello inválido responde **400** y no dibuja nada. Una cartilla DEMO lleva el banner «NO VÁLIDO PARA FABRICACIÓN».  
`despiece view` enruta una cartilla `approved` a `session.approved_schedule` para que `plan-corte` y las descargas funcionen; el sello se vuelve a exigir en cada lectura.  
El viewer **no** reinterpreta ni aprueba; solo inspecciona.  
`discrepancies` compara solo valores que el CAD declara: un atributo vacío no es un conflicto. `conflict` (cantidad, diámetro, handle duplicado, elemento distinto, `handle_missing`) significa que CAD y cartilla se contradicen. `review` (marca sin vincular, CAD sin asociar, elemento con decisión pendiente) significa que falta información o decisión. `handle_missing` marca una marca cuyo handle CAD ya no existe en el plano (el índice lo conserva y la marca figuraría como vinculada). Solo se comprueba si hay plano y este trae handles; si no, no es verificable y no se acusa nada. Sin `ReviewSession` el panel lo dice en `review_note`; no inventa decisiones.  
`association.unlinked_marks` cuenta filas de cartilla sin handle ni coordenada. `association.cad_unassociated` cuenta filas BBS del CAD sin marca en la cartilla. Cero en el segundo no significa que la cartilla esté vinculada.  
`notice` aparece solo en cartillas de prueba (DEMO, no válido para fabricación). Un borrador de obra no lo recibe.  
El `viewBox` del SVG sale de `build_fit` (`drawing.fit.initial`): por defecto `fit_bbox` (geometría principal y bloques, textos o rellenos cercanos) o, si hay una zona claramente principal, esa zona. El zoom y el arrastre cambian ese `viewBox` en el navegador; el botón Fit aplica la opción elegida en el selector de encuadre. Repintar el SVG por una selección conserva la cámara del cliente. Un INSERT se dibuja con su geometría; si no tiene, queda un punto a la escala del texto. TEXT y MTEXT usan la altura del CAD. SOLID/TRACE y HATCH van como relleno bajo la geometría y no cambian el encuadre.

### `POST /api/sessions/{session_id}/selection`

Body (stateless echo):
```json
{ "mark": "01", "handle": null }
```

**Respuesta:** `{ schema_version, selection, highlight, detail, read_only }`.

Preferencia: si ambos, `mark` manda (cartilla → plano).

### `POST /api/sessions/{session_id}/draft-revision`

Solo si la cartilla activa está `approved`: clona a `draft`, limpia `approval_*` / `approval_seal`, reemplaza la cartilla de sesión.  
**400** si no está approved. Registra la versión `borrador_desde_aprobada` en el historial de la sesión.

---

## UI

### `GET /`
Interfaz HTML de revisión (Fase 1).

### `GET /view`
Viewer CAD ↔ cartilla (Fase 2).

### `GET /corte?session=ID`
Gráfico del plan de corte guardado en la sesión (ver «Descargas del plan»).

### Estáticos
`/static/*` (`app.js` revisión, `view.js` y `view.css` viewer; se sirven con `?v=wsN` para romper la caché).

---

## Previstas (Fases 3–4)

| Fase | Rutas |
|------|-------|
| 3 | `POST .../plan-corte` (implementada; ver arriba) |
| 4 | `/api/projects...`, export por perfil, audit |

Contratos detallados en PHASE_3/4_SPEC.
