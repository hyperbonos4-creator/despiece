"""Exportación JSON para interoperabilidad y depuración."""

from __future__ import annotations

import json
from pathlib import Path

from despiece.models.drawing import DrawingSnapshot
from despiece.models.schedule import Schedule

_DRAFT_LABEL = "BORRADOR — NO FABRICAR"
_APPROVED_LABEL = "APPROVED"


def export_schedule_json(schedule: Schedule, path: str | Path) -> Path:
    from despiece.validation.approval_seal import assert_approved_export_integrity

    # Toda salida que pueda decir APPROVED pasa por el control central.
    assert_approved_export_integrity(schedule)

    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)

    is_approved = (schedule.status or "").strip().lower() == "approved"
    payload = schedule.model_dump(mode="json")
    payload["rows"] = [r.model_dump(mode="json") for r in schedule.rows()]
    payload["weight_by_diameter"] = schedule.weight_by_diameter()
    # Etiqueta de documento (status interno intacto para round-trip).
    payload["document_status"] = _APPROVED_LABEL if is_approved else _DRAFT_LABEL
    payload["fabrication_allowed"] = bool(is_approved)
    output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return output


def export_drawing_json(drawing: DrawingSnapshot, path: str | Path) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = drawing.model_dump(mode="json")
    output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return output
