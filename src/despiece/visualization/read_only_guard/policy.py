"""Bloquea mutaciones si schedule.status == approved."""

from __future__ import annotations

from copy import deepcopy

from despiece.models.schedule import Schedule

ALLOWED_WHEN_APPROVED = frozenset(
    {"view", "filter", "export_copy", "create_draft", "selection"}
)


class ReadOnlyError(PermissionError):
    """Intento de mutar una cartilla aprobada desde el viewer."""


def is_read_only(schedule: Schedule | None) -> bool:
    if schedule is None:
        return False
    return (schedule.status or "").lower() == "approved"


def assert_can_mutate(schedule: Schedule | None, action: str = "mutate") -> None:
    """
    Deny: edit mark, re-import overwrite, auto-fix from viewer.
    Allow: view, filter, export copy, crear revisión borrador.
    """
    if not is_read_only(schedule):
        return
    key = (action or "mutate").strip().lower()
    if key in ALLOWED_WHEN_APPROVED:
        return
    raise ReadOnlyError(
        f"Cartilla aprobada: acción '{action}' denegada. "
        "Cree una revisión borrador para editar."
    )


def create_draft_revision(schedule: Schedule) -> Schedule:
    """
    Clona la cartilla a draft y limpia huellas / approval_seal.

    No muta el original.
    """
    copy = Schedule.model_validate(deepcopy(schedule.model_dump(mode="python")))
    copy.status = "draft"
    copy.approval_content_hash = ""
    copy.approval_verification_hash = ""
    copy.approval_verification_status = ""
    copy.approval_engine_version = ""
    copy.approval_seal = ""
    copy.approval_artifact_hashes = {}
    copy.approved_at = None
    copy.reviewed_by = ""
    note = (copy.notes or "").strip()
    stamp = "Revisión borrador creada desde cartilla aprobada (viewer)."
    copy.notes = f"{note} {stamp}".strip() if note else stamp
    return copy
