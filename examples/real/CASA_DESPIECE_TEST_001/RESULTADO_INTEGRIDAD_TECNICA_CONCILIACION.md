# Integridad técnica de la conciliación

Fecha: 2026-12-13. Suite de esta corrida: **312 passed**, 1 warning, 87.78 s.

Este informe no sustituye a `RESULTADO_INTEGRIDAD_INTERPRETACION_FABRICACION.md`. No modifica la verdad-terreno, las cartillas históricas ni los DXF de laboratorio. No abre Fase 4.

## Diagnóstico

El motor de la corrida anterior ya impedía que una especificación reconocida desapareciera. Aun así, podía declararla satisfecha sin demostrar que las barras cumplen sus condiciones técnicas.

Una especificación quedaba `MATERIALIZED` o `CORRECTED` en cuatro puntos demasiado débiles:

1. `_matches` solo comparaba el diámetro si la especificación traía uno. Vacío o desconocido no rechazaba la barra.
2. `_satisfied` aceptaba `required_quantity is None` en cuanto había alguna barra con longitud. `_allocate` entregaba entonces todas las barras coincidentes. Un estribo `@200` quedaba satisfecho por un solo estribo.
3. `_documented` comprobaba que existiera un texto de corrección con longitud y revisor. No comparaba 1,20 m con la longitud real de la barra.
4. `_bar_signature` guardaba diámetro, cantidad, marca, longitud y notas. Una recta y una U con la misma longitud desarrollada producían la misma huella de inventario. El sello v2 cubría el resumen en `Schedule.notes`, no un manifiesto de asignaciones y geometría.

La presencia de barras compatibles no demuestra que la especificación esté satisfecha.

## Corrección

El flujo queda así:

```
especificación
    → atributos obligatorios
    → barras candidatas
    → asignación exclusiva
    → comparación técnica
        → incompleta o distinta     UNRESOLVED
        → corrección comprobada     CORRECTED
        → exclusión justificada     EXCLUDED
        → la geometría original     MATERIALIZED
```

Reglas que ahora bloquean:

- Un diámetro vacío, `unknown`, `?`, `desconocido`, `n/a`, `none` o `null` no es comodín. No se infiere equivalencia (`12mm` sigue distinto de `#4`).
- Si la cantidad requerida es `None`, la barra no se asigna y la especificación sigue `UNRESOLVED`. La separación no se convierte en cantidad. La viga `4#5 inf / 2#4 sup Estribos #3 @20` deja materializados los longitudinales y pendiente el estribo: no es aprobable.
- Cada barra física se asigna como máximo a una especificación (`BarAllocation`). Si coincide con dos, no se asigna a ninguna y no compensa el faltante de la otra.
- `CORRECTED` exige `correction_id`, especificación, propuesta, campo, valor original, valor corregido, unidad, valor normalizado, responsable, motivo, fecha y evidencia. La longitud se normaliza a milímetros y se compara con `cut_length_m` dentro de `LENGTH_TOLERANCE_MM` (1 mm). Diámetro, cantidad y figura también tienen que coincidir. La corrección queda en `correction_id` de esas asignaciones.
- La huella de inventario incluye la geometría canónica: figura, tramos A–K, secuencia, ángulos y ganchos. El modelo no tiene radio de doblado; no se inventa.
- Antes del HMAC se reconstruye la conciliación. El manifiesto entra en `schedule_content_hash` cuando no está vacío. Las aprobaciones nuevas con manifiesto usan `despiece.approval_seal.v3`. Un sello v2, sin manifiesto, se verifica con el mismo registro de antes.

## Asignaciones

`BarAllocation` guarda `allocation_id`, `reinforcement_spec_id`, `proposal_id`, elemento, índice de barra, cantidad, diámetro, longitud y geometría. `allocation_id` es un resumen estable de especificación, propuesta e índice. Una barra no aparece en dos asignaciones.

## Correcciones

Ejemplo que sí cierra, porque las barras miden 1,20 m:

```json
{
  "correction_id": "cor-d08a9deab89eb65d",
  "reinforcement_spec_id": "spec-3ba50b8b41551cdb",
  "proposal_id": "proposal-c1",
  "field": "cut_length",
  "corrected_value": "1.2",
  "unit": "m",
  "normalized_value": "1200.000 mm",
  "reviewer": "Ing. Pérez",
  "reason": "Longitud medida en el detalle",
  "timestamp": "2026-12-13T00:00:00Z",
  "source_evidence": "correccion proposal-c1"
}
```

La misma corrección de 1,20 m sobre barras de 9,00 m queda `UNRESOLVED` con `correction_mismatch`. No hay sello.

## Manifiesto firmado

Esquema `despiece.reconciliation_manifest.v1`. En el caso de corrección verificada:

| Campo | Valor |
|---|---|
| `inventory_hash` | `5a23dae9ef6fe9554c89f281aec4906353a9d6980968e94bebc25839d5d02b8e` |
| `reconciliation_digest` | `1ece4f7c43d755d050f54d72cf56837c51997e029fc4d0c20de5fed43c05ca7f` |
| `reconciliation_manifest_hash` | `81c92ed6daa3078515ebb4b01366e1107c831c508a79675ee9305d4743598c5c` |
| `approval_content_hash` | `2914f52835058736496da7c09b0def8838645ad351da120e3660b6e7fc6ae495` |
| esquema del sello | `despiece.approval_seal.v3` |

Estados de ese manifiesto: M001, M003 y M005 `CORRECTED`; M010 `MATERIALIZED`. Cuatro asignaciones. El registro v3 añade `reconciliation_manifest_hash` a los campos de v2. La clave de prueba no sale de `tests/conftest.py`.

Una asignación de ese manifiesto:

```json
{
  "allocation_id": "alloc-fa8e504860112746",
  "reinforcement_spec_id": "spec-3ba50b8b41551cdb",
  "proposal_id": "proposal-c1",
  "element_id": "C-1",
  "quantity": 4,
  "diameter_code": "12mm",
  "cut_length_m": 1.2,
  "geometry": {
    "figure": "01",
    "legs": {"A": 1.2},
    "leg_sequence": [1.2],
    "hook_start_deg": null,
    "hook_end_deg": null,
    "bend_angles_deg": []
  },
  "correction_id": "cor-d08a9deab89eb65d"
}
```

Una exclusión conserva `justification`, `reviewer` y `evidence` dentro de `specs` del manifiesto y en las notas.

## Huellas

Sobre el mismo escenario, una firma que solo mira diámetro, cantidad, marca, longitud y notas no distingue la recta de la U:

`0a0678eb24b12294749942d8959b06ee364bea581d81759ece7a9ed38a1efd17`

Con la geometría canónica, el inventario de las barras rectas es

`5a23dae9ef6fe9554c89f281aec4906353a9d6980968e94bebc25839d5d02b8e`

y, al cambiar la barra de L-1 por una U, pasa a

`15e314b18f02aea63960a6cc1204b0036415c45a30dcc1f26778c8394802a662`

Esa diferencia marca el inventario como alterado y bloquea el sello. Cambiar un gancho o un ángulo también cambia la huella. Cambiar la figura de una cartilla ya verificada hace que la verificación deje de corresponder. Cambiar una corrección después del sello invalida el HMAC.

## Pruebas adversariales

| Caso | Resultado |
|---|---|
| A. Cuatro barras Ø12 no satisfacen un diámetro desconocido | `UNRESOLVED`, sin asignación, sin sello |
| B. Un estribo no satisface `@20` si la cantidad no está determinada | estribo `UNRESOLVED`, viga no aprobable |
| C. Corrección de 1,20 m sobre barras de 9,00 m | `correction_mismatch`; CLI sale 1 y no escribe `*aprobada*` |
| D. Recta cambiada por U | la huella de inventario cambia |
| E. La misma marca en otro elemento | las barras de C-1 no cubren V-1 |
| F. Cantidad 18 cubierta con 9 | sigue `UNRESOLVED` |
| G. Una barra frente a dos especificaciones de la misma marca | no se asigna |
| H. Tramo, ángulo, gancho o figura después de verificar | la verificación o el sello dejan de coincidir |
| I. Corrección modificada después del sello | `assert_approval_seal_valid` rechaza la evidencia |
| J. Diámetro desconocido con el resto coincidente | sigue `UNRESOLVED` y `diameter` en `missing` |
| K. Exclusión | justificación, responsable y evidencia quedan en el manifiesto |
| L. Sello histórico v2 | una cartilla sin manifiesto firma y verifica `despiece.approval_seal.v2` |

Esos casos se ejercen en funciones directas (`reconcile`, `assert_can_seal`, `mark_schedule_approved`), en `POST /api/sessions/{id}/apply` y en `despiece review-apply`. La estación sigue subiendo el detalle de la casa, confirmando y recibiendo `RECONCILIATION_UNRESOLVED` sin versión aprobada.

## Compatibilidad

`approval_evidence_payload` arma el registro v2 cuando `approval_seal_schema` está vacío. El JSON canónico de v2 no gana campos. v3 solo se usa si `commit_reconciliation` dejó un manifiesto, que es el camino CAD. Una cartilla BBS aprobada sin ese manifiesto sigue en v2.

## Suite

```
312 passed, 1 warning in 87.78s
```

El warning es el de Starlette/`httpx` que ya estaba. 0 omitidas.

## Archivos

Código: `models/reconciliation.py`, `models/schedule.py`, `validation/reconciliation.py`, `validation/engine.py`, `validation/approval_seal.py`, `web/app.py`, `cli.py`, `tests/test_reconciliation_integrity.py`.

Documentos: `README.md`, `docs/ARCHITECTURE.md`, `docs/MODULES.md`, `docs/API.md`, `docs/CLI.md`, `docs/TESTING.md`, `docs/ROADMAP.md`, `docs/DESIGN_SYSTEM.md`, `docs/PHASE_1_SPEC.md`, `docs/PHASE_2_DELIVERY.md`, `docs/PHASE_3_SPEC.md`.

No se tocaron el solver de corte, los exportadores, la verdad-terreno, los informes anteriores ni el visor. `view.html` sigue en `?v=ws10` y la estación en `app.js?v=ws13`.
