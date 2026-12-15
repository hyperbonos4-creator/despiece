# DESPIECE 1.0 — expediente de cierre de las Fases 1, 2 y 3

Fecha de la decisión: 2026-12-03. Alcance congelado: el comportamiento ya probado por la suite. Fase 4 no se inicia con este documento.

Este expediente reúne las tres entregas de cierre en un solo lugar: aceptación de las Fases 1 y 2, cierre de la Fase 3, e informe de lo que un archivo externo puede y no puede hacer. No es un acta de fabricación industrial.

## 1. Decisión

| Fase | Decisión |
|------|----------|
| 1 Núcleo | Cerrada. La puerta de `PHASE_1_SPEC.md` §10 está cumplida, salvo «corpus Colombia adicional», que esa misma spec declara que no bloquea. |
| 2 Visor | MVP cerrado (ZIP 10, auditoría R1–R9) y ampliado a estación de trabajo. |
| 3 Corte | Cerrada en el alcance de `PHASE_3_SPEC.md` §8. El validador independiente del plan (F3-1) queda después de este cierre. La prueba de laboratorio P15 está en la sección 7. |
| 4 Plataforma | Sin iniciar. |

La validación con una planta real (longitudes comerciales de esa planta, orden de fabricación, remanentes reales) es una aceptación operativa aparte. No reabre las tres fases y no autoriza a decir que el programa está validado para fabricar.

## 2. Evidencia de la Fase 1

Regresión oficial: `examples/real/1001.SDI` junto con `examples/real/dxf/uk_sample.dxf`.

| Dato | Valor |
|------|--------|
| Marcas / barras / elementos | 80 / 4.260 / 5 |
| Peso declarado / calculado | 22.972,50 kg / 22.964,78 kg |
| Diferencia | 7,72 kg |
| `verificar` de la pareja DXF + SDI | `REVIEW_REQUIRED` |

Esa diferencia no se aprueba sola. Hace falta la acción del ingeniero.

Incidencia de compatibilidad, fuera de la puerta de cierre: `C1-Type-1-BBS.xls` (Engco, BS 8666:2005, cinco marcas de la columna C1-Type 1) tiene columnas de tipo de acero (`T`) y de diámetro (`12`, `25`, `32`). `import-bbs` toma la letra T como diámetro y se detiene con «Diámetro desconocido: 'T'». No se corrige en este cierre. Entra en 1.0 solo si se decide ampliar el lector de columnas.

## 3. Evidencia de la Fase 2

La prueba de enlace con `uk_sample.dxf` supera el 95 % y el visor no modifica una cartilla aprobada.

Abrir un DWG no significa leer su cartilla. Estos archivos se visualizan y `import-bbs` devuelve 0 filas, porque el acero está dibujado como líneas y textos:

| Archivo | Qué muestra el visor |
|---------|----------------------|
| DXF de viga, losa y losa de puente (NX Structural) | Capas y entidades; la tabla de barras es texto suelto |
| `qstoolblock.dwg` (CADTutor) | 34 capas, 34.990 entidades, 1.938 textos |
| Tres DXF de Rebar-Takeoff | Anotaciones sintéticas, no una cartilla |

Quedan fuera del MVP: interpretar un dibujo sin datos de barra, cargar referencias externas y el comparador de revisiones `compare/`.

## 4. Evidencia de la Fase 3

La puerta vigente es `PHASE_3_SPEC.md` §8, toda marcada:

- Rechaza cartilla no aprobada, obsoleta o con sello inválido.
- Plan por diámetro, con kerf, aprovechamiento y desperdicio.
- No modifica la geometría aprobada.
- Prueba sintética de barras de 12 m y prueba de la cartilla UK aprobada.
- Excel, PDF, CSV y JSON del plan de corte.
- Solver exacto en una instancia pequeña y heurística con varias longitudes comerciales.

`output/TORRE_PARQUE_DEMO` recorre verificación, aprobación de prueba y los dos solvers. El DWG de Torre Parque es arquitectónico (16.567 entidades, 0 marcas). El rótulo sigue siendo «NO VÁLIDO PARA FABRICACIÓN». No es el acero de ese edificio.

### Una sola lectura del validador F3-1

`PHASE_3_SPEC.md` §11 y `ROADMAP.md` decían a la vez que las ampliaciones no cambian el cierre y que F3-1 era «Obligatoria» (en la leyenda: hay que tenerla antes de cerrar la fase). Prevalece la sección 8. F3-1 pasa a «Posterior al cierre 1.0»: es el primer trabajo permitido después de congelar, solo lee el plan y no toca el solver. El anidado en dos dimensiones no forma parte de esta fase. El inventario de retazos sigue en Fase 4 como propuesta futura.

## 5. Qué acepta y qué no acepta un archivo de fuera

| Entrada | Resultado observado |
|---------|---------------------|
| `1001.SDI` y `uk_sample.dxf` | Importa, vincula, verifica y puede seguir hasta el plan si se aprueba |
| `UK_BBS_Format_02.xls` | 26 marcas y 807 barras; `verificar` bloquea (5.040 kg declarados, 2.239,9 kg calculados) |
| `UK_BBS_Format_03.xls` | Rechaza las marcas 09 y 11 por geometría incompleta |
| Cartilla Engco | Incidencia de la sección 2 |
| Planos PDF (IDU Alameda, Regiotram: 84 láminas, Balado, Polokwane) | No son entrada del motor. DESPIECE no lee PDF |
| DWG o DXF sin cartilla estructurada | Solo visor |
| Plantilla BS 8666 normalizada (P15) | Importa 6 marcas y 182 barras, reconoce 2 avisos, aprueba en laboratorio y exporta el plan. Sección 7. No trae plano. |

No hay, en lo descargado, un expediente público con plano editable, cartilla vinculada, cantidades independientes y condiciones de una planta. La plantilla P15 no cubre ese hueco. Esa ausencia no reabre el cierre funcional.

## 6. Lo que este cierre no cambia

- RC3 permanece intacta: solver, sello HMAC y exportadores siguen como estaban.
- La suite de referencia está en 224 pruebas pasadas. La prueba añadida comprueba que la figura de origen 00 permanece junto al código interno 01.
- 98 hallazgos de Ruff siguen como deuda de estilo.
- El SHA-256 del ZIP del programa se calcula después de incluir este documento y se anota en la entrega, no dentro del ZIP: escribirlo aquí cambiaría el propio hash.
- Fase 4 espera una decisión distinta de este cierre.
- Las dos limitaciones de la sección 7 siguen abiertas. Este expediente las registra; no las cierra en el código.

## 7. Evidencia de laboratorio P15 — plantilla BS 8666

Auditoría del expediente: 2026-12-03. Es una plantilla de demostración, no una obra. El rótulo del ensayo sigue siendo «NO VÁLIDO PARA FABRICACIÓN». RC3 permanece intacta.

Referencia conservada, las dos copias con los mismos bytes:

| Copia | Ruta |
|-------|------|
| Descargada y auditada | `C:\Users\Hide\Downloads\P15_BS8666_expediente.zip` |
| Escritorio | `C:\Users\Hide\Desktop\P15_BS8666_expediente.zip` |

27.656 bytes, 11 archivos, SHA-256 `D5E224DFD1CFE83E15B65A48F1EFE26E2D0C3C6680DA27BDDCF855C7E34697EE`. El paquete anterior de ocho archivos (`3623F113F405E56A77C8A73CB9A50852DD7C4CD806B1B282B79FF4439A6B1F48`) queda como estaba. La clave HMAC no está en ninguno de los dos.

### Cadena documental

| Paso | Resultado |
|------|-----------|
| Importación | 6 marcas, 182 barras, 573,25 m. Peso calculado por la tabla interna: 666,47 kg. No es un peso certificado del proyecto. |
| Verificación inicial | `REVIEW_REQUIRED`. `report_hash` `4b026c544fc2be23a7e45614070e1782a13ec4bd8ee3a318a81b1717fb181834`. |
| Reconocimiento | `verificacion_reconocida.json`. Estado `pass`. 11 PASS y 2 WARNING. Los avisos siguen siendo `geom.cut_vs_legs` (marca 03, figura 51) y `weight.per_mark`. |
| Vínculo con la aprobación | `approval_verification_hash` `2c8d79a405088d01a01c4c870ef4ff7663f40865916d6096382e767dae75acf2`, igual al `report_hash` del informe reconocido. |
| Cartilla | `approved`. Revisor: Laboratorio P15. `approval_content_hash` igual al `schedule_hash` `dee65c7f2f86178bd5c4ed96186828c21359ceacc8b80164d2527d09b84784b7`. |
| Sello registrado | `17e0313e6dc4c090ce62953a1b3af5fce17625c7edb151d31cd44015e5620254`. |

### Plan y balance

58 barras comerciales de 12 m, kerf 3 mm, remanente mínimo 500 mm. Para esta demanda el número coincide con el mínimo de empaquetamiento por diámetro: 14, 29, 5, 4 y 6. El balance longitudinal cierra: 696 m = 573,25 m de piezas + 0,372 m de kerf + 122,378 m de remanentes. El de masas también: 903,144 kg = 666,470 kg útiles + 236,343 kg de remanentes + 0,331 kg de kerf. El scrap clasificado es 0 porque cada remanente supera el mínimo; el menor medido es 957 mm. El kerf queda contado aparte.

Los cuatro entregables, vinculados por `MANIFIESTO_ENTREGABLES.txt` al mismo `schedule_hash`:

| Archivo | SHA-256 |
|---------|---------|
| `Plan_de_Corte.xlsx` | `4C15461FE9426EEC619F94BB6EE59322D23A69BDA17E5A67DE0E93D60E160FDC` |
| `Plan_de_Corte.pdf` | `3D2D2FBD7C16D6AB08E1F50DF3EA32F112615EA1D7E7818B7221A0992CB46F4B` |
| `Plan_de_Corte.json` | `069C8A82E0DAEB84119C1760D0D2EB8DDFC2021F17A4DCE65BC5CF1CDB37F8B8` |
| `Plan_de_Corte.csv` | `A9477D17CB7AA583B92B3D96AA502D0787F7D47FF733BCFFA9F0FC111EB01EE0` |

El JSON lleva el identificador completo. El Excel lo escribe truncado. El CSV y el PDF no lo imprimen. `approval_artifact_hashes` de la cartilla está vacío: la relación de los cuatro archivos es el manifiesto externo, no el sello.

### Lo que esta prueba deja cerrado y lo que sigue abierto

La cadena de esta plantilla queda documentalmente cerrada: integridad del paquete, reconocimiento de los dos avisos, vínculo verificación–aprobación, vínculo cartilla–plan, conciliación de las cuatro exportaciones y balance de material.

Siguen abiertas, y RC3 no se modifica para cerrarlas:

| Limitación | Estado |
|------------|--------|
| Figura 00 en un plan aislado | Las marcas 01, 05 y 06 conservan `shape 00` en la descripción, la nota y el `source_ref`. Su `figure.code` interno es `01`, el código de barra recta del catálogo. En BS 8666 el 01 es una longitud comercial de stock; aquí no lo es: los cortes siguen en 6,450 m, 4,800 m y 6,200 m. Los cuatro entregables identifican el corte por marca y longitud. En el CSV, `01×1@6.45m` es la marca 01. Un plan separado de la cartilla no recupera el 00. Viajan juntos la cartilla aprobada y `NOTA_FIGURA_00.txt`. |
| HMAC sin la clave | El sello y los hashes de contenido están registrados. El expediente no permite comprobar el HMAC: la clave de laboratorio permanece fuera. Esa exclusión se conserva. |
