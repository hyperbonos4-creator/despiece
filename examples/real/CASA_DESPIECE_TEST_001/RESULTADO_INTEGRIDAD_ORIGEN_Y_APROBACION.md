# Resultado — integridad de origen y cierre de aprobación

La procedencia no se lee de las notas ni del texto de las barras. Al crear la cartilla queda un registro firmado con HMAC (`DESPIECE_APPROVAL_SECRET`) en `Schedule.provenance`, con `origin_type` al lado.

| Campo | Qué guarda |
|---|---|
| `origin_type` | `INTERPRETATION_DERIVED` o `IMPORTED_BBS` |
| `source_interpretation_id` | Huella del inventario al crear la cartilla derivada |
| `source_session_id` | Sesión web, si existe |
| `project_id` | Proyecto |
| `cad_refs` | Handles y referencias CAD |
| `created_at` | Fecha de creación del registro |
| `original_schedule_id` | Identidad de esa cartilla |
| `reconciliation_required` | Verdadero solo si el origen es interpretación |
| `seal` | HMAC del registro, sin las notas |

Cambiar `origin_type` en el JSON rompe el sello de procedencia. Borrar notas o el manifiesto no convierte una cartilla derivada en BBS importada. Una cartilla anterior, sin ese registro, sigue el camino v2: no hay migración silenciosa.

## Qué bloquea el sello

`assert_can_seal` corre en la llamada directa, en `review-apply`, en `POST /apply`, en `aprobar-bbs` y en la estación. Las notas no autorizan.

- Origen derivado sin la interpretación vigente: `RECONCILIATION_REQUIRED`.
- Manifiesto ausente en una cartilla derivada: `RECONCILIATION_REQUIRED`.
- Cualquier especificación `UNRESOLVED`, o `approvable` falso: no hay sello.
- El manifiesto tiene que ser el de esta cartilla y esta sesión. Uno ajeno o viejo se rechaza.
- La conciliación se reconstruye con las fuentes actuales y se compara con el manifiesto.
- Dos correcciones activas incompatibles del mismo campo dejan la especificación sin resolver. No gana la primera ni la última.
- Un `supersedes` deja la anterior en el historial. Solo la activa se valida.
- Longitud y diámetro pueden convivir si cada una coincide con las barras.
- El historial entra en el manifiesto firmado.

El contrato HMAC v3 no cambia: sigue firmando la evidencia de aprobación y el hash del manifiesto. La procedencia tiene su propio HMAC y también entra en `schedule_content_hash` cuando el registro existe. Un sello v2 histórico, sin manifiesto, se verifica igual. Un sello v3 ya emitido se verifica con el mismo payload de antes.

## Cartilla importada

`import-bbs` y `POST /api/sessions/import-bbs` marcan `IMPORTED_BBS`. `aprobar-bbs` y `POST /approve-bbs` sellan con las mismas reglas. El plan de corte y el pedido siguen exigiendo cartilla `approved` con sello vigente. Un borrador con conciliación pendiente no sale como fabricación: el plan se niega y el pedido, si se previsualiza, lleva «BORRADOR — NO FABRICAR».

La figura 51 con solo A y B y longitud de corte se importa. No se inventan C ni D. Queda `GEOMETRY_REVIEW_REQUIRED`. Reconocer un WARNING no basta: `resolver-geometria` o `POST /resolve-geometry` registran que el ingeniero acepta esa longitud. Sin esa resolución no hay sello.

## Lo que no se hizo

No se inició la fase de varios usuarios, roles o proveedores. No se reinterpretó el edificio completo. No se debilitó el HMAC para que `sample_beam.dxf` salga aprobado: ese plano sigue teniendo vigas sin luz y estribos cuya cantidad no está escrita. La columna C-101, con 8#5 y H=2,80, sí concilia el longitudinal `#5` cuando el ingeniero acepta la propuesta. El resto del ejemplo no se aprueba solo.
