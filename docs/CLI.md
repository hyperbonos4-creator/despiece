# CLI DESPIECE

Instalación: `uv sync`  
Ejecución: `uv run despiece <comando>`  
API HTTP gemela: [API.md](API.md) (incluye `/api/health`, sesión, download, verificar).

### Variable de entorno obligatoria (aprobación / export APPROVED)

```bash
export DESPIECE_APPROVAL_SECRET='clave-larga-y-protegida'   # ≥16 caracteres
# PowerShell: $env:DESPIECE_APPROVAL_SECRET = '...'
```

Sin esta clave: `review-apply` y cualquier export marcado `APPROVED` fallan.
Debe ser **estable** entre instancias. Un sello `despiece.approval_seal.v1` no verifica:
hay que aprobar de nuevo. Rotar la clave sin migración invalida los sellos ya emitidos
(ver PHASE_1_SPEC / PHASE_4_SPEC).

DWG: hace falta ODA File Converter (`ODAFC_PATH` o la ruta de instalación). Si no está, exporte DXF. No se modifica el DWG original.

## Comandos

| Comando | Fase | Descripción |
|---------|------|-------------|
| `version` | — | Versión del paquete |
| `ui` | 1 | UI web (FastAPI) |
| `view` | 2 | Visualizador CAD ↔ cartilla (`/view?session=`) |
| `inspect-cad` | 1 | Snapshot DXF/DWG → JSON |
| `import-bbs` | 1 | Importa `.sdi` / `.dxf` / `.dwg` / `.xlsx` / `.xls` / `.csv` / `.json` (+ `--sdi`, `--sheet`) → cartilla `IMPORTED_BBS`. Sin filas, sale con error. Figura 51 incompleta: exit 3, archivos escritos, `REVIEW_REQUIRED` |
| `resolver-geometria` | 1 | Acepta la geometría ya escrita de una fila (`--mark`, `--row` si la marca se repite). No inventa tramos. Cubre tramos, ángulos y ganchos |
| `corregir-geometria` | 1 | Corrección geométrica con `--by`, `--reason` y `--evidence`. No reescribe la foto importada. Reconocer un WARNING no basta |
| `aprobar-bbs` | 1 | Verifica y sella solo una cartilla `IMPORTED_BBS` con procedencia firmada al importarla. Sin ese registro no hay sello. Una figura distinta de la importada exige corrección. Una figura 51 incompleta se lee de la geometría, no de las notas |
| `verificar` | 1 | **Verificar cartilla** (PASS / REVIEW_REQUIRED / BLOCKED) |
| `cartilla` | 1 | Cartilla desde JSON de barras |
| `interpret` | 1 | Asistente estructural (anotaciones) |
| `review-init` | 1 | Crea sesión de revisión |
| `review-decide` | 1 | Fija `accepted` / `rejected` / `pending` / `corrected` de un `proposal_id` |
| `review-accept-all` | 1 | Acepta pendientes por `proposal_id` (respeta supuestos) |
| `review-apply` | 1 | Aplica revisión → conciliación → cartilla aprobada + seal. Si queda una especificación `UNRESOLVED` (diámetro desconocido, cantidad indeterminada, corrección que no coincide con las barras, geometría distinta), sale 1, no escribe `*_aprobada*` y deja `*_borrador.json` y `*_conciliacion.json`. La aprobada, cuando cierra, lleva el manifiesto y el sello v3. Exige `--acknowledge-warnings` si hay WARNING y la conciliación ya está cerrada |
| `export-proveedor` | 1 | Pedido Excel/CSV/JSON (bloquea si APPROVED está stale/sin sello) |
| `demo` | 1 | Ejemplo sintético |
| `view` | 2 | Abre viewer CAD ↔ cartilla (`/view?session=…`) |
| `plan-corte` | 3 | Plan 1D desde JSON APPROVED (`--profile` opcional). Exit 2 stale / 4 infactible |

## Ejemplos Fase 1

```bash
# Import SDI
uv run despiece import-bbs examples/real/1001.SDI -o output/bbs

# Import CAD + completar elementos desde SDI
uv run despiece import-bbs examples/real/dxf/uk_sample.dxf --sdi examples/real/1001.SDI -o output/bbs_cad

# Verificar (sin confundir WARNING con aprobada)
uv run despiece verificar examples/real/1001.SDI -o output/verificacion.json

# Verificar CAD con pesos por marca
uv run despiece verificar examples/real/dxf/uk_sample.dxf --sdi examples/real/1001.SDI

# Ingeniero reconoce advertencias → elegible para aprobación
uv run despiece verificar examples/real/1001.SDI --acknowledge-warnings

uv run despiece review-decide revision.json proposal-abc123 --status accepted
# review-apply: si verify tiene WARNING, hace falta el flag explícito
uv run despiece review-apply interpretacion.json revision.json --by "Ing. Pérez" --acknowledge-warnings

# Códigos de salida de verificar
# 0 = PASS (elegible)
# 2 = BLOCKED
# 3 = REVIEW_REQUIRED
```

## API web relacionada

| Método | Ruta | Rol |
|--------|------|-----|
| POST | `/api/sessions` | Subir plano → interpretación |
| PUT | `/api/sessions/{id}/review` | Decisiones; `acknowledge_assumptions` omitido = preservar |
| POST | `/api/sessions/{id}/apply` | Aprobar; Form `acknowledge_warnings`. 409 `RECONCILIATION_UNRESOLVED` si falta destino de una especificación; 409 de WARNING si la conciliación ya cerró |
| POST | `/api/sessions/{id}/verificar` | Informe de verificación |
| POST | `/api/sessions/{id}/accept-all` | Aceptación masiva (`?acknowledge_assumptions=true`) |
| GET | `/api/sessions/{id}/view-model` | View-model CAD↔cartilla (Fase 2) |
| POST | `/api/sessions/{id}/selection` | Selección mark/handle |
| POST | `/api/sessions/{id}/draft-revision` | Clonar approved → draft (registra una versión en el historial) |
| POST | `/api/sessions/{id}/plan-corte` | Plan de corte de la sesión (solo `approved` con sello vigente) |
| GET | `/api/sessions/{id}/download/{kind}` | Descargas verificadas (HMAC + SHA-256 + `approved`) |
| GET | `/corte?session=ID` | Gráfico del plan guardado en esa sesión |

## Fase 2 — Viewer

```bash
# CAD + SDI → sesión viewer
uv run despiece view examples/real/dxf/uk_sample.dxf --sdi examples/real/1001.SDI

# Cartilla JSON ya generada (+ DXF opcional como path de geometría)
uv run despiece view examples/real/dxf/uk_sample.dxf --schedule output/bbs_cad/cartilla.json
```

Abre `http://127.0.0.1:8000/view?session=…`. Flags: `--host`, `--port`, `--no-open`.  
Si el 8000 está ocupado, use otro puerto (`--port 8001`).

```bash
uv run despiece inspect-cad "PLANO.dwg" --out output/snapshot.json
uv run despiece view "PLANO.dwg" --host 127.0.0.1 --port 8001 --no-open
```

`inspect-cad` imprime la unidad original, el factor a milímetros (o un guion si no hay factor) y si ese dato es fiable. Un archivo sin unidades no recibe un factor inventado.

El Fit ignora bloques lejanos y el visor ofrece un selector de encuadre (vista inicial, todo, capas visibles, zonas) más «Fit selección». Un INSERT se dibuja con su geometría; si no tiene, queda el punto de inserción. SOLID/HATCH se dibujan como relleno y las xrefs se avisan sin cargarse.

`despiece view` crea la sesión en `output/web_sessions/<id>/` **antes** de arrancar el servidor, así que la sesión existe aunque el puerto esté ocupado (en ese caso el comando sale con código 3). Una cartilla JSON con `status=approved` se enruta a la ranura aprobada de la sesión (el sello HMAC se vuelve a exigir en cada lectura) para que `plan-corte` y las descargas funcionen; un borrador no entra ahí. El comando registra la primera versión del historial por marca (`aprobada` o `importada`). La URL y el id salen por consola con el formato de Rich: si necesita el id en un script, léalo de la carpeta nueva de sesiones, no de la salida (con color forzado la URL queda partida por códigos ANSI).

## Fase 3 — plan de corte

```bash
uv run despiece plan-corte cartilla_aprobada.json --profile planta.json -o output/corte
```

Solo cartilla `approved` con HMAC vigente. Exit `0` ok, `2` no aprobada o sello inválido, `4` corte imposible.  
Perfil por defecto si no hay `--profile`: varilla 12 m, kerf 3 mm, remanente mínimo 0,50 m.

## Futuros (Fase 4 y MVP+)

| Comando tentativo | Fase |
|-------------------|------|
| `despiece compare-revisions` | 2+ |
| `despiece export-proveedor --profile X` | 4 |
| `despiece audit` | 4 |
