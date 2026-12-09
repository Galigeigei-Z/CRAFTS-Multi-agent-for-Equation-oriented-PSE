"""Reusable fail-closed harness for model-generated structured artifacts.

The harness deliberately separates transport/generation from parsing,
canonicalization, normalization, validation, and bounded model repair.  It
never substitutes a baseline artifact and it records every attempted output.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Generic, TypeVar


ArtifactT = TypeVar("ArtifactT")
ContextT = TypeVar("ContextT")


@dataclass
class GeneratedOutput(Generic[ContextT]):
    raw: str
    context: ContextT | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class HarnessAttempt(Generic[ArtifactT, ContextT]):
    attempt_index: int
    repair_feedback: str
    raw: str = ""
    parsed_candidate: dict[str, Any] | None = None
    canonical_candidate: dict[str, Any] | None = None
    canonicalizations: list[dict[str, Any]] = field(default_factory=list)
    artifact: ArtifactT | None = None
    context: ContextT | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    generated: bool = False
    promoted: bool = False


@dataclass
class HarnessResult(Generic[ArtifactT, ContextT]):
    artifact: ArtifactT | None
    attempts: list[HarnessAttempt[ArtifactT, ContextT]]
    promoted: bool
    error: str = ""

    @property
    def repair_attempts(self) -> int:
        return max(0, len(self.attempts) - 1)


def run_structured_output_harness(
    *,
    generate: Callable[[int, str], GeneratedOutput[ContextT]],
    parse: Callable[[str], dict[str, Any]],
    normalize: Callable[[dict[str, Any]], ArtifactT],
    validate: Callable[[ArtifactT], list[str]] | None = None,
    canonicalize: Callable[
        [dict[str, Any]], tuple[dict[str, Any], list[dict[str, Any]]]
    ]
    | None = None,
    finalize: Callable[[HarnessAttempt[ArtifactT, ContextT]], None] | None = None,
    max_repairs: int = 1,
) -> HarnessResult[ArtifactT, ContextT]:
    """Run a structured-output contract with at most ``max_repairs`` repairs.

    A generation/transport exception is terminal and is not reclassified as a
    model schema repair.  Parse/contract failures after a received model output
    may trigger the bounded repair path.
    """

    if max_repairs < 0:
        raise ValueError("max_repairs must be non-negative")
    attempts: list[HarnessAttempt[ArtifactT, ContextT]] = []
    repair_feedback = ""
    for attempt_index in range(max_repairs + 1):
        attempt = HarnessAttempt[ArtifactT, ContextT](
            attempt_index=attempt_index,
            repair_feedback=repair_feedback,
        )
        attempts.append(attempt)
        try:
            generated = generate(attempt_index, repair_feedback)
            attempt.raw = generated.raw
            attempt.context = generated.context
            attempt.metadata = dict(generated.metadata)
            attempt.generated = True
            candidate = parse(generated.raw)
            attempt.parsed_candidate = candidate
            if canonicalize is not None:
                candidate, changes = canonicalize(candidate)
                attempt.canonicalizations = list(changes)
            attempt.canonical_candidate = candidate
            artifact = normalize(candidate)
            if validate is not None:
                errors = validate(artifact)
                if errors:
                    raise ValueError("; ".join(str(error) for error in errors))
            attempt.artifact = artifact
            attempt.promoted = True
        except Exception as exc:  # noqa: BLE001 - preserve the exact contract failure.
            attempt.error = f"{type(exc).__name__}: {exc}"
        if finalize is not None:
            finalize(attempt)
        if attempt.promoted:
            return HarnessResult(artifact=attempt.artifact, attempts=attempts, promoted=True)
        if not attempt.generated or attempt_index >= max_repairs:
            break
        repair_feedback = attempt.error
    return HarnessResult(
        artifact=None,
        attempts=attempts,
        promoted=False,
        error=attempts[-1].error if attempts else "structured-output harness produced no attempt",
    )
