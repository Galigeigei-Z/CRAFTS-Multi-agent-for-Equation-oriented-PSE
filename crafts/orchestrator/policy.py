"""Authoritative workflow-protocol resolution for every runtime entry point."""

from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_POLICY_PATH = (
    ROOT / "experiment" / "standardized_workflow" / "workflow_protocols.json"
)
TABLE3_ABLATION_POLICY_PATH = (
    ROOT / "experiment" / "standardized_workflow" / "table3_ablation_protocols.json"
)
RESOLVED_POLICY_SCHEMA_VERSION = "resolved-workflow-policy/1"
REASONING_RANK = {"minimal": 0, "low": 1, "medium": 2}


class WorkflowPolicyError(ValueError):
    """Raised when a protocol or protected runtime field is invalid."""


def _canonical_sha256(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


@lru_cache(maxsize=4)
def load_policy_document(path: Path = DEFAULT_POLICY_PATH) -> dict[str, Any]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise WorkflowPolicyError(f"workflow policy does not exist: {path}") from exc
    except json.JSONDecodeError as exc:
        raise WorkflowPolicyError(f"workflow policy is invalid JSON: {exc}") from exc
    if document.get("schema_version") != "standardized-workflow-protocols/1":
        raise WorkflowPolicyError("unsupported workflow policy schema")
    protocols = document.get("protocols")
    if not isinstance(protocols, dict) or not protocols:
        raise WorkflowPolicyError("workflow policy protocols must be a non-empty object")
    return document


def resolve_workflow_policy(
    protocol_id: str,
    *,
    path: Path = DEFAULT_POLICY_PATH,
) -> dict[str, Any]:
    """Resolve one trusted protocol and freeze both record and document hashes."""

    document = load_policy_document(path)
    record = (document.get("protocols") or {}).get(protocol_id)
    if record is None and path == DEFAULT_POLICY_PATH:
        supplement = load_policy_document(TABLE3_ABLATION_POLICY_PATH)
        supplemental_record = (supplement.get("protocols") or {}).get(protocol_id)
        if supplemental_record is not None:
            document = supplement
            record = supplemental_record
    if not isinstance(record, dict):
        raise WorkflowPolicyError(f"unknown workflow protocol: {protocol_id}")
    required = {
        "route",
        "evidence_class",
        "visual_input_policy",
        "execution_protocol",
        "solve_required",
        "registered_native_execution_allowed",
        "scoring_protocol",
        "reasoning_maximum",
    }
    missing = sorted(required - set(record))
    if missing:
        raise WorkflowPolicyError(f"workflow protocol {protocol_id!r} is missing {missing}")
    if record.get("reasoning_maximum") not in REASONING_RANK:
        raise WorkflowPolicyError(f"workflow protocol {protocol_id!r} has invalid reasoning maximum")
    merged_topology_spec = record.get("merged_topology_spec")
    if merged_topology_spec is not None:
        if merged_topology_spec is not True:
            raise WorkflowPolicyError("merged_topology_spec must be true when present")
        if record.get("route") != "case_assisted_reconstruction":
            raise WorkflowPolicyError("merged topology--specification requires case-assisted reconstruction")
        if record.get("evidence_class") != "manuscript_matched_ablation":
            raise WorkflowPolicyError("merged topology--specification must be labelled a matched ablation")
    fault = record.get("controlled_fault_injection")
    if fault is not None:
        expected_fault = {
            "schema_version": "controlled-debug-fault/1",
            "stage": "topology_prebuild",
            "kind": "assembler",
            "trigger_attempt": 0,
            "one_shot": True,
            "model_visible": False,
        }
        if fault != expected_fault:
            raise WorkflowPolicyError(
                f"workflow protocol {protocol_id!r} has an invalid controlled fault contract"
            )
        if record.get("route") != "case_assisted_reconstruction":
            raise WorkflowPolicyError("controlled Debug faults require case-assisted reconstruction")
        if record.get("evidence_class") != "controlled_debug_mechanism_smoke":
            raise WorkflowPolicyError("controlled Debug faults must be labelled mechanism smoke")
    core = {
        "schema_version": RESOLVED_POLICY_SCHEMA_VERSION,
        "protocol_id": protocol_id,
        **deepcopy(record),
        "source_schema_version": document["schema_version"],
        "source_document_sha256": _canonical_sha256(document),
    }
    return {**core, "resolved_policy_sha256": _canonical_sha256(core)}


def verify_resolved_policy_digest(policy: dict[str, Any], expected_sha256: str) -> None:
    actual = str(policy.get("resolved_policy_sha256") or "")
    if expected_sha256 and actual != expected_sha256:
        raise WorkflowPolicyError(
            f"workflow policy SHA-256 mismatch: expected {expected_sha256}, resolved {actual}"
        )


def protected_runtime_values(policy: dict[str, Any]) -> dict[str, bool | int | str]:
    strict_generated = policy.get("execution_protocol") == "strict-generated-e2e/v1"
    protected: dict[str, bool | int | str] = {
        "workflow_mode": str(policy["route"]),
        "visual_input_policy": str(policy["visual_input_policy"]),
        "skip_solve": not bool(policy["solve_required"]),
        "strict_generated_e2e": strict_generated,
        "sandbox_solve": strict_generated,
        "strict_agent_api": True,
    }
    if "debug_replay_budget" in policy:
        budget = policy["debug_replay_budget"]
        if isinstance(budget, bool) or not isinstance(budget, int) or not 0 <= budget <= 5:
            raise WorkflowPolicyError("debug_replay_budget must be an integer from 0 to 5")
        protected["max_debug_retries"] = budget
    return protected


def validate_protected_runtime_values(
    policy: dict[str, Any],
    submitted: dict[str, Any],
) -> list[str]:
    """Return contradictions between request fields and the trusted protocol."""

    errors: list[str] = []
    expected = protected_runtime_values(policy)
    for field, expected_value in expected.items():
        if field not in submitted:
            continue
        actual = submitted[field]
        if isinstance(expected_value, bool):
            actual = bool(actual)
        elif isinstance(expected_value, int):
            try:
                actual = int(actual)
            except (TypeError, ValueError):
                actual = actual
        else:
            actual = str(actual)
        if actual != expected_value:
            errors.append(
                f"{field} contradicts {policy['protocol_id']}: expected {expected_value!r}, got {actual!r}"
            )
    if bool(submitted.get("run_optimization")) and policy.get("execution_protocol") == "strict-generated-e2e/v1":
        errors.append(
            f"run_optimization contradicts {policy['protocol_id']}: strict-generated-e2e/v1 is solve-only"
        )
    maximum = REASONING_RANK[str(policy["reasoning_maximum"])]
    efforts = submitted.get("reasoning_efforts")
    if isinstance(efforts, dict):
        for role, effort in efforts.items():
            if effort not in REASONING_RANK or REASONING_RANK[effort] > maximum:
                errors.append(
                    f"{role}_reasoning_effort contradicts {policy['protocol_id']}: maximum is {policy['reasoning_maximum']}"
                )
    return errors
