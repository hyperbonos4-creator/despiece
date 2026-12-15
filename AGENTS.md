# AGENTS.md — reglas de trabajo en DESPIECE

## Documentación siempre sincronizada (obligatorio)

Todo cambio se documenta **en el mismo trabajo**, sin excepciones y sin esperar a que se pida:

| Si cambia… | Actualizar |
|------------|------------|
| Un módulo nuevo, renombrado o con otro rol | `docs/MODULES.md` y el árbol de `docs/ARCHITECTURE.md` |
| Una ruta HTTP, un campo del view-model o un evento | `docs/API.md` (y `docs/CLI.md` si hay comando o tabla de rutas) |
| Un comando o flag de la CLI | `docs/CLI.md` |
| Un test nuevo o el resultado de la suite | `docs/TESTING.md` (inventario + contador) |
| Alcance, estado de una fase o pendientes | `docs/ROADMAP.md`, la spec de la fase (`PHASE_*_SPEC.md`) y `README.md` |
| La interfaz (`view.html/js/css`) | `docs/DESIGN_SYSTEM.md` y subir `?v=wsN` en `view.html` |
| Entregables o cierre de fase | `docs/PHASE_2_DELIVERY.md` (o el equivalente de la fase) |

El contador «N passed» debe ser el resultado real de la última suite y coincidir en README, ROADMAP, TESTING, PHASE_2_DELIVERY y DESIGN_SYSTEM. `tests/test_docs_sync.py` vigila lo comprobable (tests, módulos, rutas, contador, versión de caché); lo demás es responsabilidad de quien cambia el código.

Al terminar un cambio: ejecutar la suite completa, corregir lo que `test_docs_sync.py` señale, reconstruir el ZIP (`scripts\make_zip.ps1`) y decir en la respuesta qué documentos se tocaron.

## Límites que no se cruzan sin pedirlo

- No reconstruir el solver de corte (`optimization/cutting_stock.py`, kerf, waste, constraints, plan, validate_input), la arquitectura HMAC (`validation/approval_seal.py`, `validation/artifacts.py`) ni los exportadores.
- No inventar acero de TORRE PARQUE: solo hay un DWG arquitectónico. Las cartillas DEMO se rotulan «NO VÁLIDO PARA FABRICACIÓN».
- Los anchos sticky de UX 1d están congelados (ver `docs/DESIGN_SYSTEM.md`).
- Fase 4 (autenticación, roles, proveedores, pedidos) no se inicia sin decisión explícita.
- No acumular funciones sueltas. El objetivo siguiente es un solo flujo: plano interpretado → elementos que el archivo realmente trae → despiece → corrección en borrador → verificación → aprobación. No se inventan elementos ni barras.
- Ninguna barra se aprueba con información estructural incompleta. Una corrección abre un borrador; no afloja el sello HMAC ni descongela una cartilla aprobada.
- Cada dato conserva su procedencia: marca, bloque, handles y referencia de origen.
- Ninguna equivalencia de diámetro se acepta sin respaldo en el catálogo. `H16` y `16mm` siguen distintos mientras `H16` no esté registrado.

## Entorno

Windows + PowerShell. Probar con `$env:PYTHONUTF8="1"; uv run pytest -q`. No editar archivos con acentos usando `Get-Content`/`Set-Content` (corrompen UTF-8): usar las herramientas de edición o Python.
