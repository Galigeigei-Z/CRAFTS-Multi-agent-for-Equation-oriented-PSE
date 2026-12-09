"""Validation for the model-owned composition decision."""

from __future__ import annotations

import re
from typing import Any


ASSEMBLY_SCHEMA = "skill_assembly_ir/1"
SAFE_ID = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def validate_skill_assembly(assembly: dict[str, Any], skill_bundle: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if assembly.get("schema_version") != ASSEMBLY_SCHEMA:
        errors.append(f"unsupported schema_version: {assembly.get('schema_version')!r}")
    available = {
        str(skill.get("skill_id")): {
            str(role.get("role"))
            for role in skill.get("roles", [])
            if isinstance(role, dict) and role.get("role")
        }
        for skill in skill_bundle.get("skills", [])
        if isinstance(skill, dict) and skill.get("skill_id")
    }
    selected = assembly.get("selected_skill_ids")
    if not isinstance(selected, list) or not selected:
        errors.append("selected_skill_ids must be a non-empty array")
        selected = []
    if len(selected) != len(set(selected)):
        errors.append("selected_skill_ids contains duplicates")
    unknown = sorted(set(str(item) for item in selected) - set(available))
    if unknown:
        errors.append(f"selected_skill_ids contains unavailable skills {unknown}")
    bindings = assembly.get("role_bindings")
    if not isinstance(bindings, list) or not bindings:
        errors.append("role_bindings must be a non-empty array")
        bindings = []
    bound_pairs: set[tuple[str, str]] = set()
    for index, binding in enumerate(bindings):
        if not isinstance(binding, dict):
            errors.append(f"role_bindings[{index}] must be an object")
            continue
        skill_id = str(binding.get("skill_id") or "")
        skill_role = str(binding.get("skill_role") or "")
        unit_id = str(binding.get("generated_unit_id") or "")
        if skill_id not in selected:
            errors.append(f"role_bindings[{index}] references an unselected skill")
        elif skill_role not in available.get(skill_id, set()):
            errors.append(f"role_bindings[{index}] references an undeclared skill role")
        if not SAFE_ID.fullmatch(unit_id):
            errors.append(f"role_bindings[{index}] generated_unit_id is not simulator-safe")
        pair = (skill_id, skill_role)
        if pair in bound_pairs:
            errors.append(f"role binding {pair!r} is duplicated")
        bound_pairs.add(pair)
    required_pairs = {
        (skill_id, role)
        for skill_id in selected
        for role in available.get(str(skill_id), set())
    }
    missing_pairs = sorted(required_pairs - bound_pairs)
    if missing_pairs:
        errors.append(f"selected skill roles are not fully bound: {missing_pairs}")
    decisions = assembly.get("assembly_decisions")
    if not isinstance(decisions, list) or not decisions or not all(isinstance(item, str) and item.strip() for item in decisions):
        errors.append("assembly_decisions must contain at least one non-empty decision")
    evidence_links = assembly.get("evidence_links")
    if not isinstance(evidence_links, list) or not evidence_links:
        errors.append("evidence_links must be a non-empty array")
    else:
        allowed_sources = {"user_request", "visual_graph_ir"} | {f"che_skill:{item}" for item in selected}
        for index, link in enumerate(evidence_links):
            if not isinstance(link, dict) or link.get("source") not in allowed_sources or not str(link.get("claim") or "").strip():
                errors.append(f"evidence_links[{index}] has an invalid source or empty claim")
    return errors


def validate_assembly_topology_alignment(
    assembly: dict[str, Any],
    semantic_topology: dict[str, Any],
    skill_bundle: dict[str, Any],
) -> list[str]:
    """Prove that bound skill roles were instantiated in the model graph."""

    errors: list[str] = []
    capabilities = {
        (str(skill.get("skill_id")), str(role.get("role"))): str(role.get("capability") or "")
        for skill in skill_bundle.get("skills", [])
        if isinstance(skill, dict)
        for role in skill.get("roles", [])
        if isinstance(role, dict)
    }
    topology_units = {
        str(unit.get("id")): str(unit.get("capability") or "")
        for unit in semantic_topology.get("units", [])
        if isinstance(unit, dict) and unit.get("id")
    }
    for index, binding in enumerate(assembly.get("role_bindings", []) or []):
        if not isinstance(binding, dict):
            continue
        pair = (str(binding.get("skill_id") or ""), str(binding.get("skill_role") or ""))
        unit_id = str(binding.get("generated_unit_id") or "")
        expected = capabilities.get(pair)
        actual = topology_units.get(unit_id)
        if actual is None:
            errors.append(f"role_bindings[{index}] unit {unit_id!r} is absent from semantic topology")
        elif expected != actual:
            errors.append(
                f"role_bindings[{index}] capability mismatch for {unit_id!r}: expected {expected!r}, got {actual!r}"
            )
    return errors
