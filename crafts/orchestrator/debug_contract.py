"""Fail-closed Debug routing and model-safe structured failure projection."""

from __future__ import annotations

import hashlib
import json
from typing import Any


SPEC_BINDING_CHECKS = {
    "all_specifications_applied",
    "candidate_values_applied_before_solve",
}
ASSEMBLER_BINDING_CHECKS = {
    "exact_input_file_bytes_bound",
    "topology_hash_bound",
    "spec_hash_bound",
    "build_plan_hash_bound",
    "build_plan_spec_records_match_promoted_spec",
    "all_units_bound_once",
    "all_unit_records_bound_exactly",
    "all_arcs_bound_once",
    "all_arc_records_bound_exactly",
    "all_semantic_plan_sections_consumed",
    "binding_precedes_solve",
    "no_unmapped_promoted_fields",
    "runner_and_environment_bound",
    "native_model_fingerprints_bound",
}


def semantic_candidate_sha256(value: object) -> str:
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
    ).hexdigest()


def replay_candidate_changed(prior_sha256: str | None, candidate: object) -> bool:
    return not prior_sha256 or semantic_candidate_sha256(candidate) != prior_sha256


def failed_checks_strictly_reduced(
    prior: list[str] | None, current: list[str] | None
) -> bool:
    """Require a proper subset; equality and new failure classes are no progress."""

    prior_set = {str(value) for value in prior or []}
    current_set = {str(value) for value in current or []}
    return not prior_set or current_set < prior_set


def summarize_native_failure(
    solve_report: dict[str, Any] | None,
    binding_audit: dict[str, Any] | None,
) -> dict[str, Any]:
    solve = solve_report if isinstance(solve_report, dict) else {}
    audit = binding_audit if isinstance(binding_audit, dict) else {}
    binding = solve.get("candidate_binding")
    binding = binding if isinstance(binding, dict) else {}
    checks = solve.get("checks")
    checks = checks if isinstance(checks, list) else []
    return {
        "solve_pass": solve.get("pass"),
        "solver_scope": solve.get("solver_scope"),
        "termination_condition": solve.get("termination_condition"),
        "failed_solver_checks": [
            str(row.get("name") or "")
            for row in checks
            if isinstance(row, dict) and row.get("pass") is False
        ],
        "binding_pass": audit.get("passed"),
        "failed_binding_checks": list(audit.get("failed_checks") or []),
        "unconsumed_specifications": [
            {
                "candidate_index": row.get("candidate_index"),
                "target": row.get("target"),
                "variable": row.get("variable"),
                "applied_units": row.get("applied_units"),
            }
            for row in binding.get("specifications", []) or []
            if isinstance(row, dict) and row.get("consumed") is False
        ],
        "template_match_mode": (
            (solve.get("template_match_audit") or {}).get("mode")
            if isinstance(solve.get("template_match_audit"), dict)
            else None
        ),
    }


def deterministic_native_debug_targets(
    default_targets: list[str],
    binding_audit: dict[str, Any] | None,
) -> list[str]:
    """Narrow an execution failure to its owning layer when evidence is decisive."""

    audit = binding_audit if isinstance(binding_audit, dict) else {}
    failed = {str(value) for value in audit.get("failed_checks") or []}
    if not failed:
        return default_targets
    # Once a ChE contract has admitted an exact SpecIR, native consumption is an
    # implementation/adapter obligation. Reasking the Spec model cannot repair it.
    if failed <= SPEC_BINDING_CHECKS:
        return ["assembler"] if "assembler" in default_targets else default_targets
    if failed & ASSEMBLER_BINDING_CHECKS:
        return ["assembler"] if "assembler" in default_targets else default_targets
    if failed == {"solve_passed"}:
        return ["solve"] if "solve" in default_targets else default_targets
    return default_targets
