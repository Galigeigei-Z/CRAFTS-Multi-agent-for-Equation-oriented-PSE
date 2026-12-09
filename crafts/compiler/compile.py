#!/usr/bin/env python3
"""Hermetic TopologyIR to BuildPlanIR compiler.

This module is intentionally pure: it must not import IDAES, WaterTAP, family
reference runners, or instantiate simulation objects.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


PLAN_VERSION = "buildplan/0"
IDENTIFIER_RE = r"^[A-Za-z_][A-Za-z0-9_]*(?:\[[0-9]+\])?$"


def _canon(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(key): _canon(obj[key]) for key in sorted(obj)}
    if isinstance(obj, list):
        return [_canon(item) for item in obj]
    return obj


def _sha(obj: Any) -> str:
    return hashlib.sha256(
        json.dumps(_canon(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def _endpoint(endpoint: str) -> dict[str, str]:
    unit, _, port = endpoint.partition(".")
    return {"unit": unit, "port": port, "path": endpoint}


def _target_unit(target: str) -> str:
    unit, _sep, _port = target.partition(".")
    return unit


def _valid_spec_target(target: str, unit_ids: set[str]) -> bool:
    """Accept unit, multi-unit, and explicit process-scope specification targets."""

    if target in {"system", "flowsheet", "optimization"}:
        return True
    target_units = [_target_unit(item.strip()) for item in target.split("/") if item.strip()]
    return bool(target_units) and all(unit in unit_ids for unit in target_units)


def validate_topology_ir(topology_ir: dict[str, Any]) -> list[str]:
    """Validate the small TopologyIR surface consumed by the compiler."""

    import re

    errors: list[str] = []
    if topology_ir.get("schema_version") != "topology_ir/1":
        errors.append(f"unsupported topology_ir schema_version: {topology_ir.get('schema_version')!r}")

    units = topology_ir.get("units")
    arcs = topology_ir.get("arcs")
    if not isinstance(units, list):
        errors.append("units must be a list")
        units = []
    if not isinstance(arcs, list):
        errors.append("arcs must be a list")
        arcs = []

    unit_ids: set[str] = set()
    unit_kinds: dict[str, str] = {}
    for index, unit in enumerate(units):
        if not isinstance(unit, dict):
            errors.append(f"unit[{index}] must be an object")
            continue
        unit_id = unit.get("id")
        kind = unit.get("kind")
        if not isinstance(unit_id, str) or not unit_id:
            errors.append(f"unit[{index}] missing string id")
            continue
        if not re.fullmatch(IDENTIFIER_RE, unit_id):
            errors.append(f"unit[{index}] id is not a safe Python identifier: {unit_id!r}")
        if unit_id in unit_ids:
            errors.append(f"duplicate unit id: {unit_id!r}")
        unit_ids.add(unit_id)
        if not isinstance(kind, str) or not kind:
            errors.append(f"unit {unit_id!r} missing string kind")
        else:
            unit_kinds[unit_id] = kind
        constructor = unit.get("constructor", {})
        if constructor is not None and not isinstance(constructor, dict):
            errors.append(f"unit {unit_id!r} constructor must be an object")

    arc_ids: set[str] = set()
    arc_destinations: dict[str, str] = {}
    for index, arc in enumerate(arcs):
        if not isinstance(arc, dict):
            errors.append(f"arc[{index}] must be an object")
            continue
        arc_id = arc.get("id")
        if not isinstance(arc_id, str) or not arc_id:
            errors.append(f"arc[{index}] missing string id")
        elif arc_id in arc_ids:
            errors.append(f"duplicate arc id: {arc_id!r}")
        else:
            arc_ids.add(arc_id)
            destination = arc.get("destination")
            if isinstance(destination, str):
                arc_destinations[arc_id] = destination
        for role in ("source", "destination"):
            endpoint = arc.get(role)
            if not isinstance(endpoint, str):
                errors.append(f"arc {arc_id!r} {role} endpoint must be a string")
                continue
            unit, sep, port = endpoint.partition(".")
            if not sep or not unit or not port:
                errors.append(f"arc {arc_id!r} {role} endpoint must be 'unit.port': {endpoint!r}")
                continue
            if unit not in unit_ids:
                errors.append(f"arc {arc_id!r} {role} references unknown unit {unit!r}")

    for group in ("feed_specs", "unit_specs"):
        specs = topology_ir.get(group, [])
        if not isinstance(specs, list):
            errors.append(f"{group} must be a list")
            continue
        for index, spec in enumerate(specs):
            if not isinstance(spec, dict):
                errors.append(f"{group}[{index}] must be an object")
                continue
            target = spec.get("target")
            variable = spec.get("variable")
            if not isinstance(target, str) or not target:
                errors.append(f"{group}[{index}] missing string target")
            elif not _valid_spec_target(target, unit_ids):
                errors.append(f"{group}[{index}] references unknown target unit {target!r}")
            if not isinstance(variable, str) or not variable:
                errors.append(f"{group}[{index}] missing string variable")

    for group in ("unconnected_feed_ports", "unconnected_product_ports"):
        ports = topology_ir.get(group, [])
        if not isinstance(ports, list):
            errors.append(f"{group} must be a list")
            continue
        for index, endpoint in enumerate(ports):
            if not isinstance(endpoint, str):
                errors.append(f"{group}[{index}] must be a string endpoint")
                continue
            unit, sep, port = endpoint.partition(".")
            if not sep or not unit or not port:
                errors.append(f"{group}[{index}] endpoint must be 'unit.port': {endpoint!r}")
            elif unit not in unit_ids:
                errors.append(f"{group}[{index}] references unknown unit {unit!r}")

    # A directed process cycle is chemical-engineering evidence of a recycle.
    # It must be declared explicitly so initialization and scoring cannot treat
    # a closed loop as an acyclic train.
    def process_node(endpoint: Any) -> str:
        unit, separator, port = str(endpoint or "").partition(".")
        if not separator:
            return unit
        port_lower = port.casefold()
        kind_token = re.sub(r"[^a-z0-9]", "", unit_kinds.get(unit, "").casefold())
        # Heat-transfer and pressure-exchange equipment couples energy or
        # pressure without mixing its material channels. Collapsing those
        # channels to one unit node invents false material recycles (for
        # example RO retentate -> PXR brine side -> PXR feed side -> RO).
        # Preserve each declared material side in the cycle graph.
        channel: str | None = None
        for token in ("hot_side", "cold_side", "hot_ch", "cold_ch", "tube", "shell"):
            if token in port_lower:
                channel = token
                break
        side_match = re.search(r"(?:^|\.)(side_[0-9]+)(?:_|\.|$)", port_lower)
        if channel is None and side_match:
            channel = side_match.group(1)
        if channel is None and "heatexchanger" in kind_token:
            if re.search(r"(?:^|\.)hot_", port_lower):
                channel = "hot"
            elif re.search(r"(?:^|\.)cold_", port_lower):
                channel = "cold"
        if "pressureexchanger" in kind_token:
            if "brine" in port_lower:
                channel = "brine"
            elif "feed" in port_lower:
                channel = "feed"
        if channel is not None:
            component = port.split(".", 1)[0] if "." in port else ""
            qualifier = f".{component}" if component else ""
            return f"{unit}{qualifier}::{channel}"
        # A composite official unit may expose internal stages as qualified
        # ports (for example steam_turbine.hp_split[7].outlet_1).  Preserve the
        # first internal component in cycle analysis so sequential re-entry at
        # a different stage is not mislabeled as a flowsheet recycle.
        if "." in port:
            return f"{unit}.{port.split('.', 1)[0]}"
        return unit

    adjacency: dict[str, set[str]] = {}
    declared_tear_ids = {
        str(row.get("arc_id"))
        for row in topology_ir.get("tear_streams", []) or []
        if isinstance(row, dict) and row.get("arc_id")
    }
    recycle_edges: set[tuple[str, str]] = set()
    for arc in arcs:
        if not isinstance(arc, dict):
            continue
        source = process_node(arc.get("source"))
        destination = process_node(arc.get("destination"))
        if source and destination:
            adjacency.setdefault(source, set()).add(destination)
            adjacency.setdefault(destination, set())
            if (
                arc.get("is_recycle") is True
                or arc.get("tear_candidate") is True
                or str(arc.get("id") or "") in declared_tear_ids
            ):
                recycle_edges.add((source, destination))

    def reachable(start: str, target: str) -> bool:
        pending = [start]
        visited: set[str] = set()
        while pending:
            node = pending.pop()
            if node == target:
                return True
            if node in visited:
                continue
            visited.add(node)
            pending.extend(adjacency.get(node, set()).difference(visited))
        return False

    cyclic_edges = {
        (source, destination)
        for source, destinations in adjacency.items()
        for destination in destinations
        if source == destination or reachable(destination, source)
    }
    if cyclic_edges and not (cyclic_edges & recycle_edges):
        errors.append(
            "directed process cycle has no explicit is_recycle or tear_candidate arc"
        )

    tear_streams = topology_ir.get("tear_streams", [])
    if not isinstance(tear_streams, list):
        errors.append("tear_streams must be a list")
    else:
        for index, tear_stream in enumerate(tear_streams):
            if not isinstance(tear_stream, dict):
                errors.append(f"tear_streams[{index}] must be an object")
                continue
            arc_id = tear_stream.get("arc_id")
            if not isinstance(arc_id, str) or not arc_id:
                errors.append(f"tear_streams[{index}] missing string arc_id")
            elif arc_id not in arc_ids:
                errors.append(f"tear_streams[{index}] references unknown arc_id {arc_id!r}")
            destination = tear_stream.get("destination")
            if destination is not None:
                if not isinstance(destination, str):
                    errors.append(f"tear_streams[{index}] destination must be a string endpoint")
                else:
                    unit, sep, port = destination.partition(".")
                    if not sep or not unit or not port:
                        errors.append(f"tear_streams[{index}] destination must be 'unit.port': {destination!r}")
                    elif unit not in unit_ids:
                        errors.append(f"tear_streams[{index}] destination references unknown unit {unit!r}")
                    elif arc_id in arc_destinations and destination != arc_destinations[arc_id]:
                        errors.append(
                            f"tear_streams[{index}] destination {destination!r} does not match arc {arc_id!r} "
                            f"destination {arc_destinations[arc_id]!r}"
                        )

    return errors


def validate_spec_ir_for_topology(spec_ir: dict[str, Any], topology_ir: dict[str, Any]) -> list[str]:
    """Validate the SpecIR surface that is compiled into a BuildPlanIR."""

    errors: list[str] = []
    if spec_ir.get("schema_version") != "spec_ir/1":
        errors.append(f"unsupported spec_ir schema_version: {spec_ir.get('schema_version')!r}")
    if spec_ir.get("topology_schema_version") != topology_ir.get("schema_version"):
        errors.append("spec_ir topology_schema_version does not match TopologyIR")
    for field in ("case_id", "family"):
        spec_value = spec_ir.get(field)
        topology_value = topology_ir.get(field)
        if spec_value != topology_value:
            errors.append(f"spec_ir {field} does not match TopologyIR")

    unit_ids = {
        str(unit.get("id"))
        for unit in topology_ir.get("units", [])
        if isinstance(unit, dict) and unit.get("id")
    }
    specs = spec_ir.get("specs")
    if not isinstance(specs, list):
        errors.append("spec_ir specs must be a list")
        specs = []
    for index, spec in enumerate(specs):
        if not isinstance(spec, dict):
            errors.append(f"spec_ir specs[{index}] must be an object")
            continue
        target = spec.get("target")
        variable = spec.get("variable")
        units = spec.get("units")
        if not isinstance(target, str) or not target:
            errors.append(f"spec_ir specs[{index}] missing string target")
        elif not _valid_spec_target(target, unit_ids):
            errors.append(f"spec_ir specs[{index}] references unknown target {target!r}")
        if not isinstance(variable, str) or not variable:
            errors.append(f"spec_ir specs[{index}] missing string variable")
        if "value" not in spec:
            errors.append(f"spec_ir specs[{index}] missing value")
        if not isinstance(units, str) or not units:
            errors.append(f"spec_ir specs[{index}] missing string units")
    for field in ("terminal_feed_ports", "terminal_product_ports"):
        if not isinstance(spec_ir.get(field), list):
            errors.append(f"spec_ir {field} must be a list")
    for field in ("initialization", "solve"):
        if not isinstance(spec_ir.get(field), dict):
            errors.append(f"spec_ir {field} must be an object")
    return errors


def _compiled_spec_groups(
    topology_ir: dict[str, Any], spec_ir: dict[str, Any] | None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if spec_ir is None:
        return (
            _canon(topology_ir.get("feed_specs", [])),
            _canon(topology_ir.get("unit_specs", [])),
        )

    unit_kinds = {
        str(unit.get("id")): str(unit.get("kind") or "").casefold()
        for unit in topology_ir.get("units", [])
        if isinstance(unit, dict) and unit.get("id")
    }
    feed_kinds = {"feed", "source", "inlet", "feedsource"}
    feed_specs: list[dict[str, Any]] = []
    unit_specs: list[dict[str, Any]] = []
    for spec in spec_ir.get("specs", []):
        compiled = _canon(spec)
        target = str(spec["target"])
        roots = [_target_unit(item.strip()) for item in target.split("/") if item.strip()]
        destination = (
            feed_specs
            if roots and all(unit_kinds.get(root, "") in feed_kinds for root in roots)
            else unit_specs
        )
        destination.append(compiled)
    return feed_specs, unit_specs


def compile_topology(
    topology_ir: dict[str, Any], spec_ir: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Compile generated TopologyIR and optional SpecIR into deterministic BuildPlanIR."""

    errors = validate_topology_ir(topology_ir)
    if errors:
        raise ValueError("topology IR validation failed:\n" + "\n".join(f"- {error}" for error in errors))
    if spec_ir is not None:
        spec_errors = validate_spec_ir_for_topology(spec_ir, topology_ir)
        if spec_errors:
            raise ValueError("spec IR validation failed:\n" + "\n".join(f"- {error}" for error in spec_errors))

    units = sorted(
        (
            {
                "id": str(unit["id"]),
                "kind": str(unit["kind"]),
                "package": str(unit.get("package", "")),
                "stage": str(unit.get("stage", "")),
                "constructor": _canon(unit.get("constructor", {})),
            }
            for unit in topology_ir.get("units", [])
        ),
        key=lambda item: item["id"],
    )
    arcs = sorted(
        (
            {
                "id": str(arc["id"]),
                "source": _endpoint(str(arc["source"])),
                "destination": _endpoint(str(arc["destination"])),
                "stage": str(arc.get("stage", "")),
                "is_recycle": bool(arc.get("is_recycle", False)),
                "tear_candidate": bool(arc.get("tear_candidate", False)),
            }
            for arc in topology_ir.get("arcs", [])
        ),
        key=lambda item: item["id"],
    )
    property_packages = _canon(topology_ir.get("property_packages", {}))
    feed_specs, unit_specs = _compiled_spec_groups(topology_ir, spec_ir)
    artifact_contract = spec_ir if spec_ir is not None else topology_ir
    solve = artifact_contract.get("solve") if isinstance(artifact_contract.get("solve"), dict) else {}
    plan = {
        "schema_version": PLAN_VERSION,
        "case_id": topology_ir.get("case_id"),
        "family": topology_ir.get("family"),
        "source_url": topology_ir.get("source_url"),
        "source_topology_sha256": _sha(topology_ir),
        "source_spec_sha256": _sha(spec_ir) if spec_ir is not None else None,
        "specification_source": "promoted_spec_ir" if spec_ir is not None else "topology_ir_embedded_specs",
        "components": _canon(topology_ir.get("components", {})),
        "property_packages": property_packages,
        "units": units,
        "arcs": arcs,
        "feed_specs": feed_specs,
        "unit_specs": unit_specs,
        "terminal_feed_ports": list(
            artifact_contract.get("terminal_feed_ports", topology_ir.get("unconnected_feed_ports", []))
        ),
        "terminal_product_ports": list(
            artifact_contract.get("terminal_product_ports", topology_ir.get("unconnected_product_ports", []))
        ),
        "translator_constraint_templates": _canon(
            artifact_contract.get(
                "translator_constraint_templates",
                topology_ir.get("translator_constraint_templates", {}),
            )
        ),
        "initialization": _canon(artifact_contract.get("initialization", {})),
        "required_entries": list(topology_ir.get("required_entries", [])),
        "solve": {
            "native_solve_disabled": bool(solve.get("native_solve_disabled", False)),
            "expected_dof": solve.get("expected_dof"),
        },
        "compiler": {
            "mode": "hermetic_json_plan",
            "instantiates_model": False,
            "imports_idaes_or_watertap": False,
        },
    }
    tear_streams = _canon(topology_ir.get("tear_streams", []))
    if not tear_streams:
        tear_streams = [
            {"arc_id": arc["id"], "destination": arc["destination"]["path"]}
            for arc in arcs
            if arc.get("is_recycle")
        ]
    if tear_streams:
        plan["tear_streams"] = tear_streams
    plan["plan_sha256"] = _sha(plan)
    return plan


def validate_build_plan(plan: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if plan.get("schema_version") != PLAN_VERSION:
        errors.append(f"unsupported build plan schema_version: {plan.get('schema_version')!r}")
    if plan.get("compiler", {}).get("instantiates_model") is not False:
        errors.append("compiler.instantiates_model must be false for hermetic plan")
    if plan.get("compiler", {}).get("imports_idaes_or_watertap") is not False:
        errors.append("compiler.imports_idaes_or_watertap must be false for hermetic plan")
    if not isinstance(plan.get("units"), list):
        errors.append("units must be a list")
    if not isinstance(plan.get("arcs"), list):
        errors.append("arcs must be a list")
    if not isinstance(plan.get("feed_specs"), list):
        errors.append("feed_specs must be a list")
    if not isinstance(plan.get("unit_specs"), list):
        errors.append("unit_specs must be a list")
    if plan.get("specification_source") == "promoted_spec_ir" and not isinstance(
        plan.get("source_spec_sha256"), str
    ):
        errors.append("promoted SpecIR BuildPlan must record source_spec_sha256")
    if "tear_streams" in plan and not isinstance(plan.get("tear_streams"), list):
        errors.append("tear_streams must be a list")
    try:
        round_trip = json.loads(json.dumps(plan, sort_keys=True, ensure_ascii=False))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"build plan is not JSON round-trippable: {type(exc).__name__}: {exc}")
    else:
        if round_trip != plan:
            errors.append("build plan JSON round-trip changed the object")
    return errors
