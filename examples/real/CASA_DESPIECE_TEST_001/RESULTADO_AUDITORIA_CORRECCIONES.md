# Resultado — correcciones de la auditoría externa

Master estaba en `fdf3850`, el mismo árbol que el snapshot auditado (solo cambian los finales de línea). No había un H4 previo que rehacer. La verdad-terreno y las cartillas históricas no se modificaron.

La suite pasa de 312 a **381 passed**. `cli.py` pasa de 35 % a 66 % de cobertura. Ruff, sobre `src`, `tests` y `scripts`, queda en cero.

| # | Defecto | Causa | Corrección | Prueba |
|---|---|---|---|---|
| 1 | Sellar con especificaciones `UNRESOLVED` al quitar el marcador de las notas | `assert_can_seal` miraba el texto de las notas y, sin el marcador, no veía el manifiesto pendiente | El manifiesto manda. `approvable` falso o cualquier `UNRESOLVED` bloquea. Las notas no autorizan | `tests/test_h4_audit.py` A, C, D |
| 2 | Manifiesto ajeno, o ninguno, y la cartilla derivada se sellaba como BBS v2 | No había `origin_type`. El camino BBS se infería del contenido | Registro de procedencia firmado, asignado al crear. Derivada exige interpretación y conciliación actuales. Manifiesto de otra cartilla o sesión se rechaza. v2 y v3 emitidos se verifican igual | `tests/test_h4_audit.py` B, E, F, K, L |
| 3 | Dos correcciones: ganaba la primera válida | `_correction_status` salía en el primer valor que coincidía | Correcciones con `status` y `supersedes`. Dos activas incompatibles → `UNRESOLVED`. El historial queda en el manifiesto | `tests/test_h4_audit.py` G2, H, I |
| 4 | `e=15 #4 @20` contaba 15 barras; `Z-1` tomaba el «1» como cantidad; C-101 no conciliaba | El grupo opcional de cantidad se comía el espesor o el índice del elemento. El rol `unknown` no usaba el respaldo `longitudinal` | La cantidad solo va pegada al diámetro. El espesor y la sección se tapan. `unknown` no es un rol. C-101 `#5` concilia si se acepta | `tests/test_parsing_audit.py` |
| 5 | `GET /corte?session=../x` leía un `session.json` fuera de la carpeta | El id se concatenaba al path | El id solo admite letras, dígitos, `_` y `-`, y el path resuelto tiene que quedar dentro de la carpeta | `tests/test_h1_audit.py` H1-17 |
| 6 | No había camino de ingeniero desde un BBS real sin Python | `POST /api/sessions` solo aceptaba DXF/DWG | `import-bbs` ya existía; se añaden `resolver-geometria`, `aprobar-bbs`, `POST /api/sessions/import-bbs`, resolución y aprobación en la estación, y el plan de corte de esa sesión | Rutas en `docs/API.md` y comandos en `docs/CLI.md` |
| 7 | Estribo 51 con A, B y longitud de corte se rechazaba entero | `bars_from_rows` exigía cuatro tramos y abortaba el archivo | Se importa con la longitud de la cartilla, marcada `REVIEW_REQUIRED`, sin inventar C/D. El resto de figuras sigue estricto. `test_casa_acceptance` comprueba que la cartilla se produce | `tests/test_casa_acceptance.py` |
| 8 | Trece errores de CLI imprimían traza; dieciséis casos fallaban | Excepciones de ezdxf, ZIP y JSON salían sin capturar. Un SDI o CSV vacío se daba por importado | Mensaje de una línea y código de salida. Archivo sin filas es error. Figura 51 sale con código 3 (`REVIEW_REQUIRED`) | Campaña CLI; `despiece.cli.main` |
| 9 | API: recorrido de directorios y falta de ruta BBS | El mismo id de sesión, y no había ruta de cartilla | Ids validados. `POST /api/sessions/import-bbs` | `tests/test_h1_audit.py` H1-17 y H1-18 |
| 10 | Laboratorio H1 y corrida ciega | El caso TR-01 decía 106 y los DXF de unidades no medían 5,80 m. No había corredor ni el informe de este nombre | Caso a 86, DXF regenerados, AS-01..03, `scripts/correr_casa_ciego.py`, este informe y el de interpretación | `tests/test_h1_audit.py` |
| 11 | Ruff con hallazgos | Líneas largas, `str+Enum`, defaults de Typer/FastAPI | `ruff check src tests scripts` en cero. Donde se deja un aviso, el `# noqa` dice por qué. Typer y FastAPI ignoran B008 en su archivo, porque el default tiene que ser la llamada | `.github/workflows/ci.yml` |
| 12 | Sin CI | No había workflow | `.github/workflows/ci.yml` corre ruff y pytest, con Chromium para Playwright | el propio workflow |

## sample_beam y el plan de ejemplo

`review-apply` de `sample_beam.dxf` con `--auto-accept-high` sigue en código 1. Nada de ese plano es confianza alta: hay vigas sin luz y cantidades de estribo que el texto no da. Aprobarlo exigiría convertir la separación en cantidad o inventar la luz. No se hizo. La columna C-101, ella sola y aceptada por el ingeniero, ya no queda `UNRESOLVED` en el `#5`.

## Segunda pasada

Quedaban cuatro huecos. Se cerraron así:

1. Borrar `origin_type`, el registro firmado, el manifiesto y el marcador de las notas ya no sella. Una aprobación nueva exige procedencia HMAC grabada al crear la cartilla (`schedule_from_rows` o `schedule_from_interpretation`). No hay migración silenciosa: un JSON anterior, sin ese registro, queda marcado `PROVENANCE_REQUIRED` y hay que volver a importar el archivo de origen. Los sellos v2 y v3 ya emitidos se siguen verificando; esa verificación no crea un sello nuevo.
2. La figura 51 incompleta se decide por el código y los tramos, no por el texto `GEOMETRY_REVIEW_REQUIRED` en las notas. La resolución guarda figura, tramos y longitud de corte. Si no coinciden con la barra, no cuenta. `verify_schedule` sigue avisando `geom.shape51_review` aunque se borren las notas, y reconocer el aviso no sella.
3. `main()` ya no relanza `typer.Exit`. Un error que sale del comando, como un DWG sin ODA, imprime el mensaje y termina. No aparece `Traceback` ni `typer.exceptions.Exit`.
4. `examples/real/dxf/uk_sample.dxf` y los CSV `gold_truth_elements.csv` y `gold_truth_element_bars.csv` entran al repositorio con excepción de `.gitignore`, para que CI no los omita. El resto de `examples/real/dxf/` sigue fuera.

La prueba que construía un sello v2 con `build_schedule` sin procedencia (`test_geometry_edits_and_a_later_correction_invalidate_the_seal`) describía el hueco. Ahora espera `PROVENANCE_REQUIRED`. El sello v2 de un BBS importado sigue en las pruebas de `1001.SDI`.

## Tercera pasada

1. El HMAC de procedencia ahora incluye `content_binding` (marca, diámetro, figura, corte, cantidad y elementos; no las notas ni los tramos) y `geometry_baseline` (foto de cada figura 51 al crear la cartilla). Copiar el registro de un BBS válido sobre una cartilla derivada no verifica: la huella no es la de esas marcas. Vaciar el manifiesto no salta la conciliación si el origen firmado sigue siendo derivado. No hace falta un registro fuera del JSON: `aprobar-bbs` recibe un solo archivo, y la atadura viaja dentro de la firma. La sesión puede volver a firmar al guardar el id, pero no cambia el origen ni la foto de los tramos.
2. Añadir C y D a una figura 51 después de importarla no la vuelve completa. Si los tramos no son los de la foto de origen, hace falta resolución. Los tramos que ya traía la cartilla, si eran los cuatro, no se vuelven a pedir.
3. Cada resolución lleva HMAC con la clave de aprobación. Un registro escrito a mano, aunque copie figura, tramos y corte, no verifica. Solo `resolver-geometria` y `POST /resolve-geometry` lo firman.

## Cuarta pasada

1. La resolución de geometría firma también `original_schedule_id` y `content_binding` de la cartilla en la que se creó. Copiarla a otro proyecto, o a una segunda importación del mismo archivo, no verifica.
2. La huella de procedencia incluye edificio, peso de archivo, peso declarado por marca, handles CAD, referencias de origen y ubicaciones. Cambiar el peso de origen ya no deja sellar, aunque el aviso de peso se reconozca. `resolver-geometria` no toca esos campos, así que la resolución sigue valiendo en la misma cartilla.

## Pendiente

- Los planos de la casa no contienen las 2.329 barras. La corrida ciega lo deja en 0 / 2.602,778 kg. No es un fallo del sello; faltan datos en el DXF.
- El peso de la cartilla importada con la tabla interna (2.601,12 kg) no reproduce el kg/m escrito en la verdad-terreno (2.602,778 kg). No se sustituye la tabla para cuadrar el oráculo.
- `TR-02` no tiene fixture de cartilla histórica aprobada en el expediente. Lo cubren las pruebas de sello v2.
- La fase de autenticación, roles y proveedores no se inicia.
