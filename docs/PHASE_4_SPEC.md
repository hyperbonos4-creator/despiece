# PHASE_4_SPEC.md — Plataforma profesional

Proveedores certificados, proyectos, auditoría, API estable, integraciones.

---

## 1. Objetivo

Convertir el núcleo en plataforma usable por empresas: multi-proyecto, trazabilidad forense, conectores de proveedor **validados**, API para terceros.

---

## 2. Separaciones críticas (evitar duplicar conceptos)

### 2.1 `models/project.py` vs paquete `projects/`

| | `models/project.py` (hoy) | `projects/` (Fase 4) |
|--|---------------------------|----------------------|
| Qué es | DTO Pydantic en memoria | Servicio de aplicación + persistencia |
| Contiene | name, drawings[], bars[], schedules[] | CRUD, versiones, permisos, storage |
| Relación | El DTO puede vivir como `projects.models.ProjectEntity` o quedar como schema API | Orquesta bbs/validation/review |

**Decisión:** no borrar `models/project.py` hasta migrar schemas; `projects/` es capa nueva.

### 2.2 `export/supplier.py` vs `suppliers/`

| | `export/supplier.py` (hoy) | `suppliers/` (Fase 4) |
|--|----------------------------|-------------------------|
| Qué es | Export **genérico** cm/Excel/CSV/JSON | Perfiles por proveedor + validadores |
| Compatibilidad | “estilo digitación DL-NET” — **no** nativa certificada | Solo anunciar tras validar archivo real |
| Relación | Se convierte en `suppliers/profiles/generic.py` o se llama desde ahí | `base.SupplierAdapter` + perfiles |

**Regla de producto:** prohibido marketing “compatible con X” sin test de regresión del formato X.

**`projects/versions.py` ≠ `visualization/versions.py`.** El segundo ya existe (Fase 2): guarda fotos compactas de la cartilla por sesión para mostrar cambios por marca en el inspector. No está firmado, no sirve para aprobar y no es un registro de auditoría. El versionado de Fase 4 será el formal (por proyecto, con identidad autenticada y huellas) y no debe confundirse con él.

---

## 3. Paquetes

```
projects/
  service.py          # create/open/list projects
  store.py            # filesystem o DB
  versions.py         # versionado cartillas / imports (formal, firmado; ≠ visualization/versions.py)
  batch.py            # lotes de archivos

suppliers/
  base.py             # SupplierAdapter protocol
  registry.py
  profiles/
    generic.py        # actual export/supplier
    ferrosvel.py      # solo tras evidencias
    …
  validate_export.py  # schema del perfil

audit/
  trail.py            # append-only events
  hash.py             # file hashes (CAD, SDI, schedule)
  reports.py          # expediente de cartilla

api/                  # o evolucionar web/app.py
  rest/
  auth/
  schemas/

integrations/
  excel_bbs/          # otras cartillas Excel
  bim_ifc/            # media prioridad
```

---

## 4. Auditoría (mínimo obligatorio)

Cada cartilla APPROVED debe poder responder:

| Campo | Descripción |
|-------|-------------|
| source_files[] | path + sha256 + imported_at |
| importer_version | `despiece.__version__` |
| verification_report_id | último verify |
| reviewer | id/nombre |
| reviewed_at | UTC |
| corrections[] | before/after + motivo |
| approval_content_hash | huella |
| export_artifacts[] | hashes de Excel/pedido |

Eventos append-only: `imported`, `verified`, `warning_acked`, `corrected`, `approved`, `exported`, `invalidated`.

### Continuidad / rotación de `DESPIECE_APPROVAL_SECRET`

En Fase 1 el HMAC usa una sola clave de entorno. En Fase 4:

- Identificador de clave (`kid`) en el registro firmado.
- Rotación con ventana de verificación multi-clave (actual + anteriores).
- Preferible migrar a firma asimétrica (clave privada solo en servicio de aprobación).
- Sin procedimiento de migración, cambiar la clave invalida cartillas APPROVED vigentes.

---

## 5. Adaptador de proveedor (`suppliers/base.py`)

```text
Protocol SupplierAdapter:
  name: str
  figure_map: dict[str,str]
  length_unit: cm|m
  round_rules: …
  required_columns: list[str]
  export(schedule) -> files
  validate(schedule) -> list[CheckResult]   # reutiliza severidades
```

Perfil **generic** = comportamiento actual de `export/supplier.py`.

---

## 6. API estable (ampliación)

Además de rutas Fase 1 (ver API.md):

| Método | Ruta | Rol |
|--------|------|-----|
| CRUD | `/api/projects` | Proyectos |
| POST | `/api/projects/{id}/import` | BBS/CAD |
| POST | `/api/projects/{id}/verify` | Verificar |
| POST | `/api/projects/{id}/approve` | Aprobar con ack |
| GET | `/api/projects/{id}/audit` | Expediente |
| POST | `/api/projects/{id}/export/{profile}` | Proveedor |

Auth: token/API key mínimo en MVP plataforma; RBAC (viewer/engineer/admin) en MVP+.

---

## 7. Seguridad

- Mismos invariantes de Fase 1 en API (no bypass).  
- No sobrescribir approved: nueva versión.  
- Secrets fuera del repo.  
- Rate limit básico en API pública.

---

## 8. Criterios de cierre Fase 4

Dos niveles. Antes esta lista y la de `ROADMAP.md` decían cosas distintas (aquí se aceptaba un perfil de proveedor «pendiente sin claim falso»; el roadmap exigía uno validado con archivo real; el roadmap pedía también regresión multiproyecto y esta spec, OpenAPI). Ahora son la misma.

**Fase 4 MVP**

- [ ] `projects/` con almacenamiento local versionado y `schema_version`  
- [ ] Audit trail completo en un caso UK, append-only  
- [ ] `SupplierAdapter` + perfil `generic` migrado; cualquier perfil real, documentado como pendiente **sin claim falso**  
- [ ] API con los mismos motores que CLI y web, documentada con OpenAPI  
- [ ] Tests de no-regresión de aprobación y verificación  

**Fase 4 Release**

- [ ] ≥1 perfil de proveedor **validado** con archivo real del proveedor  
- [ ] Colección de regresión multiproyecto  
- [ ] Permisos por rol (viewer / engineer / admin)  
- [ ] Respaldo y recuperación comprobados; restaurar nunca reactiva una aprobación  

El MVP no autoriza decir «compatible con X». Solo el Release, y solo para el proveedor validado.

---

## 9. Prioridad relativa

1. Audit + versionado (confianza)  
2. API estable  
3. Perfiles proveedor  
4. BIM/IFC  
5. Multiusuario cloud

Subfases de implementación, en ese orden: 4.1 `projects/`, 4.2 `audit/`, 4.3 `api/`, 4.4 `suppliers/`, 4.5 `integrations/`, 4.6 operación (multiusuario, respaldos, monitoreo).

---

## 10. Refuerzos propuestos (sin iniciar)

Propuestas clasificadas; la tabla completa con ids (F4-1 … F4-16) está en `ROADMAP.md`, «Ampliaciones propuestas». La Fase 4 sigue sin iniciar y no empieza sin decisión explícita. Las clases son **Obligatoria**, **Recomendable** y **Futura**.

| Bloque | Obligatoria | Recomendable | Futura |
|--------|-------------|--------------|--------|
| `projects/` (4.1) | Revisión como entidad (id, autor, justificación, fecha, reaprobación); `schema_version` y migraciones con respaldo previo; respaldo y recuperación (Release) | Bloqueo de concurrencia | Base de datos transaccional |
| `audit/` (4.2) | Evento completo: id único, UTC, actor, objeto, antes/después, motivo, hashes, versión del motor, id de aprobación | Cadena de hashes entre eventos; expediente descargable PDF/JSON | — |
| `api/` (4.3) | `/api/v1/`, errores estructurados, OpenAPI, API key; RBAC por acción (Release) | Idempotencia, paginación, límites de tamaño, rate limit | — |
| `suppliers/` (4.4) | Ninguna compatibilidad anunciada sin archivo real | Perfiles versionados con estados: en desarrollo → en validación → validado → versionado | Un conector de maquinaria por fabricante |
| `integrations/` (4.5) | — | Excel BBS con plantillas versionadas | BIM/IFC conservando el origen de cada propiedad |
| Operación (4.6) | Restaurar no reactiva una aprobación | Centro de control del proyecto; registro de errores y paquete de diagnóstico | — |

Dos precisiones de diseño:

- **Prefijo de la API.** La tabla de la sección 6 usa `/api/projects`. Si se acepta F4-9, las rutas pasan a `/api/v1/projects` y las actuales de Fase 1 se conservan sin cambios.
- **Tres conceptos de «versión».** `visualization/versions.py` (historial ligero por sesión, sin firma, ya existe), `projects/versions.py` (formal, con identidad autenticada y huellas) y `audit/trail.py` (eventos append-only) no se mezclan ni duplican responsabilidades. Que una restauración de un proyecto vuelva a un estado antiguo no vuelve a validar su aprobación: se aprueba de nuevo.
