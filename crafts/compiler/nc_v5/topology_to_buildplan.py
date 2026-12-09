"""Compile promoted v5 topology/specification contracts to an exact native plan."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from compiler.compile import compile_topology, validate_build_plan
from orchestrator.nc_v5.state import canonical_json_sha256


def compile_v5_build_plan(
    topology_ir: dict[str, Any], spec_ir: dict[str, Any]
) -> dict[str, Any]:
    """Bind the stable native compiler output inside the v5 BuildPlanIR."""

    native_plan = compile_topology(topology_ir, spec_ir)
    errors = validate_build_plan(native_plan)
    if errors:
        raise ValueError("stable native plan validation failed: " + "; ".join(errors))
    value = {
        "schema_version": "build_plan_ir/v5",
        "case_id": topology_ir.get("case_id"),
        "source_topology_sha256": canonical_json_sha256(topology_ir),
        "source_spec_sha256": canonical_json_sha256(spec_ir),
        "units": deepcopy(topology_ir.get("units") or []),
        "arcs": deepcopy(topology_ir.get("arcs") or []),
        "spec_records": deepcopy(spec_ir.get("specs") or []),
        "components": deepcopy(native_plan.get("components")),
        "property_packages": deepcopy(native_plan.get("property_packages")),
        "initialization": deepcopy(native_plan.get("initialization")),
        "solve": deepcopy(native_plan.get("solve")),
        "native_plan": native_plan,
    }
    value["plan_sha256"] = canonical_json_sha256(value)
    return value
