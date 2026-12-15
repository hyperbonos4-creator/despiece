# Segunda prueba — CASA_DESPIECE_TEST_001

Fecha: 2026-12-13. El informe anterior queda en `RESULTADO_PRUEBA_DESPIECE.md`. Esta corrida usa el intérprete ya corregido. No se modificó la verdad-terreno ni se alimentó al motor con la cartilla maestra.

La suite quedó en **266 passed**. Eso no cierra la evaluación. El criterio es el que sigue: no hay barras falsas, y lo que el plano no dice sigue en revisión.

## Comparación con la primera ejecución

| Caso | Primera | Segunda |
|---|---|---|
| `250x250 mm` | 250 barras de `250mm` | Sección 0,25×0,25 m. Cero barras. |
| `250x350 mm` | 250 barras de `350mm` | Sección 0,25×0,35 m. Cero barras. |
| `1200x1200x300 mm` | Arranque L 12,00×0,50 m, Ø300 mm | Planta 1,20×1,20 m y espesor 0,30 m. Cero barras. |
| Notas M001–M005 | Quedaron sueltas | Unidas a C-1, V-1 y Z-1. Sin longitud de corte. |
| Propuesta sin longitud | `needs_review` falso en metadatos de V-1, aunque la propiedad lo bloqueaba | Metadatos y propiedad en verdadero. Confianza `low`. |
| Diámetro desconocido | HTTP 500 y error de JSON en la estación | HTTP 400, código `INTERPRETATION_REQUIRES_CORRECTION`. |
| Excel (hoja activa `Inicio`) | No importaba | 7 marcas desde la hoja `Cartilla`. |
| CSV | No admitido | Las mismas 7 marcas. |
| Cartilla desde el detalle | No se generó (`250mm`) | Borrador: 0 marcas, 0 kg, sello vacío, `fabrication_allowed` falso. |
| Planta estructural | 86 elementos, 0 barras, revisión verdadera | Igual: 32 vigas, 21 columnas, 21 zapatas, 12 losas. |
| Planta arquitectónica | 0 propuestas | 0 propuestas. |

## Defectos corregidos

- Una cota de sección ya no fabrica cantidad ni diámetro.
- `250 mm` se convierte a 0,25 m. No se lee como 2,50 m.
- `Ø12` es el código de catálogo `12mm`. `H16` sigue distinto de `16mm`.
- La altura 2,80 m, la sección 0,30×0,40 m y el arranque L viven en `suggested_*`. No ocupan el campo medido y no crean barra.
- Si falta la luz, el estribo o el corte, `needs_review` queda en verdadero en metadatos y en la propiedad.
- La nota se une al único título que comparte su X, con tolerancia de 1 unidad de dibujo.
- El Excel busca el encabezado en todas las hojas y prefiere `Cartilla`. El CSV usa el mismo contrato. El sufijo `mm` del encabezado no vuelve a convertir la cifra.
- Líneas y textos guardan `handle` en `metadata.source_handles`.
- La estación muestra el detalle: 3 elementos, 0 barras, 0 kg, revisión obligatoria. La petición responde 200.

## Defectos pendientes

No se corrigen en esta evaluación.

1. **Z-1 se contradice.** Reconoce la parrilla M005 y, a la vez, avisa «No se detectó refuerzo en la anotación de zapata». La parrilla no se convierte en barra, pero el segundo aviso sobra.
2. **V-1 avisa que asigna barras inferior/superior por orden.** No se creó ninguna barra. El aviso describe un paso que no ocurrió.
3. **C-1 dice que falta la altura o la sección.** La sección 0,25×0,25 m sí está medida. Lo que falta es la altura.
4. **La asociación solo mira X.** No hay límite vertical: una nota muy por debajo del único título de esa X se une igual. Si dos títulos comparten X, la nota no se asigna. La rotación no se usa. Es seguro frente al cruce, y flojo frente a una nota lejos en Y.
5. **Identificador repetido.** Dos columnas `C1` en X distintas conservan cada nota en su columna, pero las dos propuestas se llaman `C-1`. En la API, el índice por `element_id` se queda con la última.
6. **La planta no trae acero.** Las 86 etiquetas siguen sin longitud ni diámetro. Las capas `S-*` no son candidatas a luz. Eso no se cambió para forzar un resultado.
7. **M006 y M007 solo están en la cartilla.** El plano de detalles no los escribe. No se copiaron al despiece.
8. **El expediente de laboratorio sigue inconsistente.** `casos_prueba.md` habla de 106 elementos y la verdad-terreno trae 86. Los DXF de unidades no dibujan la misma luz de 5,80 m. No se editaron para mejorar la cifra.

## Pruebas

| Prueba | Resultado |
|---|---|
| `tests/test_casa_acceptance.py` | Aprobada. Sin acero falso, cinco notas, cartilla Excel y CSV, error 400. |
| `tests/test_detail_association.py` (10) | Aprobada. Ver la sección de asociaciones. |
| Estación del detalle, puerto 8023 | HTTP 200. 3 elementos, 0 barras, 0 kg, revisión obligatoria. |
| CLI de los tres planos | Misma lectura que la API en elementos, barras y revisión. |
| Aceptar todos sobre el detalle | La API no acepta C-1, V-1 ni Z-1. Siguen en `pending`. |
| Suite completa | **266 passed**, 1 aviso de Starlette. No es el criterio de cierre. |

## Asociaciones entre detalles

Regla que usa el sistema: una nota de refuerzo se une solo si **exactamente un** título de elemento comparte su X de inserción, con tolerancia de 1 unidad de dibujo. No usa la Y, la rotación ni el orden de las entidades. Si hay dos títulos en esa X, la nota queda en `unmatched_annotations`.

| Caso | Qué se comprobó | Evidencia |
|---|---|---|
| Dos columnas, notas distintas | M001 queda en C1 y M003 en C2. | Misma X de inserción. |
| Dos vigas próximas (0,4 u) | Cada nota queda en su viga. | X distinta, dentro de la tolerancia solo de la suya. |
| Notas en columnas visuales distintas | La nota de la segunda columna no salta a la primera. | X de inserción. |
| Texto rotado 90° | Sigue la X de inserción, no el ángulo. | `insert` y `rotation` del TEXT. |
| Textos separados en vertical | Una nota baja no salta a la otra columna. | La Y no se consulta. |
| Título y nota en distinto orden | El orden de las entidades no cambia el dueño. | Misma X. |
| Nota sin título | No se crea elemento. | Queda en `unmatched_annotations`. |
| Nota entre dos títulos a 0,4 u | No se asigna a ninguno. | Dos candidatos en la tolerancia. |
| Dos títulos en la misma X | La nota no se asigna. | La regla exige un único título. |
| Dos `C1` | Cada nota se queda en su columna. Las dos propuestas se llaman `C-1`. | X distinta; el id se normaliza igual. |

Ninguna de estas notas terminó en el otro elemento.

## Propuestas incompletas

La misma regla vale en CLI, API y estación: sin longitud de corte no hay barra, `needs_review` es verdadero, la confianza es `low` y aceptar todos las deja en `pending`.

### C-1 — columna 250×250 mm

| Campo | Valor |
|---|---|
| Confirmado | `width_m` 0,25, `depth_m` 0,25, estribado cada 0,15 m |
| Sugerido | `suggested_height_m` 2,8. Supuesto `height_suggested_2.8` |
| Faltante | Altura medida y longitud de las 4 barras M001 |
| Reconocido | M001, 4, `12mm`, longitudinal. M002, `8mm`, estribo, cada 0,15 m |
| Handles | `3A`, `3B`, `3C` |
| Barras | `[]` |
| Confianza / revisión | `low` / verdadero |
| Aviso pendiente | El texto dice que falta la altura o la sección. La sección sí está. |

### V-1 — viga 250×350 mm

| Campo | Valor |
|---|---|
| Confirmado | `width_m` 0,25, `height_m` 0,35 |
| Sugerido | Nada. `assumptions` vacío |
| Faltante | Luz y longitud de M003 |
| Reconocido | M003, 4, `12mm`. M004, estribo `8mm`, cada 0,15 m |
| Handles | `43`, `44`, `45` |
| Barras | `[]` |
| Confianza / revisión | `low` / verdadero |
| Aviso pendiente | Dice que asigna barras por orden. No se creó ninguna. |

### Z-1 — zapata 1200×1200×300 mm

| Campo | Valor |
|---|---|
| Confirmado | `a_m` 1,2, `b_m` 1,2, `thickness_m` 0,3, `both_ways` verdadero |
| Sugerido | Nada |
| Faltante | Longitud de corte de la parrilla |
| Reconocido | M005, 9 por dirección, `12mm`, inferior |
| Handles | `57`, `58` |
| Barras | `[]` |
| Confianza / revisión | `low` / verdadero |
| Aviso pendiente | También dice que no detectó refuerzo. M005 sí está reconocida. |

### Planta

V-01, igual que las otras 85: `width_m` nulo, `length_m` nulo, `suggested_width_m` 0,3, `suggested_height_m` 0,4, barras vacías, confianza `low`, revisión verdadera. Las 86 tienen handle. Ninguna es aprobable.

La cartilla propuesta del detalle (`salida_segunda/casa_detalles_segunda_propuesta.json`):

- `status`: `draft`
- `marks`: `[]`
- `total_bars`: 0
- `total_weight_kg`: 0
- `approval_seal`: vacío
- `fabrication_allowed`: falso
- `document_status`: `BORRADOR — NO FABRICAR`

## Importador

La hoja activa sigue siendo `Inicio`. El lector usa `Cartilla` (fila de encabezado 4; las tres primeras son título y advertencia).

| Marca | Ø | Fig | A | B | Corte mm | Cant. | Peso kg | Tipo |
|---|---|---|---|---|---|---|---|---|
| M001 | 12mm | 00 | 3600 | — | 3600 | 84 | 268,8 | COLUMNA |
| M002 | 8mm | 51 | 170 | 170 | 840 | 483 | 160,284444 | COLUMNA |
| M003 | 12mm | 00 | 4200 | — | 4200 | 128 | 477,866667 | VIGA |
| M004 | 8mm | 51 | 170 | 270 | 1040 | 800 | 328,691358 | VIGA |
| M005 | 12mm | 00 | 1120 | — | 1120 | 378 | 376,32 | ZAPATA |
| M006 | 10mm | 00 | 3520 | — | 3520 | 228 | 495,407407 | LOSA |
| M007 | 10mm | 00 | 3520 | — | 3520 | 228 | 495,407407 | LOSA |

Esos valores coinciden con las filas de datos de la hoja. El CSV trae las mismas marcas, diámetros, figuras, cortes y cantidades. El peso de M002 en el CSV está redondeado a 160,285; el Excel conserva 160,284444. Cada archivo se lee solo. Esos cortes no se escribieron en las propuestas del plano.

Tres procedencias, separadas:

- **Plano:** sección, diámetro, cantidad o espaciamiento, y el handle. Sin corte.
- **Cartilla:** las siete marcas, con corte, cantidad y peso. No rellena el plano.
- **Corrección del ingeniero:** no hubo ninguna en esta corrida. Un borrador de corrección seguiría siendo otro expediente; no afloja un sello.

## Verdad-terreno, después de la lectura ciega

La comparación se hizo cuando `salida_segunda/` ya estaba escrito.

| Referencia | Lectura ciega |
|---|---|
| 86 elementos | 86 en la planta. Familias: 21 columnas, 32 vigas, 21 zapatas, 12 losas. Los 86 identificadores coinciden al quitar el guion (`V-01` y `V01`). |
| 151 filas elemento–marca | No están dibujadas. El detalle reconoce 5 notas, no 151 barras. |
| M001–M005 con corte y cantidad de obra | El plano trae diámetro, cantidad o espaciamiento. El corte queda solo en la cartilla. |
| M006 y M007 | Solo en la cartilla. El detalle no tiene notas de losa. |
| Cantidad 23 de estribos por columna | No se copia. M002 queda sin cantidad. |

Queda para el ingeniero: la altura de C-1, la luz de V-1, el corte de las cinco notas, y las 151 relaciones de la cartilla que el DXF no escribe.

## Evidencia de que no hay barras falsas

- Búsqueda en las propuestas del detalle y de la planta: ninguna barra, y ningún diámetro `250mm` ni `300mm`.
- La cartilla del detalle tiene 0 marcas y 0 kg.
- La estación (puerto **8023**, código de esta corrida) muestra 3 / 0 / 0 kg y revisión obligatoria. La captura vieja `03_detalles_estacion.png` es el error 500 de la primera corrida; no describe este estado.
- `Aceptar todos` no cambia esas tres propuestas a aceptadas.

## Archivos

Interpretación y cartilla de esta corrida:

- `salida_segunda/casa_detalles_segunda_interpretacion.json`
- `salida_segunda/casa_detalles_segunda_propuesta.json`
- `salida_segunda/casa_detalles_segunda_propuesta.xlsx`
- `salida_segunda/casa_estructural_segunda_interpretacion.json`
- `salida_segunda/casa_estructural_segunda_propuesta.json`
- `salida_segunda/casa_arquitectura_segunda_interpretacion.json`

Capturas de esta corrida, servidor `127.0.0.1:8023`:

- `capturas/04_segunda_detalles_estacion.png`
- `capturas/04_segunda_detalles_visor.png`
- `capturas/05_segunda_estructural_estacion.png`

## Cierre

Los falsos positivos de la primera corrida no volvieron. Una propuesta sin longitud no es una barra aprobable. La información que el plano no trae sigue en revisión. No se abre otra etapa de funciones mientras esos avisos contradictorios, el límite vertical de la asociación y las 151 relaciones sigan abiertos.
