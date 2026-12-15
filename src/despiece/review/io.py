"""Persistencia de interpretaciones y sesiones de revisión."""

from __future__ import annotations

import json
from pathlib import Path

from despiece.models.proposal import InterpretationResult
from despiece.models.review import ReviewSession


def load_interpretation(path: str | Path) -> InterpretationResult:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return InterpretationResult.model_validate(data)


def save_interpretation(result: InterpretationResult, path: str | Path) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return output


def load_review(path: str | Path) -> ReviewSession:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return ReviewSession.model_validate(data)


def save_review(session: ReviewSession, path: str | Path) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(session.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return output
