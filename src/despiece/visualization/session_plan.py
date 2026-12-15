"""Plan de corte guardado en una sesión, con el mismo control que la descarga."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from despiece.models.review import ReviewValidationError
from despiece.models.schedule import Schedule
from despiece.optimization.types import CutPlan
from despiece.validation.artifacts import assert_approval_artifact_file
from despiece.visualization.cut_plan_svg import plan_file_for_session


@dataclass
class PlanLoad:
    """state: none (sin plan), no_schedule, blocked (integridad) u ok."""

    state: str
    plan: CutPlan | None = None
    message: str = ""


def load_verified_plan(
    session_dir: Path,
    files: dict[str, str],
    schedule: Schedule | None,
) -> PlanLoad:
    """
    Lee el `Plan_de_Corte.json` de la sesión. Exige cartilla approved, sello HMAC
    vigente y huella SHA-256 del archivo. No ejecuta el optimizador.
    """
    path = plan_file_for_session(session_dir, files)
    if path is None:
        return PlanLoad("none")
    if schedule is None:
        return PlanLoad("no_schedule", message="La sesión no tiene cartilla para validar el plan.")
    try:
        assert_approval_artifact_file(schedule, file_key="plan_corte_json", path=path)
        plan = CutPlan.model_validate_json(path.read_text(encoding="utf-8"))
    except (ReviewValidationError, ValueError) as exc:
        return PlanLoad("blocked", message=str(exc))
    return PlanLoad("ok", plan=plan)
