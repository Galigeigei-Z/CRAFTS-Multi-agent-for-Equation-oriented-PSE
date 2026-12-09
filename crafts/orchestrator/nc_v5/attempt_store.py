"""Append-only persistence for NC v5 stage attempts and promotions."""

from __future__ import annotations

from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from typing import Any

from .state import ArtifactRef, StageAttempt


def _canonical_bytes(value: object) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        + "\n"
    ).encode("utf-8")


def _write_exclusive(path: Path, value: object) -> str:
    """Create one JSON file and fail if a prior artifact already owns its path."""

    payload = _canonical_bytes(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as handle:
        handle.write(payload)
        handle.flush()
    return hashlib.sha256(payload).hexdigest()


class AppendOnlyAttemptStore:
    """Persist attempts without permitting replay to mutate an earlier result."""

    def __init__(self, case_root: Path) -> None:
        self.case_root = case_root

    @staticmethod
    def attempt_directory_name(attempt: StageAttempt) -> str:
        suffix = "_repair" if attempt.attempt_index else ""
        return f"{attempt.attempt_index:02d}{suffix}"

    def append(self, attempt: StageAttempt) -> tuple[Path, str]:
        attempt_dir = (
            self.case_root
            / "attempts"
            / attempt.stage
            / self.attempt_directory_name(attempt)
        )
        attempt_dir.mkdir(parents=True, exist_ok=False)
        manifest_path = attempt_dir / "stage_attempt.json"
        digest = _write_exclusive(manifest_path, attempt.to_dict())
        return manifest_path, digest

    def promote(self, artifact_type: str, candidate_ref: ArtifactRef) -> tuple[Path, str]:
        """Create a promoted reference only from a persisted promoted attempt."""

        attempt_dir = (
            self.case_root
            / "attempts"
            / candidate_ref.owning_stage
            / (f"{candidate_ref.attempt_index:02d}" + ("_repair" if candidate_ref.attempt_index else ""))
        )
        attempt_path = attempt_dir / "stage_attempt.json"
        if not attempt_path.is_file():
            raise ValueError("candidate has no persisted owning attempt")
        attempt_value = json.loads(attempt_path.read_text(encoding="utf-8"))
        if attempt_value.get("outcome") != "promoted":
            raise ValueError("candidate owning attempt was not promoted")
        persisted_candidate = attempt_value.get("candidate_ref")
        if persisted_candidate != asdict(candidate_ref):
            raise ValueError("candidate reference does not match the persisted attempt")
        if not artifact_type or not artifact_type.replace("_", "").isalnum():
            raise ValueError("artifact_type must be a safe snake-case token")
        promoted_path = self.case_root / "promoted" / f"{artifact_type}.json"
        value: dict[str, Any] = {
            "schema_version": "promoted-artifact/v5",
            "artifact_type": artifact_type,
            "source_attempt": str(attempt_path.relative_to(self.case_root)),
            "source_attempt_sha256": hashlib.sha256(attempt_path.read_bytes()).hexdigest(),
            "artifact_ref": candidate_ref.to_dict(),
        }
        digest = _write_exclusive(promoted_path, value)
        return promoted_path, digest
