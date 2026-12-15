# PHASE_3_SPEC.md — Fabricación inteligente (corte / desperdicio)

Solo opera sobre **cartilla APPROVED**. No altera diseño estructural.

---

## 1. Objetivo

A partir de longitudes de corte aprobadas, calcular un **plan de corte** por diámetro que minimice desperdicio sobre varillas comerciales, respetando kerf, maquinaria y remanentes.

Entregable visible: hoja/artefacto `Plan_de_Corte` (+ reporte de desperdicio).

---

## 2. Alcance / fuera de alcance

### Incluye
- Optimización por diámetro (problemas independientes).
- Longitudes comerciales configurables (default 12.00 m).
- Kerf / pérdida por corte.
- Remanentes reutilizables (umbral mínimo).
- Export Excel/PDF/CSV/JSON del plan.
- Métricas: kg útiles, kg scrap, % aprovechamiento.

### No incluye
- Cambiar figuras, marcas o cantidades aprobadas.
- Nesting 2D de estribos complejos (solo corte lineal 1D en MVP).
- Scheduling de máquina en planta (opcional futuro).

---

## 3. Paquete `optimization/`

```
optimization/
  __init__.py
  types.py              # StockBar, CutDemand, CutPattern, CutPlan, WasteReport
  constraints.py        # CommercialLengths, Kerf, RemnantPolicy, MachineLimits
  cutting_stock.py      # Solver 1D (exacto pequeño / heurístico grande)
  waste.py              # Agregación scrap/remanentes
  kerf.py               # Pérdida por número de cortes
  plan_export.py        # Plan_de_Corte Excel/CSV/JSON
  validate_input.py     # Exige schedule.status==approved + hash vigente
```

---

## 4. Contratos de datos

### Entrada
```text
ApprovedSchedule
PlantProfile:
  commercial_lengths_m: [12.0, ...]   # por diámetro opcional
  kerf_m: 0.003                       # ejemplo
  min_remnant_m: 0.50                 # remanente reusable
  max_pieces_per_bar: null|int
  allow_mixed_marks_on_stock: true    # mismo Ø
```

### Demanda
Por cada `BarMark` (mismo Ø):
- `piece_length_m = cut_length_m`
- `quantity`
- `mark` (trazabilidad)

### Salida `CutPlan`
```text
per_diameter:
  patterns[]:
    stock_length_m
    cuts: [{mark, length_m, count}]
    remnant_m
    scrap_m          # remnant < min_remnant ⇒ scrap
    kerf_total_m
  bars_used
  total_demand_length_m
  total_stock_length_m
  utilization_pct
WasteReport: scrap_m, scrap_kg, remnant_reusable_m, by_diameter
provenance: schedule_hash, profile_hash, engine_version
```

El plan es **artefacto derivado**; no modifica `Schedule.marks`.

---

## 5. Algoritmo (decisiones técnicas)

### 5.1 Modelo
Corte 1D clásico (cutting stock) por diámetro.

### 5.2 Kerf
Si una varilla se divide en `n` piezas, pérdida ≈ `(n - 1) * kerf` (configurable).  
Longitud útil disponible = `stock - kerf_total` debe cubrir Σ piezas del patrón.

### 5.3 Solver MVP
1. **Exacto / DP** (`exact_dp`) si hay una sola longitud comercial y la demanda es pequeña.  
2. **First-Fit Decreasing** (`heuristic_ffd`) en el resto. Abre la varilla comercial **más larga** en la que cabe la pieza, para minimizar el número de varillas.  
3. Desempate: remanente reutilizable antes que scrap (FFD y DP).

Objetivo primario: minimizar **número de varillas**. Por eso una pieza usa la varilla comercial **más larga** en la que cabe (no la más corta).  
Desempate: maximizar remanentes ≥ `min_remnant_m` (también en el DP exacto).  
El plan exige sello HMAC vigente (`assert_approved_export_integrity`), no solo el hash público.  
JSON interno en metros; Excel/PDF/CSV en `export_unit`.  
Enumeración de patrones: tope 5000 y cantidades acotadas a la demanda; si se supera, cae a FFD.

### 5.4 Restricciones maquinaria
- `max_piece_length_m` ≤ stock.  
- `min_piece_length_m`.  
- Prohibir mezclar marcas si `allow_mixed_marks_on_stock=false`.

### 5.5 Validación de entrada
- `validate_input`: si `status!="approved"` o hash stale → **reject** (no calcular).  
- Diámetros desconocidos → error explícito.

---

## 6. Interfaces

| Interfaz | Contrato |
|----------|----------|
| `despiece plan-corte <schedule.json> --profile plant.json -o out/` | Genera plan |
| `POST /api/sessions/{id}/plan-corte` | Solo si approved |
| `GET /corte?session=ID` | Dibuja el plan guardado en esa sesión (HMAC + SHA-256 + `approved`); no vuelve a optimizar |

Exit codes: `0` ok, `2` no approved/stale, `4` infeasible.

---

## 7. Export `Plan_de_Corte`

Hojas sugeridas:
1. **Resumen** — por Ø: barras, kg, % uso, scrap.  
2. **Patrones** — cada varilla comercial y secuencia de cortes (marcas).  
3. **Demanda** — marcas cubiertas (trazabilidad).  
4. **Remanentes** — lista reusable.

Unidades export: coherentes con perfil (m o cm); documentar en cabecera.

---

## 8. Criterios de cierre Fase 3

- [x] Rechaza cartilla no approved / stale
- [x] Descarga del plan exige `status=approved` (el sello v2 incluye el estado) y SHA-256 del archivo
- [x] Plan por diámetro con kerf (solver `heuristic_ffd`)  
- [x] Utilization y scrap reportados  
- [x] Test sintético: 300×2.35 + 180×3.15 + 120×1.80 en 12 m  
- [x] Test UK approved schedule smoke  
- [x] Export Excel / PDF / CSV / JSON `Plan_de_Corte` (m o cm)
- [x] Solver exacto en instancia pequeña y FFD con varias longitudes comerciales

---

## 9. Qué no demuestra esta fase

El piloto TORRE PARQUE importó un DWG arquitectónico (16 567 entidades, 0 marcas BBS). El visor lo encuadra y se puede recorrer. Eso no es un plan de corte del edificio: sin cartilla de hierros no hay cantidades que optimizar. El motor 1D está probado con cartillas sintéticas y con la cartilla UK aprobada. El paquete `output/TORRE_PARQUE_DEMO` recorre verificación, aprobación de prueba y los dos solvers. No es el acero del edificio. El PDF del plan vuelve al margen izquierdo en cada patrón (`fpdf2` 2.9.0); si el cursor se quedaba a la derecha, el segundo patrón no cabía.

La plantilla BS 8666 de laboratorio (P15, expediente en `DESPIECE_1.0_CIERRE.md` §7) recorre importación, reconocimiento de dos avisos, HMAC de laboratorio, 58 barras y las cuatro exportaciones. Esa cadena documental está reconciliada. No es una obra y no autoriza fabricación. Siguen abiertas dos limitaciones, sin cambio de RC3: un plan de corte aislado no imprime la figura de origen 00, y el HMAC no se comprueba sin la clave, que permanece fuera del expediente.

## 10. Mantenimiento (no bloquea el candidato)

Estas notas no reabren el P0 de descargas. No cambian el solver ni el esquema de firma.

**Migración HMAC v1 → v2.** El registro firmado es `despiece.approval_seal.v2` e incluye `status`. Un sello v1 no coincide con el payload actual. Las sesiones ya guardadas hay que volver a aprobarlas. Es el comportamiento seguro: no se acepta un sello de otro esquema.

**Manifiesto y sello v3.** Una aprobación que guarda `reconciliation_manifest` firma `despiece.approval_seal.v3`. El registro v3 es el de v2 más `reconciliation_manifest_hash`. El payload v2 no cambia: un sello v2 histórico sigue verificándose. Una cartilla BBS sin manifiesto sigue emitiendo v2.

**Ventana entre verificación y envío.** La descarga comprueba el SHA-256 y después sirve el archivo con `FileResponse(path)`. Entre ambas operaciones el archivo podría cambiar en disco. La protección actual cubre el caso auditado (alteración antes de la petición). Una variante más estricta leería y enviaría los mismos bytes del descriptor ya verificado. Queda como endurecimiento futuro, no como cambio de este cierre.

**Restauración de un estado `approved`.** El sello v2 firma el estado actual, no el historial de transiciones. Si se cambia a `draft` y luego se vuelve a poner `approved` sin borrar la evidencia, el HMAC anterior vuelve a coincidir. El flujo oficial `create_draft_revision()` sí limpia huellas, sello y datos de aprobación, así que la API normal no permite esa restauración. El caso exige conservar o recuperar la evidencia a mano. No reabre el P0 de descargas. Mejora futura: un identificador de generación o contador monotónico de aprobación.

**Ruff.** Hay 98 hallazgos previos (B008 31, I001 18, E501 13, UP045 13, UP017 12, UP042 7, B023 2, F401 2). No son defectos funcionales de Fase 1–3. No se aplican en bloque: siete arreglos automáticos están marcados como inseguros. Queda como deuda de calidad, aparte de este cierre.

## 11. Ampliaciones propuestas (no cambian los criterios de cierre)

Propuestas de una auditoría de arquitectura posterior a RC2. **No cambian la sección 8 ni autorizan tocar el solver, el HMAC ni los exportadores.** Cada una necesita decisión explícita. Tabla completa con ids en `ROADMAP.md`, «Ampliaciones propuestas».

| Id | Ampliación | Clase |
|----|------------|-------|
| F3-1 | `optimization/validate_plan.py`: comprueba, sin buscar solución, que el plan cumple los invariantes (demanda cubierta sin sobrantes ni faltantes; un diámetro por barra; longitud ≤ comercial; kerf descontado; remanente reutilizable solo si ≥ mínimo; balance de material; cada corte conserva su marca de origen) | Posterior al cierre 1.0 |
| F3-2 | Servir los mismos bytes verificados (sección 10, «Ventana entre verificación y envío») | Recomendable |
| F3-3 | Contador monotónico de generación de aprobación (sección 10, «Restauración de un estado `approved`»); cambia el esquema del sello | Recomendable |
| F3-4 | Informe exacto vs heurístico: diferencia de barras, tiempo y «óptimo demostrado» frente a «heurístico» | Recomendable |
| F3-5 | Vista por barra comercial (secuencia, kerf, remanente, scrap); `/corte` ya dibuja el plan y esto solo lo detalla | Recomendable |
| F3-6 | Inventario de remanentes como servicio aparte | Futura |
| F3-7 | Validación con fabricación real | Externa (requiere una planta) |

Decisión de cierre 1.0, registrada en `DESPIECE_1.0_CIERRE.md`: la sección 8 es la única puerta de la Fase 3. F3-1 no la bloquea. Es el primer trabajo permitido después de congelar y sigue sin poder modificar el solver. La palabra «Obligatoria» de una versión anterior de esta tabla queda sustituida por «Posterior al cierre 1.0».

Regla común: el validador y las vistas solo leen el plan; no modifican la demanda aprobada ni el plan.

## 12. Riesgos

- Heurística subóptima vs exacto — documentar gap en reporte.  
- Ganchos ya están en `cut_length`; no recalcular geometría aquí.  
- Pesos del plan usan tabla interna; declarar si se usa peso declared para costeo.
