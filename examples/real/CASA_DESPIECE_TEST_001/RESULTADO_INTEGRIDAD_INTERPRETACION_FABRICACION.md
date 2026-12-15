# Integridad de interpretación a fabricación

Fecha: 2026-12-13. Suite de esta corrida: **303 passed**.

Este informe no modifica la verdad-terreno ni las cartillas históricas. No abre Fase 4.

## Diagnóstico

Verificar una cartilla y conciliar el acero reconocido son dos comprobaciones distintas.

Hasta este cambio el camino era:

1. La interpretación reconoce especificaciones en C-1, V-1 y Z-1, aunque no pueda crear barras.
2. `acknowledge_assumptions` deja aceptar esa propuesta. Reconocer el supuesto no aporta la longitud.
3. `schedule_from_interpretation` arma la cartilla solo con `all_bars`. Lo que no generó barra no entra.
4. `verify_schedule` revisa pesos, figuras y cantidades de las marcas que sí quedaron.
5. `mark_schedule_approved` firma ese documento con HMAC v2.

Con otra propuesta de cuatro barras completas, la cartilla verificaba y el sello se emitía. M001, M003 y M005 habían desaparecido del expediente.

## Arquitectura

El motor está en `validation/reconciliation.py`. No interpreta planos y no modifica el esquema `despiece.approval_seal.v2`.

Cada anotación de `metadata["recognized"]` produce un `ReinforcementSpec`. El identificador es `spec-` más un resumen de `proposal_id`, marca, función, diámetro, texto y posición. La marca comercial no basta: la misma marca puede vivir en otro elemento.

Estados:

| Estado | Cuándo |
|---|---|
| `MATERIALIZED` | Las barras ya estaban en la propuesta y la cantidad exigida quedó en la cartilla. |
| `CORRECTED` | El ingeniero aportó la longitud que faltaba, lo documentó y las barras cumplen la cantidad reconocida. |
| `EXCLUDED` | Hay justificación, responsable y evidencia. La exclusión se escribe en las notas. No cuenta como barra. |
| `UNRESOLVED` | El acero se reconoció y todavía no tiene uno de los tres destinos anteriores. |

Aprobable solo si `UNRESOLVED = 0` y el inventario no fue alterado después de abrir la revisión.

Reglas de cantidad:

- Una especificación de 4 no cierra con 3 barras.
- «9 por dirección» exige 18 barras de esa especificación (`required_quantity = 18`).
- Las barras de un `proposal_id` no cubren las de otro.
- Una barra que casa con dos especificaciones no se reparte: las dos quedan pendientes.
- `acknowledge_assumptions` deja constancia del supuesto y no borra `cut_length`, cantidad ni diámetro.

La huella `spec_inventory_hash` se congela en la interpretación y en la sesión al abrir la revisión. Cubre las especificaciones reconocidas y la firma de las barras que ya existían. Cambiarlas después marca el informe como alterado y no hay sello.

El resumen `despiece.reconciliation.v1` se escribe en `Schedule.notes` antes de verificar. Esas notas ya entran en `schedule_content_hash` y, por tanto, en el HMAC v2. No se tocó `approval_seal.py`.

Orden de aprobación en API, CLI y estación:

`apply_review` → conciliación de la interpretación completa → notas → `verify_schedule` → si hay `UNRESOLVED`, 409 y borrador sin sello → si no, el sello.

`mark_schedule_approved` vuelve a calcular la conciliación cuando recibe la interpretación, y rechaza un informe que no coincide con ella. Una cartilla cuyas notas dicen `approvable=0` no se firma aunque no se le pase el informe.

## Archivos

Nuevos:

- `src/despiece/models/reconciliation.py`
- `src/despiece/validation/reconciliation.py`
- `tests/test_reconciliation_integrity.py`

Tocados para el cierre:

- `src/despiece/models/proposal.py` — `spec_inventory_hash`
- `src/despiece/models/review.py` — correcciones, exclusiones y la huella de la sesión
- `src/despiece/validation/engine.py` — el sello espera la conciliación
- `src/despiece/intelligence/pipeline.py` — congela la huella al interpretar
- `src/despiece/web/app.py` y `src/despiece/web/static/app.js` (`?v=ws13`)
- `src/despiece/cli.py`
- `docs/API.md`, `docs/CLI.md`, `docs/MODULES.md`, `docs/ARCHITECTURE.md`, `docs/TESTING.md`, `docs/ROADMAP.md`, `docs/DESIGN_SYSTEM.md`, `docs/PHASE_2_DELIVERY.md`, `README.md`

No se modificó el solver de corte, los exportadores, `approval_seal.py`, `artifacts.py`, la verdad-terreno ni los DXF del laboratorio.

## Modelo

Una especificación guarda `reinforcement_spec_id`, `proposal_id`, `element_id`, marca, cantidad reconocida, `required_quantity`, cantidad materializada, diámetro, función, separación, texto, handles, ubicación, datos faltantes y estado.

`9 por dirección` guarda `quantity = 9` y `required_quantity = 18`.

## Ejemplo de conciliación

Caso reproducido: C-1, V-1 y Z-1 aceptadas con `acknowledge_assumptions`, más L-1 con cuatro barras Ø12 de 1,20 m. La verificación de esas cuatro barras es elegible. El sello queda vacío.

```json
{
  "approvable": false,
  "unresolved_count": 3,
  "materialized_count": 1,
  "digest": "cc40df627fc2f028b2a8a244f57ef6bf4da56a27772e09017066608c4cb32d08",
  "verification_eligible": true,
  "draft_bars": 4,
  "draft_status": "draft",
  "seal": "",
  "specs": [
    {
      "reinforcement_spec_id": "spec-3ba50b8b41551cdb",
      "element_id": "C-1",
      "mark": "M001",
      "state": "UNRESOLVED",
      "quantity": 4,
      "required_quantity": 4,
      "materialized_quantity": 0,
      "missing": ["quantity", "cut_length"]
    },
    {
      "reinforcement_spec_id": "spec-dd351cff9b0b3adc",
      "element_id": "V-1",
      "mark": "M003",
      "state": "UNRESOLVED",
      "quantity": 4,
      "required_quantity": 4,
      "materialized_quantity": 0,
      "missing": ["quantity", "cut_length"]
    },
    {
      "reinforcement_spec_id": "spec-cf68377762849e53",
      "element_id": "Z-1",
      "mark": "M005",
      "state": "UNRESOLVED",
      "quantity": 9,
      "required_quantity": 18,
      "materialized_quantity": 0,
      "missing": ["quantity", "cut_length"]
    },
    {
      "reinforcement_spec_id": "spec-4695b030f1b588c6",
      "element_id": "L-1",
      "mark": "M010",
      "state": "MATERIALIZED",
      "quantity": 4,
      "required_quantity": 4,
      "materialized_quantity": 4,
      "missing": []
    }
  ]
}
```

`missing: quantity` significa que la cantidad materializada no alcanza la exigida. `cut_length` significa que no hay barra con longitud.

## Antes y después

| | Antes | Después |
|---|---|---|
| Reconocimiento de M001, M003 y M005 | Sí, sin barras | Igual. El registro no se borra |
| `acknowledge_assumptions` | Permitía aprobar | Sigue aceptando la propuesta y no cierra la especificación |
| Cartilla | Solo las cuatro barras completas | Las cuatro barras siguen en el borrador |
| Verificación de esas barras | Elegible | Elegible |
| HMAC | Se emitía | No se emite |
| Expediente | El acero incompleto no aparecía | `PENDIENTE` en las notas y `pending_specs` en el 409 |

## Pruebas

Reproducción obligatoria: `test_acknowledged_incomplete_specs_block_the_seal`. Verificación elegible, tres especificaciones `UNRESOLVED`, cuatro barras conservadas, `ReconciliationBlocked`, sello vacío.

Corrección: documentar `cut_length` y generar 4, 4 y 18 barras deja M001, M003 y M005 en `CORRECTED` y M010 en `MATERIALIZED`. El sello v2 verifica. Nueve barras de M005 no cubren las 18 de «por dirección». Una corrección sin nota de longitud sigue `UNRESOLVED`.

Exclusión: justificación, responsable y evidencia dejan las tres fuera de la cartilla, visibles como `EXCLUIDA` y con la frase de que la cartilla no incorpora todo el acero reconocido. El sello v2 verifica y las marcas de la cartilla son solo M010. Una exclusión sin justificación no elimina la especificación.

Bloqueos que no firman:

- `accept-all` con reconocimiento de supuestos, y luego `POST /apply`
- llamada directa a `mark_schedule_approved` con el borrador, con un informe falsificado y con la interpretación viva
- reutilizar la verificación después de cambiar una cantidad de la cartilla
- cambiar la cantidad reconocida o borrar el registro después de verificar
- duplicar la misma especificación en el elemento: ninguna de las dos absorbe las barras
- las cuatro barras de C-1 no cubren el M001 de V-1
- la estación, con el DXF de detalles de la casa: el estado muestra `RECONCILIATION_UNRESOLVED` y `has_approved` queda en falso

API del caso reproducido: HTTP 409, código `RECONCILIATION_UNRESOLVED`, `requires_acknowledge_warnings` en falso, borrador con 4 barras y sello vacío.

CLI `review-apply`: salida 1, sin archivos `*aprobada*`, con `integridad_borrador.json` e `integridad_conciliacion.json`.

Una viga completa (`4#5 inf / 2#4 sup`, estribos, luz 5,80 m) concilia todas sus especificaciones como `MATERIALIZED`. Su estribo sigue bloqueado por `geom.cut_vs_legs`. Ese control no se aflojó.

El detalle real `detalles_refuerzo_sinteticos_mm.dxf` sigue listando M001, M003 y M005 como pendientes después de reconocer los supuestos.

## HMAC

En el caso bloqueado `approval_seal` es `""` y `status` sigue `draft`.

En corrección y en exclusión explícita, `assert_approval_seal_valid` acepta el sello. El resumen de conciliación va dentro de `notes`, que ya forma parte de la huella firmada. El esquema sigue siendo `despiece.approval_seal.v2`.

## Suite

```text
uv run pytest -q
303 passed, 1 warning in 80.88s
```

El aviso es el de Starlette/`httpx` que ya estaba. 0 omitidas.
