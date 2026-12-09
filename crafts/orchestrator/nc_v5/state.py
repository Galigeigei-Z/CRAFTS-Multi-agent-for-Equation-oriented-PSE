"""Immutable state contracts for the NC v5 graph."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import PurePosixPath
import re
from typing import Any, Literal


SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
ROUTES = {"case_assisted_reconstruction"}
ATTEMPT_OUTCOMES = {
    "promoted",
    "rejected",
    "transport_failed",
    "timed_out",
}
VISIBILITY_CLASSES = {
    "model_visible",
    "controller_private",
    "compiler_private",
    "evaluator_only",
    "public_release",
}


def canonical_json_sha256(value: object) -> str:
    payload = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _safe_id(name: str, value: str) -> None:
    if not SAFE_ID_RE.fullmatch(value):
        raise ValueError(f"{name} is not a safe non-empty identifier")


def _sha(name: str, value: str) -> None:
    if not SHA256_RE.fullmatch(value):
        raise ValueError(f"{name} must be a lowercase SHA-256")


def _relative_path(name: str, value: str) -> None:
    path = PurePosixPath(value)
    if path.is_absolute() or not value or ".." in path.parts:
        raise ValueError(f"{name} must be a normalized relative path")


@dataclass(frozen=True, slots=True)
class CaseIdentity:
    suite_case_id: str
    canonical_process_id: str
    native_runner_id: str
    opaque_intent_candidate_id: str
    alias_binding_sha256: str
    suite_index: int
    schema_version: str = "case-identity/v5"

    def __post_init__(self) -> None:
        if self.schema_version != "case-identity/v5":
            raise ValueError("invalid CaseIdentity schema")
        for name in (
            "suite_case_id",
            "canonical_process_id",
            "native_runner_id",
            "opaque_intent_candidate_id",
        ):
            _safe_id(name, str(getattr(self, name)))
        _sha("alias_binding_sha256", self.alias_binding_sha256)
        if self.suite_index <= 0:
            raise ValueError("suite_index must be positive")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class CaseEnvelope:
    experiment_id: str
    run_namespace: str
    route: str
    original_request: str
    visual_ref: str
    visual_sha256: str
    implementation_sha256: str
    environment_sha256: str
    provider_policy_sha256: str
    identity: CaseIdentity
    schema_version: str = "case-envelope/v5"

    def __post_init__(self) -> None:
        if self.schema_version != "case-envelope/v5":
            raise ValueError("invalid CaseEnvelope schema")
        _safe_id("experiment_id", self.experiment_id)
        _safe_id("run_namespace", self.run_namespace)
        if self.route not in ROUTES:
            raise ValueError("NC v5 primary envelope requires case-assisted reconstruction")
        if not self.original_request.strip():
            raise ValueError("original_request must be non-empty")
        _relative_path("visual_ref", self.visual_ref)
        for name in (
            "visual_sha256",
            "implementation_sha256",
            "environment_sha256",
            "provider_policy_sha256",
        ):
            _sha(name, str(getattr(self, name)))

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["identity"] = self.identity.to_dict()
        return value


@dataclass(frozen=True, slots=True)
class ArtifactRef:
    path: str
    file_sha256: str
    canonical_json_sha256: str | None
    artifact_schema_version: str
    owning_stage: str
    attempt_index: int
    visibility_class: str
    created_at_utc: str
    schema_version: str = "artifact-ref/v5"

    def __post_init__(self) -> None:
        if self.schema_version != "artifact-ref/v5":
            raise ValueError("invalid ArtifactRef schema")
        _relative_path("path", self.path)
        _sha("file_sha256", self.file_sha256)
        if self.canonical_json_sha256 is not None:
            _sha("canonical_json_sha256", self.canonical_json_sha256)
        _safe_id("owning_stage", self.owning_stage)
        if self.attempt_index < 0:
            raise ValueError("attempt_index must be non-negative")
        if self.visibility_class not in VISIBILITY_CLASSES:
            raise ValueError("invalid visibility_class")
        if not self.created_at_utc.endswith("Z"):
            raise ValueError("created_at_utc must be UTC")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class StageAttempt:
    stage: str
    attempt_index: int
    input_refs: tuple[ArtifactRef, ...]
    raw_output_ref: ArtifactRef | None
    candidate_ref: ArtifactRef | None
    report_ref: ArtifactRef
    outcome: Literal[
        "promoted", "rejected", "transport_failed", "timed_out"
    ]
    failure_kind: str | None
    started_at_utc: str
    completed_at_utc: str
    schema_version: str = "stage-attempt/v5"

    def __post_init__(self) -> None:
        if self.schema_version != "stage-attempt/v5":
            raise ValueError("invalid StageAttempt schema")
        _safe_id("stage", self.stage)
        if self.attempt_index < 0:
            raise ValueError("attempt_index must be non-negative")
        if self.outcome not in ATTEMPT_OUTCOMES:
            raise ValueError("invalid attempt outcome")
        if self.outcome == "promoted" and self.candidate_ref is None:
            raise ValueError("promoted attempt requires candidate_ref")
        if self.outcome != "promoted" and not self.failure_kind:
            raise ValueError("failed attempt requires failure_kind")
        for ref in (*self.input_refs, self.raw_output_ref, self.candidate_ref, self.report_ref):
            if ref is not None and ref.attempt_index > self.attempt_index:
                raise ValueError("attempt cannot reference a future artifact")
        if not self.started_at_utc.endswith("Z") or not self.completed_at_utc.endswith("Z"):
            raise ValueError("attempt timestamps must be UTC")

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["input_refs"] = [ref.to_dict() for ref in self.input_refs]
        value["raw_output_ref"] = (
            None if self.raw_output_ref is None else self.raw_output_ref.to_dict()
        )
        value["candidate_ref"] = (
            None if self.candidate_ref is None else self.candidate_ref.to_dict()
        )
        value["report_ref"] = self.report_ref.to_dict()
        return value
