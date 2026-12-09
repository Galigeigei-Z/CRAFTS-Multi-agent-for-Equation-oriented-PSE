"""Deterministic TopologyIR-to-FV contract validation used by case promotion."""

from __future__ import annotations

import re
from typing import Any


IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


def _check(name: str, passed: bool, **details: Any) -> dict[str, Any]:
    return {"name": name, "pass": bool(passed), **details}


def validate_topology_contract(
    topology: dict[str, Any],
    fv: dict[str, Any],
    *,
    topology_ir_file: str,
    flowsheet_file: str,
) -> dict[str, Any]:
    units = topology.get("units") if isinstance(topology.get("units"), list) else []
    arcs = topology.get("arcs") if isinstance(topology.get("arcs"), list) else []
    unit_ids = [str(unit.get("id") or "") for unit in units if isinstance(unit, dict)]
    arc_ids = [str(arc.get("id") or "") for arc in arcs if isinstance(arc, dict)]
    endpoints = []
    endpoint_issues = []
    declared = set(unit_ids)
    for arc in arcs:
        if not isinstance(arc, dict):
            continue
        for field in ("source", "destination"):
            endpoint = str(arc.get(field) or "")
            endpoints.append(endpoint)
            unit_id, separator, port = endpoint.partition(".")
            if not separator or not unit_id or not port or unit_id not in declared:
                endpoint_issues.append({"arc": arc.get("id"), "field": field, "endpoint": endpoint})

    model = fv.get("model") if isinstance(fv, dict) and isinstance(fv.get("model"), dict) else {}
    fv_units = model.get("unit_models") if isinstance(model.get("unit_models"), dict) else {}
    fv_arcs = model.get("arcs") if isinstance(model.get("arcs"), dict) else {}
    cells = fv.get("cells") if isinstance(fv, dict) and isinstance(fv.get("cells"), list) else []
    cell_ids = {str(cell.get("id") or "") for cell in cells if isinstance(cell, dict)}
    link_ids = {
        str(cell.get("id") or "")
        for cell in cells
        if isinstance(cell, dict) and str(cell.get("type") or "").endswith("Link")
    }
    missing_model_units = sorted(set(unit_ids) - set(fv_units))
    missing_cell_units = sorted(set(unit_ids) - cell_ids)
    missing_model_arcs = sorted(set(arc_ids) - set(fv_arcs))
    missing_link_arcs = sorted(set(arc_ids) - link_ids)

    checks = [
        _check("topology_schema_version", topology.get("schema_version") == "topology_ir/1", actual=topology.get("schema_version")),
        _check("topology_has_units", bool(units), actual=len(units)),
        _check("topology_arcs_list", isinstance(topology.get("arcs"), list), actual=len(arcs)),
        _check("unit_records_complete", len(unit_ids) == len(units) and all(isinstance(unit, dict) and unit.get("kind") for unit in units), actual=len(unit_ids)),
        _check("unit_ids_valid", all(IDENTIFIER.fullmatch(unit_id) for unit_id in unit_ids)),
        _check("unit_ids_unique", len(unit_ids) == len(set(unit_ids))),
        _check("arc_records_complete", len(arc_ids) == len(arcs) and all(isinstance(arc, dict) and arc.get("source") and arc.get("destination") for arc in arcs), actual=len(arc_ids)),
        _check("arc_ids_valid", all(IDENTIFIER.fullmatch(arc_id) for arc_id in arc_ids)),
        _check("arc_ids_unique", len(arc_ids) == len(set(arc_ids))),
        _check("arc_endpoints_declared", not endpoint_issues, issue_count=len(endpoint_issues)),
        _check("fv_payload_object", isinstance(fv, dict)),
        _check("fv_renderable_cells", bool(cells), actual=len(cells)),
        _check("fv_unit_models_cover_topology", not missing_model_units, missing=missing_model_units),
        _check("fv_cells_cover_topology_units", not missing_cell_units, missing=missing_cell_units),
        _check("fv_model_arcs_cover_topology", not missing_model_arcs, missing=missing_model_arcs),
        _check("fv_links_cover_topology_arcs", not missing_link_arcs, missing=missing_link_arcs),
    ]
    errors = [check["name"] for check in checks if check["pass"] is not True]
    return {
        "pass": not errors,
        "stage": "topology_contract_prebuild",
        "kind": "topology_ir_fv_contract",
        "case_id": topology.get("case_id"),
        "family": topology.get("family"),
        "construction_scope": "topology_schema_connectivity_and_fv_materialization_only",
        "native_idaes_construction": "not_claimed",
        "topology_ir": topology_ir_file,
        "idaes_flowsheet_visualization": flowsheet_file,
        "checks": checks,
        "errors": errors,
        "summary": {
            "unit_count": len(unit_ids),
            "arc_count": len(arc_ids),
            "units": unit_ids,
            "arcs": arc_ids,
            "fv_unit_count": len(fv_units),
            "fv_arc_count": len(fv_arcs),
            "renderable_cell_count": len(cells),
        },
        "note": "This deterministic gate validates TopologyIR schema, connectivity, and complete IDAES Flowsheet Visualizer materialization. Native model construction or numerical convergence is established separately by family prebuild and solve reports.",
    }
