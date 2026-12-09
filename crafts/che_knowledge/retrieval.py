"""Case-identity-free retrieval for small ChE knowledge components.

The catalog is intentionally data-only.  Retrieval may inspect normalized user
text and promoted visual labels, but it has no registry, evaluator, runner, or
historical-artifact dependency.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / "che_knowledge" / "catalog.json"
CATALOG_SCHEMA = "compositional_che_skill_catalog/1"
BUNDLE_SCHEMA = "che_skill_bundle/1"
MAX_SKILL_ROLES = 3
MAX_SKILL_RELATIONS = 2
FORBIDDEN_KEYS = frozenset(
    {
        "artifact_path",
        "case_id",
        "case_key",
        "controller_case_key",
        "execution_adapter",
        "property_package",
        "reference_specification",
        "reference_topology",
        "registered_identifiers",
        "registered_topology",
        "runner",
        "source_path",
        "stream_ids",
        "unit_ids",
    }
)


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _walk_keys(value: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(value, dict):
        for key, child in value.items():
            found.add(str(key))
            found.update(_walk_keys(child))
    elif isinstance(value, list):
        for child in value:
            found.update(_walk_keys(child))
    return found


def load_skill_catalog(path: Path = CATALOG_PATH) -> dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"ChE skill catalog must be a JSON object: {path}")
    errors = validate_skill_catalog(value)
    if errors:
        raise ValueError("invalid ChE skill catalog: " + "; ".join(errors))
    return value


def validate_skill_catalog(catalog: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if catalog.get("schema_version") != CATALOG_SCHEMA:
        errors.append(f"unsupported schema_version: {catalog.get('schema_version')!r}")
    boundary = catalog.get("authoring_boundary")
    if not isinstance(boundary, dict):
        errors.append("authoring_boundary must be an object")
    else:
        required_false = {
            "reference_topology_used",
            "reference_specification_used",
            "registered_identifiers_used",
            "execution_adapter_used",
            "legacy_case_log_used",
        }
        for field in sorted(required_false):
            if boundary.get(field) is not False:
                errors.append(f"authoring_boundary.{field} must be false")
    skills = catalog.get("skills")
    if not isinstance(skills, list) or not skills:
        return errors + ["skills must be a non-empty array"]
    seen: set[str] = set()
    for index, skill in enumerate(skills):
        if not isinstance(skill, dict):
            errors.append(f"skills[{index}] must be an object")
            continue
        skill_id = str(skill.get("skill_id") or "")
        if not re.fullmatch(r"[a-z][a-z0-9_]*(?:/v[0-9]+)", skill_id):
            errors.append(f"skills[{index}] has invalid skill_id {skill_id!r}")
        elif skill_id in seen:
            errors.append(f"duplicate skill_id {skill_id!r}")
        seen.add(skill_id)
        if skill.get("knowledge_class") not in {"primitive", "motif", "constraint", "spec_domain"}:
            errors.append(f"skill {skill_id!r} has invalid knowledge_class")
        roles = skill.get("roles")
        relations = skill.get("local_relations")
        if not isinstance(roles, list) or not roles:
            errors.append(f"skill {skill_id!r} roles must be a non-empty array")
            roles = []
        if len(roles) > MAX_SKILL_ROLES:
            errors.append(f"skill {skill_id!r} exceeds the {MAX_SKILL_ROLES}-role locality limit")
        role_names = {
            str(role.get("role") or "")
            for role in roles
            if isinstance(role, dict) and role.get("role")
        }
        if len(role_names) != len(roles):
            errors.append(f"skill {skill_id!r} has invalid or duplicate roles")
        if not isinstance(relations, list):
            errors.append(f"skill {skill_id!r} local_relations must be an array")
            relations = []
        if len(relations) > MAX_SKILL_RELATIONS:
            errors.append(f"skill {skill_id!r} exceeds the {MAX_SKILL_RELATIONS}-relation locality limit")
        for relation in relations:
            if not isinstance(relation, dict):
                errors.append(f"skill {skill_id!r} has a non-object relation")
                continue
            if relation.get("source_role") not in role_names or relation.get("destination_role") not in role_names:
                errors.append(f"skill {skill_id!r} relation references an undeclared local role")
        forbidden = sorted(_walk_keys(skill) & FORBIDDEN_KEYS)
        if forbidden:
            errors.append(f"skill {skill_id!r} contains forbidden fields {forbidden}")
        triggers = skill.get("retrieval_terms")
        if not isinstance(triggers, list) or not all(isinstance(term, str) and term.strip() for term in triggers):
            errors.append(f"skill {skill_id!r} retrieval_terms must be non-empty strings")
    return errors


def _normalized_text(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def _visual_text(visual_graph_ir: dict[str, Any] | None) -> str:
    if not isinstance(visual_graph_ir, dict) or visual_graph_ir.get("status") != "promoted":
        return ""
    values: list[str] = []
    for group in ("nodes", "edges", "signals"):
        for row in visual_graph_ir.get(group, []) or []:
            if not isinstance(row, dict):
                continue
            for field in ("label", "visible_label", "type", "role", "text"):
                value = row.get(field)
                if isinstance(value, str):
                    values.append(value)
    return " ".join(values)


def _match_score(query: str, terms: list[str]) -> tuple[float, list[str]]:
    matched: list[str] = []
    score = 0.0
    padded = f" {query} "
    query_tokens = set(query.split())
    for term in terms:
        normalized = _normalized_text(term)
        if not normalized:
            continue
        tokens = normalized.split()
        phrase_match = f" {normalized} " in padded
        token_match = len(tokens) == 1 and tokens[0] in query_tokens
        if phrase_match or token_match:
            matched.append(term)
            score += 1.0 + min(len(tokens), 4) * 0.25
    return score, matched


def _model_visible_skill(skill: dict[str, Any]) -> dict[str, Any]:
    return {
        field: skill[field]
        for field in (
            "skill_id",
            "knowledge_class",
            "summary",
            "roles",
            "local_relations",
            "constraints",
            "capabilities",
        )
        if field in skill
    }


def retrieve_skill_bundle(
    normalized_request: str,
    visual_graph_ir: dict[str, Any] | None = None,
    *,
    top_k: int = 8,
    catalog: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Retrieve generic local knowledge without accepting any case identity."""

    if not isinstance(top_k, int) or isinstance(top_k, bool) or not 1 <= top_k <= 12:
        raise ValueError("top_k must be an integer from 1 to 12")
    if not str(normalized_request or "").strip():
        raise ValueError("normalized_request must be non-empty")
    catalog = catalog or load_skill_catalog()
    request_text = _normalized_text(str(normalized_request))
    visual_text = _normalized_text(_visual_text(visual_graph_ir))
    combined = " ".join(part for part in (request_text, visual_text) if part)
    ranked: list[tuple[float, str, dict[str, Any], list[str]]] = []
    for skill in catalog["skills"]:
        score, matched = _match_score(combined, list(skill.get("retrieval_terms") or []))
        if score > 0:
            ranked.append((score, str(skill["skill_id"]), skill, matched))
    ranked.sort(key=lambda row: (-row[0], row[1]))
    selected = ranked[:top_k]
    visible_skills = [_model_visible_skill(row[2]) for row in selected]
    bundle_core = {
        "schema_version": BUNDLE_SCHEMA,
        "retrieval_policy": "normalized_request_plus_promoted_visual_labels_no_case_identity/v1",
        "skills": visible_skills,
        "assembly_instruction": (
            "Select and bind only applicable local skills. Generate fresh unit and stream identifiers, decide how "
            "skills connect, and record unresolved choices. No individual skill is a complete process graph."
        ),
    }
    return {
        **bundle_core,
        "bundle_sha256": hashlib.sha256(_canonical_bytes(bundle_core)).hexdigest(),
        "retrieval_audit": {
            "catalog_version": catalog.get("catalog_version"),
            "catalog_sha256": hashlib.sha256(_canonical_bytes(catalog)).hexdigest(),
            "request_sha256": hashlib.sha256(request_text.encode("utf-8")).hexdigest(),
            "visual_text_sha256": hashlib.sha256(visual_text.encode("utf-8")).hexdigest() if visual_text else None,
            "selected_skill_ids": [row[1] for row in selected],
            "matched_term_hashes": {
                row[1]: [hashlib.sha256(term.encode("utf-8")).hexdigest() for term in row[3]]
                for row in selected
            },
            "case_identity_used": False,
            "registry_imported": False,
        },
    }
