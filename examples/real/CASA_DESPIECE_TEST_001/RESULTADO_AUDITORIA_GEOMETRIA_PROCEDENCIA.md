# Auditoría de geometría y procedencia

Diagnóstico sobre `b27060c`, corrección en la misma rama. No se tocó la verdad-terreno, el solver de corte ni el payload de los sellos v2 y v3. Los informes anteriores siguen en esta carpeta.

## Diagnóstico

1. `schedule_content_binding()` cubría marca, diámetro, figura, corte, cantidad, elementos y traza, y no los tramos, el orden, los ángulos ni los ganchos. `geometry_baseline()` solo fotografiaba tramos y corte de la figura 51.
2. `figure_snapshot()` guardaba código, tramos en milímetros y corte. Una resolución firmada seguía válida si cambiaba el gancho o el ángulo.

Reproducción con la CLI, mismo secreto en la importación y en la aprobación:

- `1001.SDI`, figura 11 marca 34: A 0,35 m, B 11,65 m, corte 11,975 m. B pasa a 12,05 m y el corte no se toca. La huella no cambiaba y `aprobar-bbs --acknowledge-warnings` sellaba.
- La misma cartilla, figura 21 marca 02: A 0,6, B 9,6, C 0,6, corte 10,735. Pasa a A 0,9, B 9,3, C 0,6. La aprobación también sellaba.
- `cartilla_maestra.xlsx`: M002 y M004 en revisión. Gancho final 90, `resolver-geometria` en ambas, luego gancho 180 y ángulo 135. La resolución seguía válida y la aprobación pasaba.

## Corrección

`canonical_geometry()` es la única representación: figura, tramos, orden, ángulos, ganchos y radio de doblado cuando la figura lo trae. La fila canónica añade corte, diámetro, cantidad, identidad de fila, elementos y traza CAD. Procedencia, resolución y conciliación leen esa forma.

Al importar se congela `imported_document` dentro del HMAC, junto con el SHA-256 del archivo cuando el archivo está disponible. Esa foto no se reescribe. Si la geometría viva difiere, hace falta `corregir-geometria` (responsable, motivo y evidencia). Reconocer un WARNING no basta. Cambiar diámetro, cantidad, peso o handles sigue siendo `PROVENANCE_TAMPERED`.

La resolución de la figura 51 firma la misma geometría, la fila (`row_id`) y la cartilla. Otra fila con la misma marca comercial no queda cubierta. Un gancho o un ángulo distinto deja la resolución pendiente.

## Pruebas

Suite después del cambio: **395 passed**, 0 omitidas. Ruff en `src`, `tests` y `scripts`: 0.

| Caso | Resultado |
|------|-----------|
| A | Figura 11, B de 0,50 a 0,90. La verificación sigue elegible al reconocer el aviso. La aprobación sale `GEOMETRY_CORRECTION_REQUIRED`. |
| B | Figura 21 con tramos cambiados. Exige corrección verificable. |
| C | Figura 51 resuelta con gancho 90. Al pasar a 180 la resolución deja de valer (`GEOMETRY_REVIEW_REQUIRED`). |
| D | Mismos tramos, ángulo de 90 a 135. La resolución queda inválida. |
| E | Gancho inicial de 90 a 180. La resolución queda inválida. |
| F | Gancho final de 90 a 180. La resolución queda inválida. |
| G | Figura 21, A/B redistribuidos y la suma de tramos igual. La secuencia cambia y la aprobación no pasa. |
| H | Dos filas `M2`. La resolución de `M2::fila-1` no cubre `M2::fila-2`. Copiarla y cambiar el `row_id` tampoco. Sin `--row`, la marca repetida se rechaza. |
| I | Geometría cambiada después del sello: la verificación queda `BLOCKED` (`approval.stale`) y la exportación aprobada se niega. |
| J | Corrección con responsable, motivo y evidencia. La aprobación pasa. La foto importada sigue con B = 0,50; la barra viva queda en 0,90. |
| K | Un BBS recién aprobado verifica el sello v2. El payload v3 solo añade `reconciliation_manifest_hash`. Una cartilla sin procedencia, como las históricas, sigue pasando `assert_provenance`. |

Las dos reproducciones de `1001.SDI` y la de `cartilla_maestra.xlsx` quedan como pruebas. En la casa, volver a resolver el gancho de 180 no alcanza: sin corrección la aprobación sigue en `GEOMETRY_CORRECTION_REQUIRED`. `import-bbs` de `1001.SDI` guarda el SHA-256 del archivo.

## Límite que queda

El modelo `RebarFigure` no tiene radio de doblado. La forma canónica lo incluye solo si la figura lo trae. El sello v2/v3 no se amplió: firma la evidencia de aprobación, incluido el hash tomado en ese momento. Un cambio posterior no altera ese payload; la cartilla deja de verificar porque el hash vivo ya no coincide. Una procedencia anterior, sin `imported_document`, no admite esta corrección: hay que volver a importar. La estación sigue ofreciendo el botón de aceptar el corte; la corrección está en `corregir-geometria` y en `POST /api/sessions/{session_id}/correct-geometry`. `review-apply` por CLI arma una cartilla nueva y no siempre tiene la ruta del plano, así que ese registro puede quedar sin hash de archivo. `import-bbs` e `interpret`, cuando el archivo está, sí lo guardan.
