# Resultado de la prueba integral — CASA-DESPIECE-TEST-001

> Corrida del 2026-12-13, antes de corregir el intérprete. Este archivo es el historial de esa ejecución. La segunda corrida, con el intérprete ya corregido, está en `RESULTADO_SEGUNDA_PRUEBA_CASA.md`.

Modelo sintético. No apto para construcción, compra de acero ni fabricación.

La interpretación se ejecutó antes de abrir `05_VALIDACION/`. La cartilla maestra no alimentó el intérprete. No se modificó ningún DXF, ni la cartilla, ni el motor de DESPIECE para forzar coincidencias.

Fecha de la corrida: 2026-12-13. Mecanismos usados: `import_drawing`, `resolve_unit_scale`, `normalized_geometry`, `interpret_drawing` y `load_bbs_excel`.

## 1. Archivos procesados

| Archivo | Qué hizo DESPIECE |
|---|---|
| `01_ARQUITECTURA/planta_arquitectonica_m.dxf` | Importado e interpretado |
| `02_ESTRUCTURA/planta_estructural_mm.dxf` | Importado e interpretado |
| `02_ESTRUCTURA/detalles_refuerzo_sinteticos_mm.dxf` | Importado e interpretado |
| `06_VARIANTES_UNIDADES/test_units_{mm,cm,m,in,sin_unidades}.dxf` | Importados y normalizados, uno por uno |
| `03_DESPIECE/cartilla_maestra.xlsx` | Intento de importación BBS, después de la prueba ciega. Falló |
| `03_DESPIECE/cartilla_maestra.csv` | No hay lector CSV de cartillas |
| `05_VALIDACION/gold_truth_elements.json` | Solo comparación |
| `05_VALIDACION/gold_truth_element_bars.json` | Solo comparación |
| `05_VALIDACION/casos_prueba.json` | Solo comparación |
| `project.json`, `README.md` | Contexto del expediente |
| PNG, PDF y `04_FABRICACION/resumen_materiales_sintetico.json` | No procesados. No existe lector de PDF ni de PNG. El resumen de fabricación no se usó como entrada |

## 2. Funcionalidades que funcionaron

- Lectura DXF, capas, textos y unidades `$INSUNITS`.
- Planta arquitectónica en metros, factor 1000, fiable. 142 entidades, 32 textos. Ningún nombre de recinto se convirtió en viga, columna, losa o zapata.
- Planta estructural en milímetros, factor 1, fiable. Las 32 vigas miden 3600 mm. Los ejes miden 9600 mm y 24000 mm. Eso coincide con la retícula de 3.60 m descrita en el README, sin convertir el archivo como si estuviera en metros.
- Las 86 etiquetas `V01`–`V32`, `C01`–`C21`, `Z01`–`Z21` y `L01`–`L12` se reconocen como elemento. El id interno queda `V-01`, `C-01`, `Z-01`, `L-01`.
- Esas 86 propuestas no recibieron longitud ni barras. El plano solo trae la etiqueta. DESPIECE no inventó el despiece de la planta.
- Los ejes `A` `B` `C` y `1`–`7`, y las dos notas de «no apto para construcción», quedaron como texto no interpretado.
- Archivo sin unidades: factor ausente, geometría normalizada ausente, el número 5.8 no se convirtió a 5800 mm.
- Ninguna cartilla aprobada fue leída ni reescrita. Este expediente no trae sello.

## 3. Funcionalidades que todavía no existen

- Leer una cartilla cuya primera hoja no es la cartilla. El libro abre en `Inicio`. El importador solo mira la hoja activa y rechazó el archivo: «No se encontró encabezado de cartilla».
- Encabezados `Diámetro mm`, `A mm`, `Corte mm`, `Peso kg`. El lector espera `Diámetro`, `A` o `Corte`, sin el sufijo de unidad.
- CSV de cartilla (`marca,diametro_mm,figura,…`).
- Marcas `M001`–`M007` dentro de bloques INSERT con atributo `Bar_Mark`. Estos DXF no tienen bloques ni atributos de cartilla.
- Handle DXF en líneas y textos. Solo se guarda en un INSERT. La referencia cita handles (`8D`, `8C`, …) que el importador no conserva.
- Líderes. Este expediente no trae ninguno. La planta tampoco trae bloques que agrupen etiqueta y geometría.
- Notas de obra del tipo «4 barras longitudinales M001 Ø12» o «Estribo M002 Ø8 @150 mm». El parser no las ata al detalle y, al no tener id de elemento, las descarta.
- Diámetro métrico escrito `Ø12`. El catálogo tiene `12mm` y `#4`…`#11`. `Ø12`, `#12` y `12` no resuelven.
- Capas `S-VIGAS`, `S-COLUMNAS`, `S-ZAPATAS`, `S-LOSAS`, `S-EJES`, `D-ACERO`. La búsqueda de luces solo admite `VIGAS`, `COLUMNAS`, `ESTRUCTURA`, `ACERO` y `0`. Las 32 líneas de 3600 mm no llegan ni a candidatas.
- Figura de doblado leída de una polilínea o de un círculo. El detalle tiene 16 líneas de 1120 mm y 8 círculos de radio 8 mm. No se convierten en figura `00` ni `51`.
- Ejes, retícula `A-1` y dirección de la viga (longitudinal o transversal).
- PDF, PNG y el JSON de fabricación.

## 4. Errores de interpretación

La planta estructural identifica la etiqueta y se detiene. El error grave está en los detalles: una medida de concreto se leyó como acero.

| Texto del plano | Qué hizo el intérprete | Qué respalda el plano |
|---|---|---|
| `V01` … `L12` | Propuesta sin barras, sin longitud, en revisión | Solo la etiqueta. No hay diámetro ni longitud escritos junto al nombre |
| `DETALLE COLUMNA C1 - 250x250 mm` | Columna `C-1`, sección 2.50×2.50 m, **250 barras de `250mm`**, longitud supuesta **2.80 m**, ganchos en ambos extremos | 250×250 mm es la sección de concreto. `250mm` no está en el catálogo. 2.80 m es el default del programa, no del archivo |
| `4 barras longitudinales M001 Ø12 (sintético)` | Descartada. El parser ve cantidad 1 y diámetro `#12`, que tampoco está en el catálogo, y al no haber id de elemento la tira | El texto sí dice 4 barras Ø12 y la marca M001 |
| `Estribo M002 Ø8 @150 mm (sintético)` | Descartada. No entra como estribo | El texto sí dice estribo Ø8 a 150 mm |
| `DETALLE VIGA V1 - 250x350 mm` | Viga `V-1` sin barras, aviso de longitud ausente. El parser además lee 250×350 como 2.50×3.50 m y como 250 barras de `350mm`, pero no llega a emitirlas porque no hay luz | 250×350 mm es la sección |
| `4 barras longitudinales M003 Ø12` | Descartada | 4 barras Ø12, marca M003 |
| `ZAPATA Z1 - 1200x1200x300 mm` | Zapata `Z-1` de 12×12 m, **1200 arranques en L de 1.20×0.50 m** y diámetro `300mm` | 1200×1200×300 mm es la zapata. El L 1.20×0.50 m es un default |
| `Parrilla inferior M005 Ø12 - 9 barras por dirección` | Descartada | 9 barras Ø12 por dirección, marca M005 |

`C-1` y `Z-1` quedan en revisión por las advertencias de altura, ganchos y arranque. La revisión no borra esas barras falsas: siguen dentro de la interpretación.

Al pedir la cartilla, el motor se detiene. `despiece interpret` y la estación web llaman a `schedule_from_interpretation` y reciben `ValueError: Diámetro desconocido: '250mm'`. No hay `casa_detalles_refuerzo_propuesta.xlsx`. La estación responde HTTP 500 y en pantalla solo aparece un error de JSON (`Unexpected token 'I'...`). La interpretación sí se guardó en `salida_despiece/casa_detalles_refuerzo_interpretacion.json`.

## 5. Errores de asociación

No hubo asociación CAD ↔ cartilla, porque la cartilla no entró.

| Comprobación | Resultado |
|---|---|
| Importar `cartilla_maestra.xlsx` | Falló en la hoja `Inicio` |
| Marcas vinculadas a un handle o a un punto | 0 de 7 |
| Geometría de cartilla en el DXF (`Bar_Mark`) | 0 bloques |
| Líderes | 0 |
| Diámetros incompatibles evaluados contra la cartilla | No evaluado: no hubo filas importadas |
| Cantidades o longitudes comparadas marca a marca dentro del motor | No evaluado |
| Pares elemento–marca de la referencia | 151. Reconocidos por el intérprete: 0 |

Aunque la hoja `Cartilla` se leyera a mano, el vínculo seguiría sin existir: el plano no trae la marca `M001` junto a `C01`, y el índice de asociación solo une un INSERT con `Bar_Mark` o una coordenada guardada en la fila. Las capas `S-*` tampoco se ofrecen como candidatas.

## 6. Diferencias frente a la cartilla maestra

La hoja `Cartilla` tiene 7 marcas. El intérprete no produjo ninguna de ellas. Los pesos de abajo son los del libro, no un cálculo de DESPIECE.

| Marca | Ø mm | Figura | Corte mm | Cantidad | Peso kg | Elemento | Qué emitió DESPIECE |
|---|---:|---|---:|---:|---:|---|---|
| M001 | 12 | 00 | 3600 | 84 | 268.800 | Columna, 4 por elemento | Nada. El detalle falseó 250 barras de un diámetro inexistente y 2.80 m |
| M002 | 8 | 51 | 840 | 483 | 160.284 | Estribo de columna, 23 por elemento | Nada. La nota `@150 mm` se descartó |
| M003 | 12 | 00 | 4200 | 128 | 477.867 | Viga, 4 por elemento, incluye 2 anclajes de 300 mm | Nada. La luz dibujada es 3600 mm y no se adoptó. Los 300 mm de anclaje solo están en la cartilla |
| M004 | 8 | 51 | 1040 | 800 | 328.691 | Estribo de viga, 25 por elemento | Nada |
| M005 | 12 | 00 | 1120 | 378 | 376.320 | Parrilla, 9 por dirección | Nada. El DXF sí tiene 16 líneas de 1120 mm en `D-ACERO` y no las unió a M005 |
| M006 | 10 | 00 | 3520 | 228 | 495.407 | Losa, dirección X, 19 por panel | Nada |
| M007 | 10 | 00 | 3520 | 228 | 495.407 | Losa, dirección Y, 19 por panel | Nada |
| **Total** | | | | **2329** | **2602.777** | | **0 kg reconocidos** |

Diferencia de peso: 2602.777 kg de la cartilla contra 0 kg de una interpretación que no llegó a peso. Las dos barras falsas no tienen peso porque `250mm` y `300mm` no están en el catálogo.

`casos_prueba.json` pide «7 marcas y 106 elementos». La verdad-terreno trae **86 elementos** (21 columnas, 32 vigas, 21 zapatas, 12 paneles) y **151 filas** elemento–marca. 21+32+21+12 = 86, no 106. Esa diferencia está en el expediente, no en una cuenta de DESPIECE.

## 7. Resultados de las pruebas de unidades

El radio y el factor no se tocaron. Cada archivo se normalizó con su `$INSUNITS`.

La expectativa de `casos_prueba.json` es 5800 mm en los cuatro archivos con unidad. Los DXF no contienen esa misma magnitud.

| Caso | Unidad declarada | Longitud en el archivo | Radio del círculo | Normalizado | Esperado por el caso | Lectura |
|---|---|---:|---:|---:|---|---|
| UT-01 `test_units_mm.dxf` | mm, factor 1, fiable | 5.8 | 0.1 | **5.8 mm** | 5800 mm | El factor es correcto. El trazo mide 5.8 unidades, no 5800 |
| UT-02 `test_units_cm.dxf` | cm, factor 10, fiable | 58 | 1 | **580 mm** | 5800 mm | 58 cm son 580 mm |
| UT-03 `test_units_m.dxf` | m, factor 1000, fiable | 5800 | 100 | **5 800 000 mm** | 5800 mm | 5800 m no son 5.80 m |
| UT-04 `test_units_in.dxf` | pulgadas, factor 25.4, fiable | 147.32 | 2.54 | **3741.9 mm** | 5800 mm ± tolerancia | 147.32 in × 25.4. No es 5.80 m / 25.4 |
| UT-05 `test_units_sin_unidades.dxf` | sin unidad, factor nulo, no fiable | 5.8 | 0.1 | **sin `length_mm`** | no inferir 5800 mm; revisión | Cumplido en la geometría. No hay propuesta: los textos son `L=5.80 m` y `UNIT_TEST_unitless`, y el primero se deja fuera por ser solo una longitud |

Los cinco textos dicen `L=5.80 m`. Esa frase, aislada, se lee como 5.80 m y no se copia a la línea. No hay elemento estructural en esos archivos, así que no aparece una propuesta con `needs_review`. La protección queda en el registro de unidad: sin factor no hay geometría en milímetros.

Los números del archivo parecen 5.8 multiplicado por un factor distinto en cada variante (1, 10, 1000 y 25.4), no 5.80 m dividido hacia la unidad del dibujo. Forzar 5800 mm sería ignorar `$INSUNITS`. No se hizo.

En la planta arquitectónica el mismo mecanismo sí cuadra con el rótulo: la línea de 7.20 m queda en 7200 mm. En la planta estructural, la viga de 3600 unidades con unidad mm queda en 3600 mm, que es la retícula de 3.60 m.

## 8. Falsos positivos y falsos negativos

Contra `gold_truth_elements.json`, igualando `V-01` con `V01`:

| Medida | Resultado |
|---|---|
| Elementos de la planta con la misma familia (columna, viga, zapata, losa) | **86 / 86** |
| Elementos de la planta no vistos | **0** |
| Elementos de otra familia | **0** |
| Id literal igual al de la referencia (`V01` frente a `V-01`) | **0 / 86**. El parser inserta un guion |
| Viga longitudinal frente a transversal | No se distingue. Las 32 quedan como `viga` |
| Retícula `A-1`, coordenadas y handles | No se leen. Están en la referencia, no como atributos que el importador conserve |
| Barras de la referencia reconocidas | **0 / 151** |
| Diámetros correctos (`12mm`, `8mm`, `10mm`) | **0** |
| Longitudes de corte correctas | **0** |
| Cantidades correctas | **0** |

Falsos positivos, respaldados por una lectura equivocada del detalle y no por la referencia:

- `C-1`: 250 barras, diámetro desconocido `250mm`, tramo 2.80 m.
- `Z-1`: 1200 arranques en L de 1.20×0.50 m, diámetro desconocido `300mm`.

Falsos negativos que el plano sí escribe y el intérprete suelta:

- «4 barras longitudinales M001 Ø12».
- «Estribo M002 Ø8 @150 mm».
- «4 barras longitudinales M003 Ø12».
- «Estribo M004 Ø8 @150 mm».
- «Parrilla inferior M005 Ø12 - 9 barras por dirección».

La planta arquitectónica no produjo falsos elementos. Eso es un negativo correcto: ahí no hay refuerzo.

## 9. Lo que tiene que decidir el ingeniero

- Las 86 etiquetas de la planta no son un despiece. Falta sección, acero, figura y longitud en el propio rótulo.
- `C-1` y `Z-1` no se pueden aprobar. Las cantidades salen de la sección de concreto y de un default.
- La luz dibujada de una viga es 3.60 m. El corte M003 de la cartilla es 4.20 m porque suma anclajes que el plano no acota. No hay que sustituir una por la otra en silencio.
- `Ø12` no es, hoy, `12mm`. Hace falta una decisión de catálogo antes de aceptarlo.
- Los cinco DXF de unidades no son la misma pieza de 5.80 m. El rótulo `L=5.80 m` y el trazo discrepan. Hay que corregir el expediente o dejar constancia de que la expectativa de 5800 mm no está dibujada.
- Este paquete sigue marcado como no apto para construcción. Ningún resultado de esta corrida autoriza a fabricar.

## 10. Prioridades, por impacto

1. **Dejar de leer una sección como barras.** `250x250 mm` y `1200x1200x300 mm` no pueden crear cantidades ni diámetros. Es el único falso positivo que ya fabrica acero.
2. **Leer la nota de refuerzo que el detalle sí trae** y unirla al título del detalle (`C1`, `V1`, `Z1`): cantidad, `Ø`, marca `M00x`, estribo y separación. Hoy esas frases se descartan.
3. **Importar la cartilla real del libro:** elegir la hoja `Cartilla`, aceptar encabezados con unidad (`Diámetro mm`, `Corte mm`, `A mm`) y el CSV. Sin eso no hay asociación que medir.
4. **Guardar el handle** de líneas y textos, y poder vincular por id de elemento, no solo por un INSERT `Bar_Mark`. Este plano no usa bloques de cartilla.
5. **Admitir las capas `S-*` y `D-ACERO` como candidatas**, sin convertir la proximidad en luz. Las vigas de 3600 mm hoy ni siquiera se ofrecen al revisor.
6. **Registrar `Ø12` solo si el catálogo lo dice.** Mientras no esté, debe seguir en revisión y no colarse como `#12`.
7. **Conservar el id tal como está escrito** (`V01`) además del id normalizado (`V-01`), para poder comparar con una cartilla que usa el primero.
8. **Avisar cuando un texto `L=5.80 m` no coincida con la geometría ya normalizada**, sin cambiar el factor. Los archivos de unidades de este paquete son el ejemplo: el rótulo y el trazo no dicen lo mismo.
9. Ejes, sentido de la viga y figuras leídas del trazo quedan detrás de lo anterior. No cambian el acero falso que ya se está generando.

## Casos del expediente que no se pudieron ejecutar aquí

| Caso | Motivo |
|---|---|
| AS-01, AS-02, AS-03 | El propio caso dice «fixture pendiente». Esos DXF no están en el paquete |
| TR-02 | No hay cartilla aprobada ni sello en el expediente. No se alteró ninguna |
| UT-01 … UT-04 | Ejecutados. El resultado normalizado no es 5800 mm porque el trazo del archivo no mide eso en la unidad declarada |
| UT-05 | Ejecutado. No se infirieron 5800 mm |
