# Resultado — integridad de la interpretación

Corrida ciega de `CASA_DESPIECE_TEST_001` con `scripts/correr_casa_ciego.py`. La verdad-terreno (`05_VALIDACION/gold_truth_*`) no se abre hasta después de interpretar, y no se modifica. El motor no recibe esa verdad como entrada.

## Qué alcanza el programa

| | Programa (planos) | Verdad-terreno |
|---|---|---|
| Elementos de la planta | 86, mismos ids | 86 |
| Barras | 0 | 2.329 |
| kg | 0 | 2.602,778 |
| Marcas en el detalle | M001–M005 | M001–M007 |

Cero barras y cero kilogramos es el resultado real. La planta arquitectónica y la estructural no traen el despiece; el detalle sintético reconoce marcas, no las 2.329 barras de la cartilla. No se completa la cifra.

La cartilla maestra, leída como BBS y no como interpretación del plano, sí produce 7 marcas y 2.329 barras. El peso con la tabla interna queda en 2.601,12 kg, no en los 2.602,778 kg de la verdad-terreno (esa verdad usa el kg/m escrito en la cartilla). M002 y M004 quedan en `REVIEW_REQUIRED`: figura 51 con solo A y B, longitud de corte de la cartilla, sin inventar C ni D.

## Laboratorio

`casos_prueba.json` decía 106 elementos. La verdad-terreno tiene 86: 21 columnas, 32 vigas, 21 zapatas y 12 paneles. No hay 20 elementos extra documentados. Se corrigió el caso TR-01. No se tocó `gold_truth_*`.

Los cinco DXF de `06_VARIANTES_UNIDADES` se regeneraron para que la línea mida 5,80 m una vez normalizada: 5.800 mm, 580 cm, 5,8 m y 228,34646 in. El archivo sin unidades sigue sin factor y no se convierte. UT-01 a UT-05 pasan en la corrida ciega.

`07_ASOCIACION` añade AS-01 (una línea cercana, solo candidata), AS-02 (dos luces, ninguna adoptada) y AS-03 (líder que toca el trazo, vínculo de 5,80 m). La jerarquía no cambia: líder o bloque, luego identificador, luego candidata dentro del radio. La proximidad no asigna la luz.

## Asociación y avisos

Siguen en la suite, y pasan, los casos de `test_spatial_association.py`, `test_detail_association.py` y `test_geometry_association.py` (más de doce) y la coherencia de avisos: C-1 habla de altura y no de sección; V-1 no clasifica superior o inferior por el orden del texto; Z-1 no dice que no hay acero cuando reconoce M005.

## Cómo se reprodujo

`scripts/correr_casa_ciego.py` guarda `salida_ciega/casa_blind.md`, `casa_blind.json`, `casa_history.jsonl` y `dependencias.txt`, con versión, commit, Python y el inventario de paquetes. No escribe en los DXF ni en la verdad-terreno.
