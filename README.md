# DESPIECE

**Automatización, cuantificación, verificación y gestión de acero de refuerzo** — no “otra IA que interpreta planos”.

Aprobación humana obligatoria. Validación independiente. Trazabilidad de cada kilogramo.

```
DWG / DXF / SDI / Excel → extracción → Verificar cartilla → revisión ingeniero → pedido / fabricación
```

---

## Documentación maestra

| # | Documento | Contenido |
|---|-----------|-----------|
| 1 | **README.md** (este) | Qué es, instalación, estado |
| 2 | [docs/ROADMAP.md](docs/ROADMAP.md) | 4 fases, prioridades, criterios de cierre |
| 3 | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Motores, flujos, comunicaciones |
| 4 | [docs/MODULES.md](docs/MODULES.md) | **Cada** paquete/submódulo: I/O y deps |
| 5 | [docs/PHASE_1_SPEC.md](docs/PHASE_1_SPEC.md) | Núcleo certificado: pesos, validaciones, aprobaciones |
| 6 | [docs/PHASE_2_SPEC.md](docs/PHASE_2_SPEC.md) | Spec visualizador CAD ↔ cartilla |
| 6b | [docs/PHASE_2_DELIVERY.md](docs/PHASE_2_DELIVERY.md) | Congelación MVP F2 para auditoría |
| 6c | [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md) | Dirección visual + **cuándo** usar UI UX Pro Max |
| 7 | [docs/PHASE_3_SPEC.md](docs/PHASE_3_SPEC.md) | Corte, desperdicio, plan de fabricación |
| 8 | [docs/PHASE_4_SPEC.md](docs/PHASE_4_SPEC.md) | Proveedores, proyectos, audit, API |
| 9 | [docs/CLI.md](docs/CLI.md) · [docs/API.md](docs/API.md) | Comandos y rutas HTTP |
| 10 | [docs/TESTING.md](docs/TESTING.md) | Suite, regresiones, certificación |

Leer **PHASE_1_SPEC** + **MODULES** antes de tocar código.  
Leer **PHASE_2_SPEC** completo antes de iniciar el visualizador.

**Regla de documentación:** todo cambio de código, de comportamiento, de pruebas o de contrato se documenta en el mismo trabajo, en todos los `.md` afectados (README, ARCHITECTURE, MODULES, API, CLI, TESTING, ROADMAP, la spec de la fase y DESIGN_SYSTEM si toca la interfaz). Los contadores de pruebas se actualizan con el resultado real de la última suite. La regla completa (qué cambio obliga a tocar qué documento) está en [AGENTS.md](AGENTS.md) y la vigila `tests/test_docs_sync.py`.

---

## Estado

| Fase | Estado |
|------|--------|
| 1 / 1b Núcleo + integridad aprobación/export | **Cerrada** (HMAC, gate export, UK 80/4260) |
| 2 Visualizador CAD ↔ cartilla | **MVP entregado y ampliado a estación de trabajo.** Encuadre por zonas y selección, zoom por ventana, coordenadas, bloqueo/color de capas, SOLID/HATCH, xrefs declaradas, panel de discrepancias, trazabilidad de 7 etapas e historial de versiones por marca. UX 1d congelada |
| 2-UX Engineering Workstation | **Aceptada** — [DESIGN_SYSTEM](docs/DESIGN_SYSTEM.md) |
| 3 Optimización de corte | **Cerrada en alcance 1.0** — MVP 1D congelado. Acta: [DESPIECE_1.0_CIERRE](docs/DESPIECE_1.0_CIERRE.md) §7 (laboratorio P15). Siguen abiertas la figura 00 en un plan aislado y el HMAC sin la clave |
| 4 Plataforma | Spec lista — sin iniciar. Criterios de cierre en dos niveles (MVP y Release), iguales en ROADMAP y PHASE_4_SPEC |

**Ampliaciones propuestas:** la tabla clasificada (obligatoria, recomendable, futura, externa) está en [ROADMAP.md](docs/ROADMAP.md), «Ampliaciones propuestas». Son planificación: no cambian los criterios de cierre de las Fases 2 y 3 ni inician la Fase 4.

**Dirección siguiente (2026-12-13):** cerrar el flujo plano → interpretación → elemento que el archivo trae → despiece → corrección en borrador → verificación → aprobación → cartilla. La normalización de unidades CAD a milímetros está cerrada: un archivo sin unidades no se convierte y una geometría ambigua no deja una longitud. Estar a menos de 5 m no vincula esa geometría: sin líder o sin el mismo bloque queda como candidata. Sin funciones sueltas, sin inventar armaduras y sin iniciar proveedores (Fase 4). Una barra incompleta no se aprueba. Cada dato conserva su procedencia. Una equivalencia de diámetro solo entra con respaldo en el catálogo. Detalle en [ROADMAP.md](docs/ROADMAP.md), «Dirección siguiente».

**Capas (no mezclar):** verificación → elegibilidad → aprobación humana + huella SHA-256 + **sello HMAC v2**.  
Suite vigente: **377 passed** (0 omitidas en esta máquina). El cierre UX 1d se certificó en 147; después entraron cámara, Fase 3, el visor, la estación, el gráfico del plan, la normalización de unidades CAD, la asociación geométrica, la prueba de la casa sintética, la integridad técnica de la conciliación y el cierre de procedencia de la auditoría.  
Detalle: [PHASE_1_SPEC](docs/PHASE_1_SPEC.md) · módulos: [MODULES.md](docs/MODULES.md).

## Piloto TORRE PARQUE (2026-12-02)

Fuente: `ARQ_EDIFICIO PARQUE TORRE PLANEX.dwg` (arquitectura, no despiece). ODA File Converter leyó el DWG. Inspección: 16 567 entidades, 182 capas, unidades en metros, 0 marcas BBS.

| Comprobación | Resultado |
|--------------|-----------|
| Importación CAD | El snapshot sale. No hay diámetros, estribos ni cantidades de acero |
| Visor | http://127.0.0.1:8001 — plantas visibles tras el Fit nuevo |
| Encuadre | De ~2,6 millones de unidades a **971 × 711** |
| Navegación | Rueda, arrastre, Fit y ocultar `A-MUROS` comprobados |
| Plan de corte del edificio | No. Sin cartilla no hay fabricación |

Los PDF del mismo paquete son láminas arquitectónicas. No se inventan armaduras. El corte de Fase 3 de este edificio no existe.

La cartilla sintética está en `output/TORRE_PARQUE_DEMO` (no entra en el ZIP del programa). Verificación 14/14 en los dos escenarios. Aprobación de prueba con HMAC y plan de corte: 4 diámetros en `exact_dp` (12 m) y 4 en `heuristic_ffd` (6 m y 12 m). Los dos PDF, de una página, se inspeccionaron: el exacto en metros y el FFD en centímetros. Excel, CSV y JSON acompañan a cada uno. Esos números no son el acero del edificio. La clave local de estas pruebas no se usa para aprobar obra real.

---

## Instalación y uso rápido

```bash
uv sync
# Obligatoria para aprobar / exportar APPROVED (HMAC del sello de aprobación):
export DESPIECE_APPROVAL_SECRET='clave-larga-y-protegida'
# Windows PowerShell: $env:DESPIECE_APPROVAL_SECRET = '...'
uv run pytest
uv run despiece import-bbs examples/real/1001.SDI -o output/bbs
uv run despiece verificar examples/real/dxf/uk_sample.dxf --sdi examples/real/1001.SDI
uv run despiece ui
```

Más: [CLI.md](docs/CLI.md) · [API.md](docs/API.md) · sello en [PHASE_1_SPEC](docs/PHASE_1_SPEC.md).

Al actualizar una instalación que todavía tenga sellos `despiece.approval_seal.v1`, esas cartillas hay que aprobarlas de nuevo. Un sello v2 se sigue verificando. Una aprobación con manifiesto de conciliación usa `despiece.approval_seal.v3`.

## ZIP limpio

```powershell
powershell -ExecutionPolicy Bypass -File scripts\make_zip.ps1
```

Excluye `.venv`, `.git`, `output`, **`__pycache__` anidados** y `*.pyc` (validado al empaquetar).
