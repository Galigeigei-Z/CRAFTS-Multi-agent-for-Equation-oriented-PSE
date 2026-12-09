"""Deterministically bind semantic capabilities to executable port contracts.

This module is controller/compiler-side and must never be included in a model
prompt.  The model chooses units, capabilities, semantic channel names, and
connections; the binder owns simulator class and exact port spelling.
"""

from __future__ import annotations

import re
from typing import Any

from compiler.compile import validate_topology_ir


SEMANTIC_SCHEMA = "semantic_topology_ir/1"
BINDING_SCHEMA = "capability_port_binding/1"
SAFE_ID = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# Compiler-private executable mappings.  These records are deliberately not
# imported by che_knowledge and are omitted from every model-visible bundle.
CAPABILITY_PROFILES: dict[str, dict[str, Any]] = {
    "feed_source": {
        "kind": "Feed",
        "inputs": {},
        "outputs": {"material_out": "outlet"},
    },
    "product_sink": {
        "kind": "Product",
        "inputs": {"material_in": "inlet"},
        "outputs": {},
    },
    "generic_unit": {
        "kind": "UnitModelBlock",
        "inputs": {"material_in": "inlet"},
        "outputs": {"material_out": "outlet"},
    },
    "pressure_changer": {
        "kind": "PressureChanger",
        "inputs": {"material_in": "inlet"},
        "outputs": {"material_out": "outlet"},
    },
    "mixer": {
        "kind": "Mixer",
        "inputs": {"material_in:*": "{channel}"},
        "outputs": {"material_out": "outlet"},
        "constructor_list": {"field": "inlet_list", "direction": "input"},
    },
    "splitter": {
        "kind": "Separator",
        "inputs": {"material_in": "inlet"},
        "outputs": {"material_out:*": "{channel}"},
        "constructor_list": {"field": "outlet_list", "direction": "output"},
    },
    "separator": {
        "kind": "Separator",
        "inputs": {"material_in": "inlet"},
        "outputs": {"material_out:*": "{channel}"},
        "constructor_list": {"field": "outlet_list", "direction": "output"},
    },
    "multi_compartment_unit": {
        "kind": "Electrodialysis1D",
        "inputs": {"material_in:*": "{channel}_inlet"},
        "outputs": {"material_out:*": "{channel}_outlet"},
    },
    "utility_header": {
        "kind": "Mixer",
        "inputs": {"material_in:*": "{channel}"},
        "outputs": {"material_out:*": "{channel}"},
    },
}


def _channel(value: str) -> str:
    token = re.sub(r"[^A-Za-z0-9_]+", "_", value.strip()).strip("_").lower()
    if not token or not SAFE_ID.fullmatch(token):
        raise ValueError(f"semantic channel is not simulator-safe: {value!r}")
    return token


def _bind_port(profile: dict[str, Any], direction: str, semantic_port: str) -> str:
    mappings = profile["outputs" if direction == "output" else "inputs"]
    exact = mappings.get(semantic_port)
    if isinstance(exact, str):
        return exact
    prefix, separator, raw_channel = semantic_port.partition(":")
    wildcard = mappings.get(f"{prefix}:*") if separator else None
    if not isinstance(wildcard, str):
        raise ValueError(f"unsupported {direction} semantic port {semantic_port!r}")
    return wildcard.format(channel=_channel(raw_channel))


def bind_semantic_topology(semantic_topology: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compile a model-owned semantic graph into a conventional TopologyIR."""

    if semantic_topology.get("schema_version") != SEMANTIC_SCHEMA:
        raise ValueError(f"unsupported semantic topology schema: {semantic_topology.get('schema_version')!r}")
    units = semantic_topology.get("units")
    relations = semantic_topology.get("relations")
    if not isinstance(units, list) or not units:
        raise ValueError("semantic topology units must be a non-empty array")
    if not isinstance(relations, list):
        raise ValueError("semantic topology relations must be an array")
    profiles_by_unit: dict[str, dict[str, Any]] = {}
    capabilities_by_unit: dict[str, str] = {}
    executable_units: list[dict[str, Any]] = []
    dynamic_ports: dict[tuple[str, str], set[str]] = {}
    for index, unit in enumerate(units):
        if not isinstance(unit, dict):
            raise ValueError(f"units[{index}] must be an object")
        unit_id = str(unit.get("id") or "")
        capability = str(unit.get("capability") or "")
        if not SAFE_ID.fullmatch(unit_id):
            raise ValueError(f"units[{index}] has unsafe id {unit_id!r}")
        if unit_id in profiles_by_unit:
            raise ValueError(f"duplicate semantic unit id {unit_id!r}")
        profile = CAPABILITY_PROFILES.get(capability)
        if profile is None:
            raise ValueError(f"unit {unit_id!r} has unsupported capability {capability!r}")
        profiles_by_unit[unit_id] = profile
        capabilities_by_unit[unit_id] = capability
        executable_units.append({"id": unit_id, "kind": profile["kind"], "constructor": {}})

    executable_arcs: list[dict[str, Any]] = []
    binding_rows: list[dict[str, Any]] = []
    for index, relation in enumerate(relations):
        if not isinstance(relation, dict):
            raise ValueError(f"relations[{index}] must be an object")
        relation_id = str(relation.get("id") or "")
        if not SAFE_ID.fullmatch(relation_id):
            raise ValueError(f"relations[{index}] has unsafe id {relation_id!r}")
        source = relation.get("source")
        destination = relation.get("destination")
        if not isinstance(source, dict) or not isinstance(destination, dict):
            raise ValueError(f"relation {relation_id!r} requires source and destination objects")
        source_unit = str(source.get("unit") or "")
        destination_unit = str(destination.get("unit") or "")
        if source_unit not in profiles_by_unit or destination_unit not in profiles_by_unit:
            raise ValueError(f"relation {relation_id!r} references an unknown unit")
        source_semantic = str(source.get("port") or "")
        destination_semantic = str(destination.get("port") or "")
        source_port = _bind_port(profiles_by_unit[source_unit], "output", source_semantic)
        destination_port = _bind_port(profiles_by_unit[destination_unit], "input", destination_semantic)
        dynamic_ports.setdefault((source_unit, "output"), set()).add(source_port)
        dynamic_ports.setdefault((destination_unit, "input"), set()).add(destination_port)
        arc = {
            "id": relation_id,
            "source": f"{source_unit}.{source_port}",
            "destination": f"{destination_unit}.{destination_port}",
        }
        if relation.get("is_recycle") is True:
            arc["is_recycle"] = True
        executable_arcs.append(arc)
        binding_rows.append(
            {
                "relation_id": relation_id,
                "source_capability": capabilities_by_unit[source_unit],
                "source_semantic_port": source_semantic,
                "source_executable_port": source_port,
                "destination_capability": capabilities_by_unit[destination_unit],
                "destination_semantic_port": destination_semantic,
                "destination_executable_port": destination_port,
            }
        )

    executable_by_id = {unit["id"]: unit for unit in executable_units}
    for unit_id, profile in profiles_by_unit.items():
        constructor_list = profile.get("constructor_list")
        if not isinstance(constructor_list, dict):
            continue
        direction = str(constructor_list["direction"])
        ports = sorted(dynamic_ports.get((unit_id, direction), set()))
        if not ports:
            raise ValueError(f"dynamic-port unit {unit_id!r} has no bound {direction} ports")
        executable_by_id[unit_id]["constructor"][str(constructor_list["field"])] = ports

    tear_streams = [
        {"arc_id": arc["id"], "destination": arc["destination"]}
        for arc in executable_arcs
        if arc.get("is_recycle") is True
    ]
    topology = {
        "schema_version": "topology_ir/1",
        "case_id": "generated_compositional_process",
        "family": "compositional_che_generated",
        "source_url": "local://compositional-che-generated",
        "generation_mode": "compositional_che_assisted_synthesis",
        "units": executable_units,
        "arcs": executable_arcs,
        "tear_streams": tear_streams,
        "feed_specs": [],
        "unit_specs": [],
        "unconnected_feed_ports": [],
        "unconnected_product_ports": [],
        "solve": {"native_solve_disabled": True, "expected_dof": None},
    }
    errors = validate_topology_ir(topology)
    if errors:
        raise ValueError("bound TopologyIR is invalid: " + "; ".join(errors))
    report = {
        "schema_version": BINDING_SCHEMA,
        "model_visible": False,
        "binding_policy": "semantic_capability_to_executable_port/v1",
        "all_units_consumed": len(executable_units) == len(units),
        "all_relations_consumed": len(executable_arcs) == len(relations),
        "binding_rows": binding_rows,
        "registered_case_identity_consumed": False,
        "reference_topology_consumed": False,
    }
    return topology, report
