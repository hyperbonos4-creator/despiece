"""Solo cartilla APPROVED con hash y sello HMAC vigentes."""

from __future__ import annotations

from despiece.models.review import ReviewValidationError
from despiece.models.schedule import Schedule
from despiece.validation.approval_seal import assert_approved_export_integrity


class ScheduleNotApprovedError(ValueError):
    """Borrador, hash stale o sello HMAC ausente/inválido."""


def validate_approved_schedule(schedule: Schedule) -> str:
    """CLI, API y llamadas directas pasan por el mismo control que la exportación."""
    status = (schedule.status or "").strip().lower()
    if status != "approved":
        raise ScheduleNotApprovedError(
            f"Plan de corte exige status=approved (actual: {schedule.status!r})."
        )
    try:
        return assert_approved_export_integrity(schedule)
    except ReviewValidationError as exc:
        raise ScheduleNotApprovedError(str(exc)) from exc
