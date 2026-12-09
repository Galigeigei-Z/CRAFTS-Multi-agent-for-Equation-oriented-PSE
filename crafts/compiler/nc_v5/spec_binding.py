"""Prove exact TopologyIR--SpecIR--BuildPlanIR closure before native solve."""

from __future__ import annotations

from typing import Any

from orchestrator.nc_v5.state import canonical_json_sha256


SEMANTIC_SECTIONS = (
    "components",
    "property_packages",
    "initialization",
    "solve",
    "native_plan",
)


def _records(value: dict[str, Any], key: str) -> list[dict[str, Any]]:
    rows = value.get(key)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError(f"{key} must be an array of objects")
    return rows


def _unique_ids(rows: list[dict[str, Any]], label: str) -> list[str]:
    ids = [str(row.get("id") or "") for row in rows]
    if any(not item for item in ids) or len(ids) != len(set(ids)):
        raise ValueError(f"{label} identifiers must be non-empty and unique")
    return ids


def build_pre_solve_binding(
    topology_ir: dict[str, Any], spec_ir: dict[str, Any], build_plan_ir: dict[str, Any]
) -> dict[str, Any]:
    if topology_ir.get("schema_version") != "topology_ir/1":
        raise ValueError("TopologyIR schema must be topology_ir/1")
    if spec_ir.get("schema_version") != "spec_ir/1":
        raise ValueError("SpecIR schema must be spec_ir/1")
    if build_plan_ir.get("schema_version") != "build_plan_ir/v5":
        raise ValueError("BuildPlanIR schema must be build_plan_ir/v5")
    topology_units = _records(topology_ir, "units")
    topology_arcs = _records(topology_ir, "arcs")
    spec_rows = _records(spec_ir, "specs")
    plan_units = _records(build_plan_ir, "units")
    plan_arcs = _records(build_plan_ir, "arcs")
    plan_specs = _records(build_plan_ir, "spec_records")
    unit_ids = _unique_ids(topology_units, "topology unit")
    arc_ids = _unique_ids(topology_arcs, "topology arc")
    _unique_ids(plan_units, "build-plan unit")
    _unique_ids(plan_arcs, "build-plan arc")

    topology_sha = canonical_json_sha256(topology_ir)
    spec_sha = canonical_json_sha256(spec_ir)
    plan_without_hash = {key: value for key, value in build_plan_ir.items() if key != "plan_sha256"}
    plan_sha = canonical_json_sha256(plan_without_hash)
    semantic_hashes = {
        section: canonical_json_sha256(build_plan_ir.get(section))
        for section in SEMANTIC_SECTIONS
    }
    checks = {
        "source_topology_hash_exact": build_plan_ir.get("source_topology_sha256") == topology_sha,
        "source_spec_hash_exact": build_plan_ir.get("source_spec_sha256") == spec_sha,
        "build_plan_self_hash_exact": build_plan_ir.get("plan_sha256") == plan_sha,
        "unit_records_exact": plan_units == topology_units,
        "arc_records_exact": plan_arcs == topology_arcs,
        "spec_records_exact": plan_specs == spec_rows,
        "all_semantic_sections_present": all(section in build_plan_ir for section in SEMANTIC_SECTIONS),
        "case_identity_consistent": len(
            {
                topology_ir.get("case_id"),
                spec_ir.get("case_id"),
                build_plan_ir.get("case_id"),
            }
        ) == 1,
    }
    report = {
        "schema_version": "pre-solve-binding/v5",
        "topology_sha256": topology_sha,
        "spec_sha256": spec_sha,
        "build_plan_sha256": plan_sha,
        "unit_ids": unit_ids,
        "arc_ids": arc_ids,
        "spec_record_sha256": [canonical_json_sha256(row) for row in spec_rows],
        "semantic_section_sha256": semantic_hashes,
        "checks": checks,
        "passed": all(checks.values()),
        "failed_checks": sorted(name for name, passed in checks.items() if not passed),
    }
    return report
