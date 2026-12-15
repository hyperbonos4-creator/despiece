# Registro de defectos — integridad de interpretación y revisión

Fecha de la base: 2026-12-13. Este archivo no sustituye `RESULTADO_PRUEBA_DESPIECE.md` ni `RESULTADO_SEGUNDA_PRUEBA_CASA.md`.

## Base reproducible

| Dato | Valor |
|---|---|
| Paquete | `despiece` 0.1.0 (`pyproject.toml`) |
| Python | 3.12.9 |
| Commit | No hay. `master` no tiene ningún commit; el árbol de trabajo está sin versionar. |
| Huella del árbol | SHA-256 `74ffa8ff8bfd667adcbb8384ee9a6553d6de89fb2887abb8e38728d9fb847daf` sobre `src/`, `tests/`, `uv.lock` y `pyproject.toml` (148 archivos, fines de línea normalizados a LF). |
| Suite, antes de este hito | **266 passed**, 0 omitidas, 1 aviso de Starlette. Comando: `$env:PYTHONUTF8="1"; uv run pytest -q -rs`. |

Dependencias instaladas (`uv pip freeze`): annotated-doc 0.0.7, annotated-types 0.8.0, anyio 4.16.0, certifi 2026.11.20, click 8.5.1, colorama 0.4.6, ezdxf 1.4.5, fastapi 0.165.0, fonttools 4.69.1, fpdf2 2.9.0, greenlet 3.5.6, h11 0.16.0, httpcore 1.0.9, httpx 0.29.0, idna 3.20, iniconfig 2.3.1, jinja2 3.1.6, markdown-it-py 4.3.0, markupsafe 3.0.4, mdurl 0.1.2, numpy 2.5.5, openpyxl 3.1.5, opentelemetry-api 1.45.3, packaging 26.4, pillow 13.0.0, playwright 1.65.3, pluggy 1.7.0, pydantic 2.14.4, pydantic-core 2.50.5, pygments 2.21.0, pyparsing 3.3.3, pytest 9.2.0, python-multipart 0.0.34, rich 15.0.0, ruff 0.17.6, shellingham 1.5.4, starlette 1.10.0, typer 0.29.3, typing-extensions 4.16.0, typing-inspection 0.4.5, uvicorn 0.55.0, xlrd 2.0.2. El propio proyecto está en editable.

La corrida no omitió ninguna prueba. El código sí puede omitir una si falta el DXF de muestra del Reino Unido, el `.xls` de muestra, Chromium o si uvicorn no arranca. En esta máquina esos recursos estaban presentes.

## Defectos que corrige este hito

1. **Identidad.** Dos propuestas con el mismo `element_id` compartían la decisión de revisión. Aceptar una podía pisar a la otra. La operación usaba solo `element_id` en `session_from_interpretation`, `apply_review`, `update_review`, `accept_all`, la CLI y la estación.
2. **Asociación.** Una nota se unía al título por la misma X, con tolerancia fija de 1 unidad de dibujo. La Y, la rotación, la escala y el límite del detalle no contaban. Una nota muy por debajo del único título de esa X quedaba asignada.
3. **Advertencias contradictorias.** C-1 decía que faltaba la altura o la sección aunque la sección 250×250 mm estaba medida. V-1 decía que clasificaba las barras M003 en inferior y superior por el orden del texto. Z-1 reconocía la parrilla M005 y a la vez avisaba que no había detectado refuerzo.

## Lo que este hito no reescribe

El expediente de laboratorio sigue con dos cifras distintas (106 elementos en `casos_prueba` y 86 en la verdad-terreno) y con DXF de unidades que no dibujan la misma luz de 5,80 m. La instrucción de corregir el laboratorio quedó cortada en «sin modificar». No se editan la verdad-terreno, esos DXF ni los informes de evaluación para mejorar un resultado.

## Después del cambio

La suite quedó en **286 passed**, 0 omitidas. Los tres defectos de arriba tienen regresión. El laboratorio del expediente no se tocó.
