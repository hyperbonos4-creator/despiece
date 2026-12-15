# PHASE_2_SPEC.md — Visualizador CAD ↔ cartilla

Especificación **base** de diseño (origen del alcance MVP).  
El resultado implementado y el cierre MVP se certifican en [PHASE_2_DELIVERY.md](PHASE_2_DELIVERY.md).  
No improvisar ampliaciones (p.ej. visor tipo AutoCAD) como si formaran parte del MVP cerrado.

---

## 1. Objetivo

Permitir inspección visual bidireccional entre plano CAD y cartilla, detectar omisiones/asociaciones erróneas, **sin modificar automáticamente** información aprobada.

Sello de producto: el ingeniero **ve** de dónde salió cada marca.

---

## 2. Alcance / fuera de alcance

### Incluye
- Abrir DXF (y DWG vía conversión ya existente).
- Render 2D del modelspace (capas on/off).
- Tabla de cartilla sincronizada.
- Selección marca → resaltar entidades CAD.
- Selección entidad CAD → localizar fila(s).
- Panel de detalle (dims A–K, figura, Ø, qty, pesos calc/decl, elemento, source).
- Lista de no asociados / sin handle.
- Diff ligero entre dos revisiones de plano (opcional MVP+).
- Guardia read-only si `Schedule.status==approved`.

### No incluye (Fase 2)
- Edición geométrica del DWG.
- Reinterpretación automática al hacer click.
- Optimización de corte.
- Multiusuario.

### Dirección siguiente (no reabre el cierre ni inicia la Fase 4)

Conectar la interpretación del plano con los elementos que el archivo realmente trae y con su despiece. La corrección abre un borrador. La aprobación sigue el sello existente: una barra con información estructural incompleta no se aprueba, cada dato conserva su procedencia y un diámetro nuevo solo entra si el catálogo lo respalda. Proveedores y pedidos quedan en Fase 4. Ver `docs/ROADMAP.md`, «Dirección siguiente».

---

## 3. Paquete `visualization/` (submódulos)

```
visualization/
  __init__.py
  cad_viewer/
    renderer.py       # SVG/Canvas/WebGL 2D desde DrawingSnapshot
    layers.py         # Visibilidad y estilos por capa
    camera.py         # Pan/zoom/fit_bbox
    zones.py          # Zonas por densidad y build_fit (todo, capas visibles, zonas, inicial)
  schedule_viewer/
    table.py          # Filas Schedule + filtros
    detail_panel.py   # Props de marca seleccionada
  linking/
    index.py          # Índices mark↔handle↔xy↔element
    resolve.py        # Resolución tolerante (handle faltante → xy+mark)
  selection/
    sync.py           # Event bus selección bidireccional
  overlays/
    highlight.py      # Resaltado entidades / bbox
    badges.py         # (opcional) marcadores; NO overlays comerciales ruidosos
  compare/
    revision_diff.py  # Diff entidades/attribs entre dos snapshots
  read_only_guard/
    policy.py         # Bloquea mutaciones si approved
  discrepancies.py    # CAD ↔ cartilla: conflictos y pendientes de revisión
  traceability.py     # Cadena de 7 etapas por marca (+ history)
  versions.py         # Historial de versiones por marca (no firmado)
  session_plan.py     # Lee el plan de la sesión con HMAC + SHA-256
  cut_plan_svg.py     # Dibuja un plan ya calculado
  api.py              # Fachada usada por web/cli (build_view_model)
```

---

## 4. Contratos de datos (entrada)

Reutiliza Fase 1; **no** inventar un segundo modelo:

| Campo | Uso en viewer |
|-------|----------------|
| `BarInstance.cad_handle` / mark `source_refs` | Link primario |
| `BarMark.cad_handles` / `BarMark.locations_xy` | **Preservados al agrupar** (paso 1 ✓) |
| `BarInstance.location_xy` | Fallback espacial |
| `original_mark` | Clave UI |
| `DrawingSnapshot.entities` (INSERT + attribs) | Geometría/attribs |
| `VerificationReport` | Badge PASS/WARNING/BLOCKED por marca si aplica |

### Índice de linking (`linking/index.py`)

```text
Input: Schedule + DrawingSnapshot (+ opcional list[BbsRow])
Output:
  by_mark: mark → {handles[], points[], element, row}
  by_handle: handle → {marks[]}
  orphans_cad: handles BBS sin marca en cartilla
  orphans_schedule: marcas sin handle ni xy
```

Regla: un INSERT puede mapear 1 marca; si hay ambigüedad → WARNING en panel, no auto-merge.

---

## 5. Comportamiento por submódulo

### 5.1 `cad_viewer.renderer`
- Entrada: `DrawingSnapshot`, viewport, layer filters.
- Salida: escena renderizable (preferir SVG o canvas 2D en web).
- Debe respetar unidades del snapshot (`units_hint`).
- Performance: UK DXF ~10 MB — paginar/LOD o culling por viewport en MVP+; el renderer actual dibuja además círculos, arcos, cotas, bloques y rellenos (ver abajo).
- `fit_bbox`: el encuadre sale de la geometría (línea, polilínea, círculo, arco) más bloques y textos que caen dentro de un 10 % del lado mayor. Una inserción aislada no desplaza la planta. Un dibujo compuesto solo por bloques sigue usando todos sus puntos. No se borra nada del DWG.
- Rellenos: SOLID/TRACE y HATCH van bajo la geometría y no mueven el encuadre. Xrefs: se declaran en `drawing.xrefs` y se avisan; no se abren.
- `zones.build_fit`: ofrece `all`, `visible` y zonas (rejilla 64 × 64 de densidad; una línea larga no une zonas). La vista inicial salta a la zona principal solo si reúne ≥ 80 % de la geometría y ocupa ≤ 40 % del área, y lo avisa. No identifica plantas.
- Cliente (`view.js`): rueda, arrastre, zoom por ventana (botón o Mayús + arrastre, Esc cancela), coordenadas del cursor, bloqueo y color por capa y configuraciones de capas guardadas por sesión en el navegador (nada de esto modifica el plano ni la cartilla), selector de encuadre y «Fit selección». Seleccionar una marca conserva la cámara y solo se acerca si la marca queda fuera de pantalla.

### 5.2 `schedule_viewer`
- Columnas mínimas: marca, Ø, figura, corte, qty, peso calc, peso decl, elemento, estado link (ok/orphan).
- Click fila → `selection.sync.select_mark(mark)`.
- Filtros: elemento, Ø, solo WARNING, solo sin link.

### 5.3 `selection.sync`
- Eventos: `MarkSelected`, `EntitySelected`, `Clear`.
- Un solo “focus” activo.
- No escribe en `Schedule`.

### 5.4 `overlays.highlight`
- Resalta handles del índice; si solo hay xy, dibuja marcador en punto INSERT.
- Color distinto para orphan CAD vs orphan schedule.

### 5.5 `compare.revision_diff` (MVP+)
- Entrada: dos `DrawingSnapshot` o dos listados BBS.
- Salida: added/removed/changed marks (por `original_mark`).
- No auto-aplica cambios a cartilla aprobada.

### 5.6 `read_only_guard.policy`
```text
if schedule.status == "approved":
    deny: edit mark, re-import overwrite, auto-fix from viewer
    allow: view, filter, export copy, “crear revisión borrador”
```
“Crear revisión borrador” clona schedule a `draft` y limpia `approval_content_hash`.

### 5.7 `discrepancies`
Compara solo lo que el CAD declara: cantidad, diámetro, handle duplicado, elemento distinto y `handle_missing` son `conflict`; marca sin vincular, CAD sin asociar y decisión pendiente son `review`. Un atributo vacío no es un conflicto. Sin `ReviewSession` lo dice; no inventa decisiones.

### 5.8 `traceability`
Siete etapas por marca (plano CAD, cartilla, comparación, verificación, revisión, aprobación, plan de corte) con estados `ok`, `warn`, `conflict`, `pending`, `missing`, `blocked`. Una etapa sin dato queda `missing` o `pending`, nunca `ok`. La etapa del plan usa el mismo control que la descarga.

### 5.9 `versions`
Cada sesión guarda fotos compactas de la cartilla (`importada`, `aprobada`, `borrador_desde_aprobada`). `trace.history` indica por marca si aparece, cambia (incluido el nombre comercial), sigue igual o desaparece; `changed` es verdadero si cambia, desaparece o aparece después de la primera versión. No está firmado, no interviene en la aprobación ni en el plan, y una sesión anterior al registro no tiene historial (y lo dice). El versionado formal de cartillas e imports es de Fase 4.

---

## 6. API / CLI previstos

| Interfaz | Contrato |
|----------|----------|
| `despiece view <dxf> [--sdi] [--schedule json]` | Abre UI viewer |
| `GET /api/sessions/{id}/view-model` | `{drawing (+fit, xrefs), schedule, link_index, verification, discrepancies, trace (+history), …}` — ver API.md |
| `POST /api/sessions/{id}/selection` | `{mark? handle?}` → echo selección (stateless ok) |

Respuestas JSON versionadas (`schema_version: 1`).

---

## 7. UI (web)

- Layout: plano (izq/full) + cartilla (der) + detalle (abajo o drawer).
- No cards decorativas en hero; herramienta de trabajo.
- El viewer **no** es el importador: botones “Importar/Verificar” siguen flujos Fase 1.

---

## 8. Criterios de cierre Fase 2

Checklist de desarrollo (ver `PHASE_2_DELIVERY.md` — MVP cerrado 2026-12-02):

- [x] Bidireccional mark ↔ entidad en `uk_sample.dxf` (80 marcas) — tests
- [x] Orphans listados
- [x] Read-only en approved verificado por test
- [x] Panel muestra tres pesos
- [x] Test E2E link_index: ≥95% marcas con handle o xy
- [x] Documentación de API view-model en API.md
- [x] **Auditoría integral externa** R1–R9 (ZIP 10) — MVP aceptado; planos grandes / renderer completo = MVP+

---

## 9. Dependencias / riesgos

- DXF grandes: rendimiento render. TORRE PARQUE (16 567 entidades) abre y navega; no es el límite de un plano estructural denso.
- El renderer dibuja LINE, LWPOLYLINE, CIRCLE, ARC, el texto de cota con sus líneas y la geometría de INSERT (hasta 64 primitivas por bloque, transformadas al mundo). Si el bloque no tiene geometría utilizable, queda un punto del tamaño del texto, no un círculo de varias unidades. TEXT/MTEXT salen a la altura del CAD (y con su giro); si falta, usan la mediana del dibujo, nunca 12 unidades fijas. SOLID/TRACE y HATCH se dibujan como relleno bajo la geometría. Las xrefs se declaran y avisan, no se abren. No es un AutoCAD: no hay patrones de sombreado ni edición. El HATCH se aplana a polígonos (tope 32 contornos y 600 puntos).
- `fit_bbox` no usa inserciones lejanas. Dibujos solo de bloques conservan el encuadre completo. Las zonas dependen del tamaño de la rejilla: son ayuda de navegación.
- Element_mark vacío ya mitigado con SDI merge (Fase 1).
- Algunos INSERT sin handle usable → fallback xy.
- No depender de AutoCAD COM en el MVP web. DWG entra por `ezdxf.addons.odafc`.
- Un plano arquitectónico sin atributos BBS produce 0 marcas. No se fabrica a partir de esa lectura.
