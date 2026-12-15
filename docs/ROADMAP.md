# Roadmap DESPIECE — fases y submódulos

> Specs exhaustivas por fase: [PHASE_1_SPEC](PHASE_1_SPEC.md) · [PHASE_2_SPEC](PHASE_2_SPEC.md) · [PHASE_3_SPEC](PHASE_3_SPEC.md) · [PHASE_4_SPEC](PHASE_4_SPEC.md)  
> Inventario de código: [MODULES.md](MODULES.md) · Pruebas: [TESTING.md](TESTING.md) · HTTP: [API.md](API.md)  
> Diseño UI: [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md) (UI UX Pro Max **después** de auditoría F2)

DESPIECE no se posiciona como «otra IA que interpreta planos».  
Es un sistema de **automatización, cuantificación, verificación y gestión** de acero de refuerzo, con **aprobación humana obligatoria**.

```
DWG / DXF / SDI / Excel
        ↓
Motor de extracción y normalización
        ↓
Motor de validación (independiente)
        ↓
Revisión y aprobación del ingeniero
        ↓
Cartilla + pedido + (futuro) fabricación
```

---

## Estado por fase

| Fase | Nombre | Estado |
|------|--------|--------|
| 1 | Núcleo confiable + verificación | **Cerrada** (regresión UK 80/4260) |
| 1b | Certificación + integridad de aprobación/export | **Cerrada** (HMAC, gate export) |
| 2 | Visualizador CAD ↔ cartilla | **MVP cerrado** (ZIP 10 · R1–R9 aceptados) y ampliado a estación de trabajo (herramientas CAD, encuadre por zonas, discrepancias, trazabilidad, historial) |
| 2-UX | Pase visual «Engineering Workstation» | **Cerrada** — UX 1d aceptado; ver [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md) |
| 2+ | MVP+ restante: cargar xrefs, patrones de sombreado, `compare/`, manifiesto externo | Planificado, no bloqueante |
| 3 | Fabricación inteligente (corte / desperdicio) | **Cerrada en alcance 1.0** — MVP 1D congelado; ver [DESPIECE_1.0_CIERRE.md](DESPIECE_1.0_CIERRE.md) |
| 4 | Plataforma profesional (proveedores, API, auditoría) | Planificada |

Regresión oficial de referencia: `examples/real/1001.SDI` (+ `examples/real/dxf/uk_sample.dxf`).

| Indicador | Valor |
|-----------|-------|
| Marcas | 80 |
| Barras | 4.260 |
| Elementos | FOUND 1–3, P1, P2 |
| Peso declarado CAD | 22.972,50 kg |
| Peso calculado (tabla interna) | 22.964,78 kg |
| Δ | 7,72 kg → WARNING, no aprobación automática |

---

## Fase 1 — Núcleo confiable (HECHO)

### Objetivo
Garantizar que una cartilla BBS real se pueda **importar, normalizar, verificar y aprobar** sin inventar datos y sin bypass de seguridad.

### Submódulos

#### 1.1 Ingestión BBS / CAD
| Submódulo | Ruta | Rol |
|-----------|------|-----|
| Filas normalizadas | `bbs/rows.py` | Modelo `BbsRow` único |
| Importador SDI | `bbs/sdi.py` | SteelPac / SCORPIO `.SDI` (MHMEM + LDDAT) |
| Atributos CAD | `bbs/cad_attrs.py` | INSERT/ATTRIB `BBS_ROW`, herencia `Element_mark` |
| Conversión | `bbs/convert.py` | Rows → barras → cartilla; merge CAD+SDI; `load_bbs_rows` |
| Import CAD geométrico | `cad/importer.py` | DXF/DWG → `DrawingSnapshot` (+ attribs en INSERT) |

#### 1.2 Núcleo de fabricación
| Submódulo | Ruta | Rol |
|-----------|------|-----|
| Diámetros | `models/diameters.py` | Catálogo `#3`, `12mm`, … + kg/m |
| Figuras | `models/figures.py` | Códigos + tramos A–K |
| Fábrica figuras | `geometry/figures_factory.py` | Conserva códigos proveedor (`98`, `9944`, …) |
| Longitudes | `geometry/lengths.py` | Longitud desarrollada |
| Barras / marcas | `models/bar.py` | `original_mark`, `weight_cut_kg`, `declared_weight_kg` |
| Agrupación | `schedule/grouper.py` | Preserva marca original; propaga peso declarado |
| Cartilla | `models/schedule.py` + `schedule/builder.py` | Totales calc/decl; huella de aprobación |
| Export | `export/excel.py`, `export/json_export.py`, `export/supplier.py` | Excel interno + pedido |

#### 1.3 Validación independiente (`validation/`)
| Submódulo | Ruta | Qué comprueba |
|-----------|------|----------------|
| Tipos / perfil | `validation/types.py` | PASS / WARNING / BLOCKED; umbrales |
| Motor | `validation/engine.py` | `verificar`; estado agregado; hash |
| Cantidades | `validation/quantities.py` | members×qty = total |
| Dimensiones | `validation/dimensions.py` | Corte, negativos, tramos |
| Geometría | `validation/geometry.py` | Figura↔legs; suma vs corte |
| Marcas | `validation/marks.py` | Duplicados, elemento, shape |
| Pesos | `validation/weights.py` | Calc vs declarado vs archivo |
| Procedencia | `validation/provenance.py` | Origen cad/sdi/merged |

**Estados de verificación (no confundir con aprobada):**

| Estado | Significado |
|--------|-------------|
| `PASS` | Comprobaciones OK (o WARNING reconocidas) |
| `REVIEW_REQUIRED` | Hay WARNING; **no** elegible para aprobación |
| `BLOCKED` | Impide aprobar / exportar como aprobada |
| `APPROVED` | Solo tras decisión explícita del ingeniero + huella |

Tres pesos distintos (nunca mezclar):
1. **Calculado** — tabla interna × longitudes  
2. **Declarado por marca** — suma `Weight_-_CUT`  
3. **Archivo** — comentario/global SDI  

#### 1.4 Revisión / seguridad
| Submódulo | Ruta | Rol |
|-----------|------|-----|
| Decisiones | `models/review.py` | `apply_review` **sin** bypass `strict`; CORRECTED real |
| I/O revisión | `review/io.py` | Persistencia JSON |
| Seguridad interpret. | `intelligence/safety.py` | `needs_review` por supuestos |
| CLI / API | `cli.py`, `web/app.py` | Misma validación de núcleo |

#### 1.5 Interpretación estructural asistida (paralela, no confundir con BBS)
| Submódulo | Ruta | Rol |
|-----------|------|-----|
| Anotaciones | `intelligence/annotations.py` | Textos tipo Colombia |
| Viga / columna / losa / zapata | `intelligence/beam.py` … | Propuestas con supuestos |
| Pipeline | `intelligence/pipeline.py` | Interpret → cartilla propuesta |

> BBS import ≠ interpretación de plano estructural. Son motores distintos.

#### 1.6 Interfaces actuales
| Submódulo | Ruta |
|-----------|------|
| CLI | `cli.py` — `import-bbs`, `verificar`, `review-*`, `ui`, … |
| Web | `web/app.py`, templates, static |
| Sesiones | `web/session_store.py` |

#### 1.7 Criterios de cierre Fase 1 / 1b
- [x] Sin bypass de aprobación en el núcleo  
- [x] Pesos declarados preservados hasta `Schedule`  
- [x] `despiece verificar` con PASS / REVIEW_REQUIRED / BLOCKED  
- [x] Geometría figura↔dims (vacío ≠ inventar 00; parcial → error en import)  
- [x] Invalidación si cambia contenido tras aprobar  
- [x] Regresión 80 / 4260 / 5 elementos  
- [x] Pruebas negativas (qty, geom, elemento, stale, cruces de proyecto)  
- [x] `approval_seal` HMAC + `DESPIECE_APPROVAL_SECRET`  
- [x] Gate central en Excel/JSON generales **y** export proveedor  
- [x] Borradores marcados `BORRADOR — NO FABRICAR`  
- [x] Integración web `/apply` → exports sellados  
- [x] ZIP portable (rutas POSIX, sin `.pyc`)

---

## Fase 2 — Visualizador CAD ↔ cartilla (DONE · MVP)

### Objetivo
Inspección visual bidireccional **sin modificar** datos aprobados automáticamente.

### Submódulos planificados

```
visualization/
  cad_viewer/          # Render DXF/DWG (capa, zoom, pan, zonas de encuadre)
  discrepancies.py  traceability.py  versions.py  # estación: conflictos, cadena por marca, historial
  session_plan.py  cut_plan_svg.py                # plan de corte por sesión (HMAC + SHA-256)
  schedule_viewer/     # Tabla de cartilla sincronizada
  linking/             # mark ↔ handle CAD ↔ location_xy
  selection/           # Selección cartilla→plano y plano→cartilla
  overlays/            # Resaltado de marca / elemento
  compare/             # Diff plano vs cartilla / revisiones CAD
  read_only_guard/     # Nunca mutar cartilla APPROVED desde el viewer
```

### Capacidades
1. Abrir DWG/DXF  
2. Ver plano dentro de DESPIECE  
3. Seleccionar marca en cartilla → resaltar CAD  
4. Seleccionar entidad CAD → localizar fila  
5. Mostrar dims, figura, Ø, qty, pesos calc/decl  
6. Listar no asociados / no interpretados  
7. Comparar revisiones de plano (hash / entidades)

### Dependencias previas
- `cad_handle`, `location_xy`, `original_mark` ya en modelo (Fase 1)  
- Informe de verificación como panel lateral  

### Criterios de cierre Fase 2
- [x] Bidireccional mark ↔ entidad (`selection.sync` + endpoints)  
- [x] Viewer read-only sobre APPROVED (`read_only_guard` + draft-revision)  
- [x] Detección visual de omisiones (orphans CAD/schedule)  
- [x] Prueba E2E link_index ≥95% con `uk_sample.dxf`  
- [x] Panel tres pesos + `GET .../view-model` documentado  
- [x] CLI `despiece view` + UI `/view`  
- [x] HMAC en rutas de lectura / viewer / verificar / descarga de aprobados (R1, R8)  
- [x] `link_id` efectivo sin colisiones silenciosas (R4, R9)  
- [x] Playwright sobre `view.js` real (ambigüedad, pan/zoom/Fit) — certificado en Windows  

**Cierre MVP:** aceptado (ZIP 10 · auditoría R1–R9).  
**UX 1d:** aceptado (sticky/scroll congelados).  
**P0 aprobación:** WARNING explícito en `/apply` + `review-apply --acknowledge-warnings`; ACK de supuestos no se pierde tras `accept-all`/`persistReview`.  
**No ampliar F2** con visor tipo AutoCAD ni `compare/` como si fueran del MVP.  
**Fit (después del cierre MVP):** `fit_bbox` encuadra líneas, polilíneas, círculos y arcos, y solo los bloques o textos dentro del 10 % del lado mayor. Un bloque lejano no mueve la planta. Un dibujo hecho solo de bloques sigue usando todos sus puntos. No se borra nada del DWG. Pruebas: `tests/test_camera_extents.py`.  
**Fit por zonas y selección:** el botón Fit obedece a un selector de encuadre: vista inicial, todo el plano, capas visibles, cada zona y (botón aparte) la marca seleccionada. Las zonas son conjuntos de entidades próximas, calculados por densidad (rejilla 64 × 64); no se presentan como «plantas» porque el sistema no lo sabe. La vista inicial salta a la zona principal solo si reúne al menos el 80 % de la geometría y ocupa como máximo el 40 % del área, y entonces lo avisa en pantalla con «Todo el plano» a un clic. Seleccionar una marca ya no devuelve la cámara al encuadre inicial: conserva el zoom y solo se acerca si la marca queda fuera de pantalla. En el DWG de TORRE PARQUE la zona principal reúne el 82 % de la geometría. La agrupación depende del tamaño de la rejilla (un cambio de resolución separa o une zonas vecinas); es una ayuda de navegación, no una segmentación del edificio. Pruebas: `tests/test_fit_zones.py` y los tests de Playwright de encuadre.  
**Historial por marca:** cada versión de la cartilla de una sesión (importada, aprobada, borrador creado desde la aprobada) deja una foto compacta. El inspector lista, para la marca elegida, si aparece, cambia (con antes → después), sigue igual o desaparece en cada versión. El nombre comercial de la marca también cuenta (la misma fila puede cambiar de nombre), y una marca que aparece después de la primera versión, o que vuelve a aparecer, cuenta como cambio. No está firmado ni interviene en la aprobación ni en el plan. Las sesiones anteriores al registro no tienen historial y lo dicen. El versionado formal es de Fase 4. Pruebas: `tests/test_versions.py`.  
**Pendiente tras estas ampliaciones:** validación estructural real de TORRE PARQUE (faltan sus planos de refuerzo); cargar xrefs; patrones de sombreado; `compare/`; propuestas automáticas de vínculo. Ruff (98 hallazgos) sigue como deuda aparte.  
**Piloto TORRE PARQUE:** DWG arquitectónico importado (16 567 entidades, 182 capas, 0 marcas). Encuadre 971 × 711. Zoom, arrastre, Fit y capas comprobados en el visor. No hay cartilla de acero: no se generó plan de corte de ese edificio.  
**Fase 3 MVP** cerrada en alcance 1.0 (P0 de descargas cerrado). Acta en `DESPIECE_1.0_CIERRE.md`. Fase 4 sin iniciar.  
**Visor:** círculos, arcos, cotas y geometría de bloque (tope 64 primitivas) ya se dibujan. El texto usa la altura del CAD (mediana del dibujo si falta); no se pinta a 12 unidades. SOLID/TRACE y HATCH se dibujan como relleno bajo la geometría (el HATCH se aplana a polígonos, tope 32 contornos y 600 puntos; no se reproduce el patrón). Las xrefs se declaran en `drawing.xrefs` y se avisan en pantalla: el archivo externo no viaja con el plano, así que no se abren ni se dibujan. Herramientas de pantalla: zoom por ventana (botón o Mayús + arrastre, Esc cancela), coordenadas del cursor en unidades del dibujo, bloqueo y color por capa, y configuraciones de capas guardadas en el navegador por sesión. Bloqueo y color no modifican el plano ni la cartilla.  
**Estación:** la barra separa marcas sin vincular y CAD sin asociar. Una cartilla DEMO muestra «NO VÁLIDO PARA FABRICACIÓN». El inspector muestra geometría A–K, los tres pesos y el vínculo. Las capas se buscan, se filtran y se aíslan. El panel de discrepancias compara CAD y cartilla (cantidades, diámetros, handles duplicados, handles que ya no existen en el plano, elementos, pendientes de revisión) y separa conflictos de lo que solo falta revisar. El gráfico de `/corte?session=ID` lee el plan guardado en esa sesión, con sello y huella verificados. Al elegir una marca, el inspector muestra su **trazabilidad**: plano CAD, fila de cartilla, comparación CAD ↔ cartilla, verificación, revisión del ingeniero, aprobación y plan de corte, cada etapa como `ok`, `warn`, `conflict`, `pending`, `missing` o `blocked`. Una etapa sin dato queda sin dato; nunca se marca verificada por defecto. Siguen fuera las propuestas automáticas de vínculo y `compare/`.  
**Deuda de calidad (no bloquea el candidato):** 98 hallazgos Ruff, sin corrección automática. Contador de generación de aprobación y lectura/envío del mismo descriptor de archivo quedan para después del cierre.  
**Suite vigente:** 373 passed. Cubre el visor, los conteos de asociación, el inspector, las discrepancias, el gráfico del plan por sesión, la conciliación técnica y el cierre de procedencia: diámetro conocido, cantidad determinada, asignación exclusiva, corrección comprobada contra las barras, geometría dentro de la huella y origen firmado. Una cartilla verificada no se aprueba si queda acero reconocido sin materializar, corregir o excluir. Las notas no autorizan el sello.

---

## Fase 3 — Fabricación inteligente (cerrada en alcance 1.0)

### Objetivo
Optimizar corte a partir de **cartilla aprobada** (no sustituye diseño estructural).

### Submódulos

```
optimization/          # implementado (MVP 1D)
  cutting_stock.py     # exact_dp | heuristic_ffd
  waste.py
  kerf.py
  constraints.py
  plan_export.py       # Excel / PDF / CSV / JSON
  validate_input.py    # approved + HMAC
```

### Entradas
- Cartilla `status=approved`  
- Catálogo de longitudes comerciales (p.ej. 12 m)  
- Perfil de planta (kerf, diámetros, reuso de remanente)

### Criterios de cierre Fase 3
- [x] Plan de corte por diámetro (FFD + kerf)  
- [x] Reporte de desperdicio  
- [x] No altera geometría aprobada; genera artefacto derivado  
- [x] Tests sintético 12 m + smoke UK  
- [x] Export Excel `Plan_de_Corte`  
- [x] Rechaza no-approved / stale / sello HMAC inválido
- [x] Descarga del plan exige `status=approved`, HMAC v2 y SHA-256 del archivo
- [x] Cuatro formatos: Excel, PDF, CSV, JSON
- [x] Congelación formal del alcance 1.0 (`DESPIECE_1.0_CIERRE.md`). F3-1 no entra en esta puerta

Evidencia de laboratorio posterior, en `DESPIECE_1.0_CIERRE.md` §7: plantilla BS 8666, expediente SHA-256 `D5E224DFD1CFE83E15B65A48F1EFE26E2D0C3C6680DA27BDDCF855C7E34697EE`. La cadena documental de esa prueba está reconciliada. Siguen abiertas, sin cambio de RC3, la figura 00 en un plan aislado y la comprobación del HMAC sin la clave de laboratorio. Fase 4 sin iniciar.

---

## Dirección siguiente (referencia 2026-12-03)

No se acumulan funciones independientes. El objetivo es cerrar el flujo del ingeniero:

plano → interpretación → elemento estructural que el archivo trae → despiece → corrección en borrador → verificación → aprobación → cartilla.

El módulo de proveedores y el ciclo de pedido siguen en Fase 4, sin iniciar.

Reglas de ese flujo:

- Ninguna barra se aprueba con información estructural incompleta.
- Cada dato conserva procedencia y trazabilidad.
- Ninguna equivalencia de diámetro entra sin respaldo en el catálogo. `H16` no equivale a `16mm` hasta que esa notación esté registrada.
- No se inventan elementos ni armaduras. Un plano arquitectónico sin despiece no produce barras.

### Unidades CAD (cerrada, 2026-12-13)

Antes de interpretar más geometría, toda longitud y toda distancia de asociación pasan por `cad/units.py` y quedan en milímetros.

- El factor sale de `$INSUNITS` o, en un snapshot antiguo, de `units_hint`. Se guardan la unidad original, el factor y el origen.
- Un archivo sin unidades, con unidad desconocida o con pista contradictoria no se convierte. La propuesta queda en `needs_review`.
- Dos luces distintas dentro del radio de 5 m no producen una longitud. Esa barra no entra en la cartilla.
- Las coordenadas del visor siguen en la unidad del archivo. Esta etapa no cambia el sello ni el estado de una cartilla ya aprobada.
- No se abre otra lectura geométrica (ejes, detalles, varias cotas por elemento) mientras esta regla siga en la suite.

### Asociación geométrica (cerrada, 2026-12-13)

El radio sigue en 5 m. No se redujo. Una geometría dentro de ese radio es candidata, no la luz del elemento: la proximidad no demuestra pertenencia.

- Se vincula con un líder cuyo primer vértice toca el trazo (50 mm) y cuyo último vértice llega al texto (250 mm), o porque el texto y la luz están en el mismo bloque y ese bloque no trae otra luz distinta.
- Si no hay esa evidencia, la propuesta queda en revisión, conserva la candidata (longitud, distancia, capa, entidad, unidad y factor) y no genera barras con esa medida.
- Varias luces distintas dentro del radio siguen siendo ambiguas. Dos trazos superpuestos no se vuelven un vínculo. Una línea ya vinculada a otro elemento no se reutiliza.
- Una capa de arquitectura no entra como luz. VIGAS o COLUMNAS solo permiten que el trazo sea candidato.

La estación actual (selección, resalte, inspector, miniaturas, filtros, trazabilidad y paneles redimensionables) es el tramo de revisión. No cierra este objetivo.

### Interpretación de la casa (2026-12-13)

`examples/real/CASA_DESPIECE_TEST_001` es la prueba de aceptación del intérprete. La verdad-terreno no entra al motor; se compara después.

- `250x250 mm` y `1200x1200x300 mm` son sección de concreto. No producen barras ni diámetros.
- Una sugerencia (0,30×0,40 m, altura 2,80 m, L de arranque) queda en `suggested_*`. No ocupa el campo medido y no fabrica la barra. Si falta la luz, `needs_review` queda en verdadero.
- Las notas `M001`–`M005` se unen al título del detalle que comparte la misma X. Sin longitud de corte no hay barra en la cartilla.
- La cartilla Excel se lee por encabezado, no por la hoja activa. El CSV usa el mismo contrato. `Ø12` es `12mm`.
- Un diámetro que no está en el catálogo responde `400` con `INTERPRETATION_REQUIRES_CORRECTION`.
- Líneas y textos conservan el handle. Las 151 asociaciones de la referencia no se generan: el detalle solo escribe cinco notas.
- La segunda corrida (`RESULTADO_SEGUNDA_PRUEBA_CASA.md`) y `tests/test_detail_association.py` comprueban que una nota no cambia de elemento. La cartilla de esos detalles sigue en borrador: cero barras y revisión obligatoria.
- Cada propuesta tiene `proposal_id`. La revisión no se casa solo por `element_id`. Una sesión vieja sin ese id se conserva y se marca `unresolved` o `ambiguous`; no se migra. La nota de un detalle se asocia por líder, bloque, identificador o columna en milímetros. C-1 avisa la altura que falta, V-1 no reparte barras por el orden del texto y Z-1 no niega la parrilla que ya reconoció.

---

## Fase 4 — Plataforma profesional (PLAN)

### Objetivo
Ecosistema: proveedores, proyectos, auditoría, API, multiusuario.

### Submódulos planificados

```
suppliers/
  base.py
  profiles/
    generic.py
    ferrosvel.py       # solo tras validar formato real
    …                  # sin anunciar compatibilidad nativa prematura

projects/
  project.py
  versions.py          # formal; ≠ visualization/versions.py (historial ligero de Fase 2)
  batch.py

audit/
  trail.py             # quién, cuándo, qué cambió
  provenance.py        # hash CAD, versión importador

api/
  rest/                # misma lógica que CLI/web
  auth/

integrations/
  bim_ifc/             # media prioridad
  excel_bbs/           # variantes BBS no-SCORPIO
```

### Capacidades
- Perfiles de exportación (columnas, figuras, unidades, redondeo)  
- Historial: archivo + hash, revisor, correcciones, versiones  
- Regla: cambio post-aprobación → invalidar → nueva revisión  
- API para terceros  
- Procesamiento por lotes  
- Panel de productividad (métricas)

### Criterios de cierre Fase 4

Dos niveles, los mismos que en `PHASE_4_SPEC.md` §8 (antes los dos documentos exigían cosas distintas: el roadmap pedía un adaptador validado con archivo real y la spec aceptaba un perfil «pendiente sin claim falso»). Se resuelve así: el MVP puede cerrarse sin proveedor validado, pero no puede anunciar compatibilidad; el Release sí lo exige.

**Fase 4 MVP**
- [ ] `projects/` con almacenamiento local versionado y `schema_version`  
- [ ] Auditoría completa de una cartilla (caso UK), append-only  
- [ ] `SupplierAdapter` con el perfil `generic` migrado; cualquier perfil real, documentado como pendiente sin afirmar compatibilidad  
- [ ] API con los mismos motores que CLI y web, documentada con OpenAPI  
- [ ] Tests de no-regresión de aprobación y verificación  

**Fase 4 Release**
- [ ] ≥1 adaptador de proveedor **validado** con archivo real del proveedor  
- [ ] Colección de regresión multi-proyecto  
- [ ] Permisos por rol (viewer / engineer / admin)  
- [ ] Respaldo y recuperación comprobados; restaurar nunca reactiva una aprobación  

---

## Arquitectura objetivo (todas las fases)

La lógica de negocio **no** vive en `cli.py` ni `web/app.py`. Esas capas solo orquestan.

```
src/despiece/
  bbs/                 # ✅ Fase 1 — ingestión cartillas
  cad/                 # ✅ Fase 1 — snapshot CAD
  models/              # ✅ Fase 1 — dominio
  geometry/            # ✅ Fase 1
  schedule/            # ✅ Fase 1
  validation/          # ✅ Fase 1 — motor independiente
  review/ + models/review.py  # ✅ Fase 1
  intelligence/        # ✅ asistente estructural (separado de BBS)
  export/              # ✅
  web/  cli.py         # ✅ adaptadores

  visualization/       # ✅ Fase 2 MVP
  optimization/        # ✅ Fase 3 MVP 1D (alcance 1.0 congelado)
  suppliers/           # 🔲 Fase 4
  projects/ audit/ api/# 🔲 Fase 4
```

### Motores conceptuales (producto)

| Motor | Nombre | Estado |
|-------|--------|--------|
| A | CAD Intelligence (geometría, bloques, textos) | Parcial (`cad/`) |
| B | Structural Assistant (planos → propuestas) | Parcial (`intelligence/`) |
| C | BBS Importer (cartillas CAD/SDI/Excel) | Sólido (`bbs/`) |
| D | Rebar & Manufacturing (figuras, pesos, cartilla) | Sólido (`schedule/`, `geometry/`) |
| E | Validation | Sólido (`validation/`) |
| F | Engineering Review | Sólido (núcleo) / UI mejorable |
| G | Visualization | MVP (`visualization/`, `/view`) |
| H | Cutting optimization | MVP 1D candidato a cierre; no congelado |
| I | Supplier connectors | Fase 4 |

---

## Orden de trabajo recomendado

1. Mantener verde la regresión UK + ampliar corpus real (Colombia sin BBS).  
2. ~~**Fase 2** visualizador~~ (MVP cerrado; compare/WebGL quedan MVP+).  
3. **Fase 3** cerrada en alcance 1.0: corte solo sobre cartillas APPROVED. No atribuir cantidades a un DWG sin BBS.  
4. **Fase 4** sin iniciar: proveedores, auditoría y API.

Principio: preferir un motor que demuestre el origen de cada kilogramo antes que uno que prometa «cualquier plano».

---

## Ampliaciones propuestas (clasificadas)

Salieron de una auditoría de arquitectura posterior a RC2. **Son propuestas de planificación: no cambian los criterios de cierre vigentes de las Fases 2 y 3, no inician la Fase 4 y no autorizan tocar el solver, el HMAC ni los exportadores.** Cada una necesita decisión explícita del responsable antes de programarse.

Clasificación: **Obligatoria** = hay que tenerla antes de cerrar la fase o bloque que se indica. **Posterior al cierre 1.0** = primera cola después de congelar; no reabre la puerta ya cerrada. **Recomendable** = mejora clara, no bloquea. **Futura** = solo cuando exista evidencia o archivos reales. **Externa** = depende de datos que el proyecto no tiene.

| Id | Ampliación | Fase | Clase | Nota |
|----|------------|------|-------|------|
| F3-1 | Validador independiente del plan (`optimization/validate_plan.py`): demanda cubierta sin sobrantes ni faltantes, un diámetro por barra, longitud ≤ comercial, kerf, remanente ≥ mínimo, balance de material, marca de origen en cada corte | 3 | Posterior al cierre 1.0 | Solo lee el plan; no modifica el solver. No bloquea la sección 8 de `PHASE_3_SPEC.md` |
| F3-2 | Servir los mismos bytes que se verificaron (cerrar la ventana TOCTOU de descargas) | 3 | Recomendable | Toca `web/app.py`; el sello HMAC no cambia (ver `PHASE_3_SPEC.md` §10) |
| F3-3 | Contador monotónico de generación de aprobación | 3 / 4 | Recomendable | Cambia el esquema del sello: exige permiso explícito sobre `validation/approval_seal.py` |
| F3-4 | Informe exacto vs heurístico en instancias pequeñas: diferencia de barras, tiempo, y «óptimo demostrado» frente a «heurístico» | 3 | Recomendable | `solver` ya se registra por diámetro |
| F3-5 | Vista por barra comercial (secuencia de cortes, kerf, remanente, scrap, aprovechamiento) | 3 | Recomendable | `/corte` ya dibuja el plan; solo falta revisar qué detalle por barra no muestra. Solo lee el plan |
| F3-6 | Inventario de remanentes (diámetro, longitud, lote, proyecto, fecha, estado, ubicación) | 4 | Futura | Servicio aparte, no parte del solver |
| F3-7 | Validación con fabricación real (planta) | 3 | Externa | Requiere datos de una planta |
| F3-8 | Conectores de maquinaria | 4 | Futura | Uno por fabricante, con formatos documentados y archivos reales |
| F2-1 | Manifiesto externo del expediente (archivos, hash, versión del importador, fecha) | 2+ | Obligatoria antes de `audit/provenance.py` | Es la base de la procedencia de Fase 4 |
| F2-2 | Xrefs: resolver rutas relativas dentro del expediente (sin salir de él), detectar ausentes y circulares, conservar transformaciones, hash por archivo | 2+ | Recomendable | La seguridad de rutas es requisito, no extra |
| F2-3 | `compare/revision_diff.py`: cambios clasificados (marca nueva/eliminada, diámetro, cantidad, figura, longitud = críticos); nunca modifica una cartilla aprobada: genera discrepancia y espera al ingeniero | 2+ | Recomendable | |
| F2-4 | Patrones de sombreado | 2+ | Futura | Hoy el HATCH se aplana a relleno |
| F2-5 | Rendimiento CAD (culling por viewport, render progresivo, caché) | 2+ | Futura | Medir primero con planos densos; no pasar a WebGL sin un límite demostrado |
| F4-1 | Revisión como entidad (id, autor, justificación, fecha, reaprobación obligatoria) | 4.1 | Obligatoria | |
| F4-2 | `schema_version` y migraciones con respaldo previo y reversión | 4.1 | Obligatoria | Antes de persistir el primer proyecto |
| F4-3 | Respaldo, verificación de respaldos y recuperación; restaurar no reactiva una aprobación | 4.1 / Release | Obligatoria para Release | |
| F4-4 | Control de concurrencia (bloqueo) en el almacenamiento | 4.1 | Recomendable | |
| F4-5 | Base de datos transaccional | 4.1 | Futura | Cuando la escala lo justifique |
| F4-6 | Evento de auditoría completo: id único, UTC, actor, objeto, antes/después, motivo, hashes, versión del motor, id de aprobación | 4.2 | Obligatoria | |
| F4-7 | Cadena de hashes entre eventos (cada registro lleva el hash del anterior) | 4.2 | Recomendable | Detecta alteración o borrado |
| F4-8 | Expediente de auditoría descargable (PDF/JSON) | 4.2 | Recomendable | |
| F4-9 | API bajo `/api/v1/`, errores estructurados, OpenAPI, API key | 4.3 | Obligatoria | Cambia el prefijo `/api/projects` de la spec a `/api/v1/projects` |
| F4-10 | RBAC por acción (importar, corregir, reconocer advertencias, aprobar, generar pedidos, exportar, administrar perfiles) | 4.3 / Release | Obligatoria para Release | |
| F4-11 | Idempotencia, paginación, límites de tamaño y rate limit | 4.3 | Recomendable | |
| F4-12 | Perfiles de proveedor versionados con estados: en desarrollo → en validación → validado → versionado | 4.4 | Recomendable | Un cambio de formato exige regresión; nunca «compatible con X» sin archivo real |
| F4-13 | Excel BBS (variantes no SCORPIO) con plantillas versionadas | 4.5 | Recomendable | |
| F4-14 | BIM / IFC con el origen de cada propiedad | 4.5 | Futura | |
| F4-15 | Centro de control del proyecto (estado, verificación, discrepancias, plan, aprobación, integridad) | 4.6 | Recomendable | La traza por marca de Fase 2 ya cubre una parte |
| F4-16 | Registro estructurado de errores y paquete de diagnóstico descargable | 4.6 | Recomendable | |

Orden propuesto, respetando las fases: el cierre 1.0 de la Fase 3 no espera a F3-1. Después de congelar, el primer trabajo de esa fase es F3-1; F3-2 y F3-3 solo con permiso. Luego Fase 2+ (F2-1 antes que el resto) y Fase 4 en el orden de `PHASE_4_SPEC.md` §9: 4.1 projects, 4.2 audit, 4.3 API, 4.4 suppliers, 4.5 integrations, 4.6 operación. Los tres conceptos de «versión» siguen separados: `visualization/versions.py` (historial ligero por sesión, sin firma), `projects/versions.py` (formal, con identidad) y `audit/trail.py` (eventos append-only). Ninguno sustituye a otro.
