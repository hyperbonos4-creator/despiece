"""Almacenamiento de sesiones de trabajo en disco (MVP local)."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from despiece.models.proposal import InterpretationResult
from despiece.models.review import ReviewSession
from despiece.models.schedule import Schedule

ROOT = Path.cwd() / "output" / "web_sessions"
_SESSION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def assert_session_id(session_id: str) -> str:
    """Rechaza ids que salgan de la carpeta de sesiones."""
    token = (session_id or "").strip()
    if not _SESSION_ID.fullmatch(token):
        raise KeyError(session_id)
    return token


@dataclass
class WorkSession:
    id: str
    created_at: str
    project_name: str
    source_filename: str
    drawing_path: str | None = None
    interpretation: InterpretationResult | None = None
    review: ReviewSession | None = None
    schedule: Schedule | None = None
    approved_schedule: Schedule | None = None
    files: dict[str, str] = field(default_factory=dict)
    # Fotos compactas de la cartilla para el historial por marca (no firmadas).
    versions: list[dict] = field(default_factory=list)

    def dir(self) -> Path:
        return ROOT / self.id


class SessionStore:
    def __init__(self) -> None:
        ROOT.mkdir(parents=True, exist_ok=True)

    def create(self, *, project_name: str, source_filename: str) -> WorkSession:
        sid = uuid.uuid4().hex[:12]
        session = WorkSession(
            id=sid,
            created_at=datetime.now(UTC).isoformat(),
            project_name=project_name,
            source_filename=source_filename,
        )
        session.dir().mkdir(parents=True, exist_ok=True)
        self.save(session)
        return session

    def path(self, session_id: str) -> Path:
        token = assert_session_id(session_id)
        root = ROOT.resolve()
        path = (ROOT / token / "session.json").resolve()
        if path.parent.parent != root:
            raise KeyError(session_id)
        return path

    def save(self, session: WorkSession) -> None:
        payload = {
            "id": session.id,
            "created_at": session.created_at,
            "project_name": session.project_name,
            "source_filename": session.source_filename,
            "drawing_path": session.drawing_path,
            "interpretation": session.interpretation.model_dump(mode="json")
            if session.interpretation
            else None,
            "review": session.review.model_dump(mode="json") if session.review else None,
            "schedule": session.schedule.model_dump(mode="json") if session.schedule else None,
            "approved_schedule": session.approved_schedule.model_dump(mode="json")
            if session.approved_schedule
            else None,
            "files": session.files,
            "versions": session.versions,
        }
        self.path(session.id).write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def load(self, session_id: str) -> WorkSession:
        path = self.path(session_id)
        if not path.exists():
            raise KeyError(session_id)
        data = json.loads(path.read_text(encoding="utf-8"))
        return WorkSession(
            id=data["id"],
            created_at=data["created_at"],
            project_name=data["project_name"],
            source_filename=data["source_filename"],
            drawing_path=data.get("drawing_path"),
            interpretation=(
                InterpretationResult.model_validate(data["interpretation"])
                if data.get("interpretation")
                else None
            ),
            review=ReviewSession.model_validate(data["review"]) if data.get("review") else None,
            schedule=Schedule.model_validate(data["schedule"]) if data.get("schedule") else None,
            approved_schedule=(
                Schedule.model_validate(data["approved_schedule"])
                if data.get("approved_schedule")
                else None
            ),
            files=data.get("files") or {},
            versions=data.get("versions") or [],
        )
