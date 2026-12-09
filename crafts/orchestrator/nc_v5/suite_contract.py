"""Frozen-suite cardinality helpers shared by NC-v5 controllers and audits."""

from __future__ import annotations

from typing import Any


HISTORICAL_V5_PROTOCOL = "nc-primary-strict-visual/v5"
FULL450_PROTOCOL = "nc-primary-strict-visual-full450/v1"
FULL450_DENOMINATOR = 450


def fixed_denominator(suite: dict[str, Any]) -> int:
    """Return and validate the exact contiguous denominator declared by a suite."""

    cases = suite.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("NC v5 suite requires a non-empty cases array")
    denominator = int(suite.get("fixed_denominator") or len(cases))
    declared_case_count = int(suite.get("case_count") or len(cases))
    if denominator != declared_case_count or denominator != len(cases):
        raise ValueError("NC v5 suite denominator, case_count, and inventory differ")
    indices = [int(row.get("index") or 0) for row in cases if isinstance(row, dict)]
    if indices != list(range(1, denominator + 1)):
        raise ValueError("NC v5 suite indices are not the exact contiguous denominator")
    return denominator


def expected_indices(suite: dict[str, Any]) -> list[int]:
    return list(range(1, fixed_denominator(suite) + 1))


def completed_state(denominator: int) -> str:
    if denominator < 1:
        raise ValueError("fixed denominator must be positive")
    return f"COMPLETED_{denominator}"


def formal_workflow_protocol(suite: dict[str, Any]) -> str:
    """Validate and return the formal protocol frozen by the suite.

    The historical v5 protocol remains the exact 82-case all-success contract.
    Fixed-450 execution is deliberately a separate protocol so its terminal-zero
    semantics cannot be retroactively applied to an older suite.
    """

    denominator = fixed_denominator(suite)
    protocol = str(suite.get("workflow_protocol") or "")
    if protocol == HISTORICAL_V5_PROTOCOL and denominator == 82:
        return protocol
    if protocol == FULL450_PROTOCOL and denominator == FULL450_DENOMINATOR:
        return protocol
    raise ValueError(
        "formal NC suite protocol/denominator mismatch: "
        f"protocol={protocol!r}, denominator={denominator}"
    )


def is_full450_protocol(suite: dict[str, Any]) -> bool:
    return formal_workflow_protocol(suite) == FULL450_PROTOCOL


def run_manifest_schema(protocol: str) -> str:
    if protocol == HISTORICAL_V5_PROTOCOL:
        return "nc-v5-run-manifest/1"
    if protocol == FULL450_PROTOCOL:
        return "nc-full450-run-manifest/1"
    raise ValueError(f"unsupported formal workflow protocol: {protocol}")


def lifecycle_event_schema(protocol: str) -> str:
    if protocol == HISTORICAL_V5_PROTOCOL:
        return "nc-v5-run-lifecycle-event/1"
    if protocol == FULL450_PROTOCOL:
        return "nc-full450-run-lifecycle-event/1"
    raise ValueError(f"unsupported formal workflow protocol: {protocol}")
