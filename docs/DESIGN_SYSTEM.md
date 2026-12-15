# DESIGN_SYSTEM — Dirección visual y uso de UI UX Pro Max

Documento de proyecto para el asistente de desarrollo y para auditoría de producto.  
**No** es una dependencia de runtime de la aplicación DESPIECE.

Fuente externa (herramienta de diseño para agentes):  
[ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) · MIT · NextLevelBuilder

---

## 1. Principio rector

DESPIECE es una **estación de trabajo de ingeniería**, no un panel SaaS genérico.

- Precisión, densidad de información y controles claros.
- El ingeniero debe ver de dónde sale cada marca y cada kilogramo.
- La IA **no** decide sola el aspecto del producto: aplica este brief + recomendaciones de la skill, siempre subordinadas a la arquitectura Fase 1–2.

UI UX Pro Max aporta catálogos (estilos, tipografías, UX, iconografía, densidad).  
**No** aporta render DXF, linking `cad_handles`↔`BarMark`, ni lógica de aprobación.

**Separación obligatoria:** instalar la skill en Cursor ≠ haber terminado el pase visual. El MVP de Fase 2 se cierra por auditoría funcional (ZIP 10), no por estética.

---

## 2. Gates

| Paso | Condición | Acción |
|------|-----------|--------|
| A | Fase 2 MVP congelada | **Hecho** — [PHASE_2_DELIVERY.md](PHASE_2_DELIVERY.md) |
| B | Auditoría integral F2 (R1–R9) | **Hecho** — ZIP 10 aceptado |
| C | Hallazgos críticos sync/seguridad/F1 | Corregir antes de rediseñar |
| D | Instalar skill en el repo (asistente) | **Hecho** — `.cursor/skills/ui-ux-pro-max/` (excluida del ZIP de producto) |
| E | Pase UX Engineering Workstation + pruebas + **auditoría visual** | **Hecho** — UX 1d aceptado (congelar sticky; no retocar columnas) |

---

## 3. Cómo instalarlo (solo skill del asistente)

```bash
npm install -g ui-ux-pro-max-cli
cd C:\Users\Hide\Desktop\despiece
uipro init --ai cursor
```

No añadir la herramienta a `pyproject.toml` / runtime.

---

## 4. Brief — «Engineering Workstation»

| Parámetro | Valor guía |
|-----------|------------|
| Fondo | Grafito / gris neutro (no crema genérico / no púrpura SaaS) |
| Paneles | Separación clara; sin cards decorativas en herramientas |
| Acentos | Solo selección, WARNING, BLOCKED, APPROVED |
| Tablas | Densidad **8/10** |
| Tipografía | Técnica (p.ej. IBM Plex); mono en handles/cotas |
| Movimiento | **1/10** |
| Variación | **3/10** |

### Superficies prioritarias

1. Visualizador `/view`  
2. Tablas de despiece  
3. Flujo de revisión / aprobación (`/`)  
4. Dashboard proyectos — solo Fase 4  

---

## 5. Flujo del asistente en el pase UX

1. Analizar templates/CSS existentes.  
2. Consultar UI UX Pro Max **subordinado** a este brief.  
3. Cambios acotados CSS/layout; listar archivos.  
4. **No tocar** `validation/`, `bbs/`, linking, HMAC, export gates.  
5. No cambiar contratos `view-model` salvo presentación.  
6. `uv run pytest` + smoke `despiece view`.  
7. Registrar el pase aquí y regenerar ZIP para **auditoría visual**.

### Prohibiciones

- Rediseño total del repo.  
- Landing marketing.  
- Cards/pills/degradados “AI default”.  
- Animaciones que distraigan de cotas/selección.  
- Empaquetar la skill o `node_modules` en el ZIP de producto.

---

## 6. Criterios de aceptación del pase UX

- Jerarquía plano | cartilla | detalle en monitores anchos.  
- Selección / warning / approved legibles (contraste + etiqueta, no solo color).  
- Tablas usables con 80+ marcas.  
- Read-only / borrador obvios.  
- Suite F1+F2 verde.  
- Auditoría visual externa del ZIP de UX (aparte del cierre MVP F2).

---

## 7. Relación con fases

| Fase | Rol |
|------|-----|
| 1 / 1b | Cerrada — no reabrir por estética |
| 2 MVP | **Cerrada** funcionalmente; este documento gobierna la pista UX |
| 2+ | Renderer/`compare`/manifiesto — no confundir con UX |
| 3 | Reutilizar patrones de estación (cuando se autorice) |
| 4 | Dashboard con el mismo brief |

---

## 8. Registro de pases

| Fecha | Disparador | Resultado | Auditoría visual |
|-------|------------|-----------|------------------|
| 2026-12-02 | Gate B + inicio UX | Pase 1 iniciado (skill + primera pasada CSS) | Pendiente |
| 2026-12-02 | Ciclo exclusivo UX (post-aceptación docs) | **Pase 1b** (identidad EW). | Parcial |
| 2026-12-02 | Auditoría visual → **UX 1c** | Responsive ≤900: cartilla con altura mínima real; detalle colapsable; 1ª columna sticky; hint «Deslizar →»; `tokens.css` unificado; fallback tipográfico Segoe/system; desktop 1100/1440 conservado. | Parcial |
| 2026-12-02 | Auditoría UX 1c → **UX 1d** | Prioridad móvil + anchos sticky verificables; scroll en contenedor; Playwright app+viewer; helpers post-scroll + doc checks. | **Aceptado** |

### Checklist UX 1d (cerrado)

- [x] ≤900 px: cartilla usable; detalle colapsable
- [x] Propuestas: Elemento/Estado/Advertencias sin solape (72/96/128 → left 0/72/168)
- [x] Viewer: Marca/Ø/Link sin solape (48/52/72 → left 0/48/100)
- [x] Scroll horizontal en `.table-wrap` / `.table-scroll`; sin overflow de página
- [x] Sticky re-chequeado **después** de `scrollLeft`; `scrollX === 0`
- [x] 1100 / 1440 px composición lateral conservada
- [x] ≥80 marcas; tokens compartidos; Playwright app + viewer
- [x] Suite Windows 147 passed (referencia del cierre UX 1d)

**Congelado:** no modificar anchos sticky salvo regresión real.  
La suite posterior a ese cierre está en **381 passed** (cámara, Fase 3, visor, estación de trabajo, unidades CAD, asociación geométrica, interpretación de la casa, integridad técnica de la conciliación y procedencia firmada). Eso no reabre los anchos.

### Controles de la estación en `/view` (sin tocar los anchos sticky)

Añadidos después del cierre UX 1d. Siguen el mismo brief (sobrios, sin color decorativo; el acento solo marca estado):

| Control | Dónde | Notas |
|---------|-------|-------|
| Selector de encuadre + `Fit` + `Fit selección` | `.view-actions` (con `flex-wrap`, sin desbordar a 390 px) | El selector se oculta si no hay plano; `Fit selección` queda deshabilitado sin selección |
| `.fit-note` | Sobre el plano | Aviso azul neutro cuando la vista inicial es una zona |
| `Zoom ventana`, rectángulo, coordenadas del cursor | Sobre el plano | Esc cancela; Mayús + arrastre equivale al botón |
| Bloqueo, color y «Aislar» por capa; configuraciones guardadas | Dock de capas (6 columnas por fila) | Solo en pantalla, por sesión en el navegador |
| `.xref-note` | Sobre el plano | Rojo suave: xrefs sin resolver |
| Panel de discrepancias | Columna derecha | `data-state`: conflicto / revisar / limpio |
| Trazabilidad (`.trace-*`) e historial (`.trace-history`, `.hist-*`) | Inspector | Estados ok / warn / conflict / pending / missing / blocked con etiqueta de texto, no solo color; «Hubo cambios» en ámbar |

Versión de caché de `view.js`, `view.css` y `barshape.js`: `?v=ws10` (subirla en `view.html` con cada cambio). La estación de revisión carga `app.js?v=ws14`: cada fila guarda `proposal_id` además del rótulo del plano, un 409 de conciliación muestra las especificaciones pendientes sin ofrecer el reconocimiento de WARNING como salida, y desde la misma estación se carga una cartilla SDI, Excel, CSV o JSON, se acepta la longitud de corte de una figura incompleta y se aprueba con el mismo sello.

La estación `ws10` dibuja el esquema de tramos en la cartilla y en el inspector, explica el conflicto CAD ↔ cartilla aparte de la diferencia de pesos, acerca el plano al elegir una marca, mide dos puntos en las unidades del archivo y deja arrastrar el ancho de capas, el de la cartilla y el alto del inspector. Los anchos sticky de UX 1d no cambian.
