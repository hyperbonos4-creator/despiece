# PHASE_1_SPEC.md — Núcleo certificado

Especificación de lo **implementado y respaldado por pruebas** (suite ≥ 51).

---

## 1. Objetivo de Fase 1

Importar cartillas BBS reales (SDI/CAD), normalizarlas, **verificarlas de forma independiente**, revisarlas con reglas de oro y exportar pedido — sin inventar datos ni aprobar en silencio.

---

## 2. Tres capas de decisión (no confundir)

| Capa | Quién la produce | Valores | ¿Es “aprobada”? |
|------|------------------|---------|-----------------|
| **A. Resultado de verificación** | `validation` / `despiece verificar` | Severidad por check: `pass` / `warning` / `blocked` | No |
| **B. Estado agregado + elegibilidad** | `VerificationReport` | `status`: `pass` \| `review_required` \| `blocked` · `approval_eligible` · `warnings_acknowledged` | No. Elegible solo habilita el paso humano |
| **C. Aprobación humana** | `apply_review` + `mark_schedule_approved` | `Schedule.status="approved"` + `approval_content_hash` | **Sí** |

### Reglas

1. `WARNING` ⇒ `status=review_required` ⇒ `approval_eligible=false`.
2. `--acknowledge-warnings` / Form `acknowledge_warnings` / `acknowledge_warnings()` ⇒ puede pasar a elegible; las WARNING **siguen visibles** en checks.
3. `BLOCKED` ⇒ nunca elegible.
4. `VerificationStatus.APPROVED` **no** lo asigna `verify_*`; es reserva semántica.
5. Si `Schedule.status==approved` y el contenido cambia ⇒ check `approval.stale` **BLOCKED**.
6. **P0:** `POST /apply` y `review-apply` **no** reconocen WARNING en silencio; sin flag explícito → rechazo (HTTP 409 / exit CLI).
7. **P0:** `accept-all?acknowledge_assumptions=true` persiste ACK; `PUT /review` sin el campo **no** lo borra; la UI reenvía ACK en `persistReview`.

```
verificar → REVIEW_REQUIRED
    → ingeniero reconoce WARNING (flag explícito) → elegible
    → review-apply --acknowledge-warnings / UI apply (confirm) → Schedule APPROVED + hash
    → si muta marca/qty/figura/peso decl. → STALE → re-verificar
```

---

## 3. Tres pesos (contratos)

| Concepto | Campo | Origen |
|----------|-------|--------|
| Calculado | `Schedule.total_weight_kg` / `BarMark.total_weight_kg` | `cut × qty × kg/m` tabla interna |
| Declarado por marca | `weight_cut_kg` → `declared_weight_kg` → `total_declared_weight_kg` | `Weight_-_CUT` CAD |
| Archivo | `source_file_weight_kg` | Comentario SDI `;Weight : … kg` |

**Cobertura** (`totals.weight_coverage`): `none` | `file_only` | `per_mark` | `per_mark+file`.

Informe debe listar `weight_by_mark` y `weight_by_diameter` cuando hay declarado.

**No** se cambia la tabla unitaria sin validar la del proveedor. Δ 7,72 kg (UK) = WARNING bajo perfil `default`.

---

## 4. Matriz de validaciones

### 4.1 Perfil `default`

| Parámetro | Valor |
|-----------|-------|
| `weight_warning_kg` | 5.0 |
| `weight_block_kg` | 50.0 |
| `weight_warning_pct` | 0.5 |
| `weight_block_pct` | 2.0 |
| `warn_file_weight_without_per_mark` | true |
| `geometry_length_tolerance` | 0.15 |
| `geometry_length_block_tolerance` | 0.50 |
| `require_members_qty_coherent` | true |
| `block_duplicate_marks` | true |
| `block_missing_element` | true |
| `validate_figure_geometry` | true |

### 4.2 Checks

| Código | PASS | WARNING | BLOCKED |
|--------|------|---------|---------|
| `qty.zero_total` | total>0 | — | total≤0 |
| `qty.members_x_each` | members×qty=total | — | incoherente |
| `dim.cut_length` | cut>0 | — | cut≤0 |
| `dim.negative_legs` | ok | — | tramo<0 |
| `dim.shaped_without_legs` | shaped con tramos | shaped sin tramos | — |
| `geom.figure_compat` | #legs ≥ mínimo | — | insuficiente |
| `geom.cut_vs_legs` | err<15% | 15–50% | ≥50% |
| `marks.duplicates` | únicas | (si perfil) | duplicadas |
| `marks.missing_element` | con elemento | (si solo warn) | sin elemento (default) |
| `marks.missing_shape` | con shape | sin shape | — |
| `weight.per_mark` | hay Weight_-_CUT | solo file/calc | — |
| `weight.*_vs_calculated` | Δ bajo warn | Δ≥warn | Δ≥block |
| `weight.declared_vs_file` | ±0.05 kg | divergen | — |
| `prov.source` | source ok | faltan | — |
| `meta.inventory` | informativo | — | — |
| `approval.stale` | hash ok | — | contenido≠hash |

### 4.3 Mínimos de tramos (`SHAPE_MIN_LEGS`)

| Shape | Min |
|-------|-----|
| 00, 01 | 1 |
| 11, 41 | 2 |
| 21, 23, 31, 42 | 3 |
| 32, 47, 51, 98 | 4 |
| 9944 | 6 |

---

## 5. Contratos de ingestión BBS

### SDI
- `MHMEM` → elemento; `LDDAT` → fila (mark, size, members, qty, total, cut, shape, A–K).
- Peso global opcional; `source=sdi`.

### CAD
- `Bar_Mark` / `BBS_ROW`; herencia `Element_mark`; `Weight_-_CUT`; handle/xy; `source=cad`.

### Merge
- Clave marca; CAD preferente; completa desde SDI; `source=merged`.

### Cartilla
- Preserva `original_mark` / `original_shape` / A–K / peso declarado.
- No colapsa figuras a `99`.
- Unidades internas: **metros**.

---

## 6. Aprobación / revisión

### `apply_review`
- Sin modo permisivo / sin `strict=False`.
- `accepted` + `needs_review` ⇒ `acknowledge_assumptions=true`.
- `corrected` ⇒ override o patches efectivos; índices inválidos ⇒ error.

### Huella y vínculo de aprobación
- `content_hash` SHA-256 del **pedido**: `project_name` / `project_code` / `building` / `level_or_zone` / `supplier` / **`prepared_by`** / **`reviewed_by`** / `notes` + marks (legs, hooks, bend_angles, source_refs, declared, **mark.notes**) + `source_file_weight_kg`.
- `report_hash` SHA-256: checks (code/title/severity/message/details) + **verified_at** + summary/status/eligible/totals/notes/content_hash.
- `mark_schedule_approved(schedule, reviewed_by, verification)` — **sin bypass**:
  1. `validate_reviewer_identity` (forma + placeholders; **no** es identidad autenticada)
  2. `assert_verification_integrity` (summary↔checks↔status↔eligible + `report_hash`)
  3. `verification.project_name == schedule.project_name`
  4. `verification.content_hash == schedule_content_hash(schedule)`
- Congela content hash + report hash + revisor + timestamp.
- `approved` sin hash → BLOCKED.
- Importador: figura **vacía** o geometría **parcial** → `BbsGeometryError` (vacío ≠ asumir `00`).
- **Exportación APPROVED (control central `assert_approved_export_integrity`)** —
  misma evidencia en **todas** las salidas:
  - `export_schedule_excel` / `export_schedule_json` / export proveedor
  - `approved` + hashes vigentes + **`approval_seal` HMAC** + clave env
  - mutar contenido / `reviewed_by` / evidencias / digest inventado → **bloqueo**
  - cambio de proveedor (pedido) sin re-aprobar → **bloqueo**
  - borrador → exportable como **`BORRADOR — NO FABRICAR`** (`fabrication_allowed=false`)
  - CLI/API no publican aprobada si el sello falla
- **Sello de aprobación (`approval_seal`, HMAC-SHA256)** — autenticidad operativa:
  - Registro firmado (`despiece.approval_seal.v2`): `status`, `reviewed_by`,
    `approval_content_hash`, `approval_verification_hash`, `approved_at`,
    `approval_engine_version`, proyecto y huellas de artefactos.
  - Si la cartilla trae manifiesto de conciliación, la aprobación nueva usa
    `despiece.approval_seal.v3` y añade `reconciliation_manifest_hash`.
    Un sello v2 ya emitido se verifica con el registro v2, sin reescribirlo.
  - Clave: env `DESPIECE_APPROVAL_SECRET` (obligatoria para aprobar y exportar APPROVED).
  - **Continuidad de clave:** debe ser estable, protegida y compartida por todas las
    instancias autorizadas. Rotarla sin migración invalida sellos ya emitidos.
  - Impide falsificar evidencia recalculando solo hashes públicos.
  - **Fase 4:** identidad de plataforma + firma asimétrica / `kid` + rotación / audit append-only.

---

## 7. Interpretación estructural (límites)

- Cubierta por tests; **no** es la regresión UK BBS.
- `intelligence/mesh.py`: `mesh_bar_count = floor(span/sep)+1` (mín. 2); `both_ways` solo si el caller lo pide.
- Planos Colombia sin BBS: corpus futuro, no certificado aquí.

---

## 8. Regresión oficial

| Artefacto | Esperado |
|-----------|----------|
| `1001.SDI` | 80 / 4260 / 5 elementos |
| Peso archivo / calc | 22972.5 / 22964.78 |
| verificar SDI | `REVIEW_REQUIRED`, `file_only`, decl=None |
| DXF+`--sdi` | decl=22972.50, `per_mark+file` |
| Shapes | 00,11,21,23,32,47,51,98,9944 |
| G en 59/60 | 835 mm |

---

## 9. Casos límite (estables)

| Caso | Resultado |
|------|-----------|
| SDI sin peso por marca | WARNING cobertura |
| Δ 7.72 kg default | WARNING → REVIEW_REQUIRED |
| Perfil strict 5 kg | BLOCKED |
| CORRECTED vacío | Error |
| Accept sin ack | Error |
| members×qty ≠ total | BLOCKED |
| Shape 21 con 1 tramo | BLOCKED |
| Σlegs vs cut ≥50% | BLOCKED |
| Sin elemento | BLOCKED |
| Mutar tras approved | stale BLOCKED |

---

## 10. Criterios de cierre

- [x] Import / validate / tres pesos / estados / geometría / stale / sin bypass
- [x] Docs MODULES + PHASE_1 + API + TESTING
- [ ] Corpus Colombia adicional (no bloquea 1b)
