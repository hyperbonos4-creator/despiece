"""Motor de validación independiente (no interpreta planos: solo verifica)."""

from despiece.validation.approval_seal import (
    APPROVAL_SECRET_ENV,
    assert_approval_seal_valid,
    assert_approved_export_integrity,
    sign_approval_evidence,
)
from despiece.validation.artifacts import (
    assert_approval_artifact_file,
    bind_approval_artifacts,
    sha256_file,
)
from despiece.validation.engine import (
    VerificationReport,
    assert_verification_integrity,
    mark_schedule_approved,
    schedule_content_hash,
    validate_reviewer_identity,
    verification_report_hash,
    verify_bbs,
    verify_schedule,
)
from despiece.validation.types import (
    CheckResult,
    CheckSeverity,
    ValidationProfile,
    VerificationStatus,
)

__all__ = [
    "APPROVAL_SECRET_ENV",
    "CheckResult",
    "CheckSeverity",
    "ValidationProfile",
    "VerificationReport",
    "VerificationStatus",
    "assert_approval_artifact_file",
    "assert_approval_seal_valid",
    "assert_approved_export_integrity",
    "assert_verification_integrity",
    "bind_approval_artifacts",
    "mark_schedule_approved",
    "schedule_content_hash",
    "sha256_file",
    "sign_approval_evidence",
    "validate_reviewer_identity",
    "verification_report_hash",
    "verify_bbs",
    "verify_schedule",
]
