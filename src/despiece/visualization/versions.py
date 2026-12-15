"""Historial de versiones de la cartilla, para ver qué le pasó a cada marca.

Cada versión es una foto compacta de las marcas (solo valores comparables) con
el evento que la originó. No sustituye al sello HMAC ni a los artefactos
aprobados: no se firma, no se usa para aprobar y no se puede hacer pasar por
una cartilla. Sirve únicamente para mostrar cambios al ingeniero.

Solo hay historial desde que existe el registro: una sesión anterior muestra
«sin versiones registradas» en vez de inventar un pasado.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from despiece.models.schedule import Schedule, effective_link_id

# Valores de la fila que se comparan entre versiones, en el orden en que se muestran.
FIELDS = (
    "diameter",
    "figure",
    "A",
    "B",
    "C",
    "D",
    "E",
    "F",
    "G",
    "H",
    "J",
    "K",
    "cut_length_m",
    "quantity",
    "total_length_m",
    "total_weight_kg",
    "declared_weight_kg",
    "elements",
    "notes",
)

# (nombre mostrado, clave en la foto): la marca comercial va primero.
COMPARED = (("mark", "_mark"), *((f, f) for f in FIELDS))

EVENT_LABELS = {
    "importada": "Importada",
    "aprobada": "Aprobada",
    "borrador_desde_aprobada": "Borrador creado desde la aprobada",
}

EMPTY_NOTE = (
    "Esta sesión no tiene versiones registradas: se creó antes del registro "
    "o fuera del flujo normal."
)


def _signature(mark, index: int) -> dict[str, Any]:
    row = mark.to_schedule_dict()
    sig = {field: row.get(field) for field in FIELDS}
    sig["_mark"] = mark.mark
    sig["_key"] = effective_link_id(mark, index)
    return sig


def snapshot(schedule: Schedule, *, event: str, number: int, at: str | None = None) -> dict:
    marks: dict[str, dict[str, Any]] = {}
    for idx, mark in enumerate(schedule.marks, start=1):
        sig = _signature(mark, idx)
        marks[sig.pop("_key")] = sig
    return {
        "version": number,
        "event": event,
        "at": at or datetime.now(timezone.utc).isoformat(),
        "status": (schedule.status or "").strip().lower(),
        "content_hash": schedule.approval_content_hash or "",
        "marks": marks,
    }


def record_version(session: Any, schedule: Schedule | None, event: str) -> bool:
    """Añade una versión a `session.versions` salvo que no cambie nada. True si añadió."""
    if schedule is None:
        return False
    versions: list[dict] = session.versions
    entry = snapshot(schedule, event=event, number=len(versions) + 1)
    if versions:
        last = versions[-1]
        same = (
            last.get("event") == entry["event"]
            and last.get("status") == entry["status"]
            and last.get("content_hash") == entry["content_hash"]
            and last.get("marks") == entry["marks"]
        )
        if same:
            return False
    versions.append(entry)
    return True


def mark_history(versions: list[dict] | None, link_id: str) -> dict[str, Any]:
    """Qué hizo cada versión con la fila `link_id`: añadida, cambiada, igual o quitada."""
    if not versions:
        return {"versions": 0, "entries": [], "changed": False, "note": EMPTY_NOTE}
    entries: list[dict[str, Any]] = []
    prev: dict[str, Any] | None = None
    for version in versions:
        cur = (version.get("marks") or {}).get(link_id)
        change = None
        diffs: list[list[str]] = []
        if cur is not None and prev is None:
            change = "added"
        elif cur is not None and prev is not None:
            # La marca comercial también cuenta: la misma fila puede cambiar de nombre.
            diffs = [
                [field, _show(prev.get(key)), _show(cur.get(key))]
                for field, key in COMPARED
                if prev.get(key) != cur.get(key)
            ]
            change = "changed" if diffs else "unchanged"
        elif cur is None and prev is not None:
            change = "removed"
        if change is not None:
            entries.append(
                {
                    "version": version.get("version"),
                    "event": version.get("event", ""),
                    "label": EVENT_LABELS.get(version.get("event", ""), version.get("event", "")),
                    "at": version.get("at", ""),
                    "status": version.get("status", ""),
                    "change": change,
                    "diffs": diffs,
                }
            )
        prev = cur
    # Aparecer en la primera foto es el punto de partida, no un cambio; aparecer
    # después (marca incorporada, o vuelta a aparecer tras quitarse) sí lo es.
    first_version = versions[0].get("version")
    changed = any(
        e["change"] in ("changed", "removed")
        or (e["change"] == "added" and e["version"] != first_version)
        for e in entries
    )
    return {"versions": len(versions), "entries": entries, "changed": changed, "note": ""}


def _show(value: Any) -> str:
    return "—" if value is None or value == "" else str(value)
