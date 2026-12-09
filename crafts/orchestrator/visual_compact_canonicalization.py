"""Representation-only compact visual-field canonicalization for v3."""

from __future__ import annotations

import copy
import hashlib
import json
from typing import Any


COMPACT_TYPE_LIMIT = 32


def _digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    ).hexdigest()


def _nonempty_strings(values: list[Any], *, location: str) -> list[str]:
    if not all(isinstance(value, str) and value.strip() for value in values):
        raise ValueError(f"{location} must contain only non-empty strings")
    return [value.strip() for value in values]


def canonicalize_compact_visual_fields(
    candidate: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Fold only representation-equivalent strings into compact fields.

    It never creates or deletes nodes or edges, nor changes their identifiers.
    A long type that exactly duplicates the visible label is not an equipment
    class at all; replace only that redundant copy with the generic ``unit``
    class while retaining the complete visible text in the label field.
    """

    result = copy.deepcopy(candidate)
    if result.get("v") != "ve/2" or result.get("task") != "full_graph":
        return result, []
    nodes = result.get("nodes")
    if not isinstance(nodes, list):
        return result, []
    raw_edges = result.get("edges")
    raw_signals = result.get("signals", [])
    if not isinstance(raw_edges, list) or not isinstance(raw_signals, list):
        return result, []
    keys_before = set(result)
    changes: list[dict[str, Any]] = []
    for index, node in enumerate(nodes):
        if not isinstance(node, list) or len(node) <= 3:
            continue
        if not all(isinstance(value, str) and value.strip() for value in node[:3]):
            raise ValueError(f"compact nodes[{index}] first three fields must be non-empty strings")
        trailing = _nonempty_strings(
            node[3:], location=f"compact nodes[{index}] trailing visible labels"
        )
        before = copy.deepcopy(node)
        merged = "; ".join((node[2].strip(), *trailing))
        nodes[index] = [node[0].strip(), node[1].strip(), merged]
        changes.append(
            {
                "kind": "merge_model_emitted_trailing_node_labels",
                "node_index": index,
                "visual_id": node[0].strip(),
                "trailing_label_count": len(trailing),
                "before_sha256": _digest(before),
                "after_sha256": _digest(nodes[index]),
            }
        )

    for index, node in enumerate(nodes):
        if not isinstance(node, list) or len(node) != 3:
            continue
        if not all(isinstance(value, str) and value.strip() for value in node):
            continue
        visual_id, equipment_type, visible_label = (value.strip() for value in node)
        if len(equipment_type) <= COMPACT_TYPE_LIMIT or equipment_type != visible_label:
            continue
        before = copy.deepcopy(node)
        nodes[index] = [visual_id, "unit", visible_label]
        changes.append(
            {
                "kind": "genericize_redundant_long_node_type",
                "node_index": index,
                "visual_id": visual_id,
                "visible_label_preserved": True,
                "before_sha256": _digest(before),
                "after_sha256": _digest(nodes[index]),
            }
        )

    for index, edge in enumerate(raw_edges):
        if not isinstance(edge, list) or len(edge) <= 3:
            continue
        first = _nonempty_strings(
            edge[:2], location=f"compact edges[{index}] endpoints"
        )
        labels = _nonempty_strings(
            edge[2:], location=f"compact edges[{index}] visible labels"
        )
        before = copy.deepcopy(edge)
        raw_edges[index] = [*first, "; ".join(labels)]
        changes.append(
            {
                "kind": "merge_model_emitted_trailing_edge_labels",
                "edge_index": index,
                "source_visual_id": first[0],
                "destination_visual_id": first[1],
                "label_count": len(labels),
                "before_sha256": _digest(before),
                "after_sha256": _digest(raw_edges[index]),
            }
        )

    invalid_signal_positions: list[str] = []
    for index, signal in enumerate(raw_signals):
        if not isinstance(signal, list):
            continue
        if not signal:
            invalid_signal_positions.append(
                f"signals[{index}] visible values must not be empty"
            )
            continue
        for value_index, value in enumerate(signal):
            if not isinstance(value, str) or not value.strip():
                invalid_signal_positions.append(
                    f"signals[{index}] visible values[{value_index}] is not a non-empty string"
                )
    if invalid_signal_positions:
        positions = "; ".join(invalid_signal_positions)
        raise ValueError(
            f"compact signal visible-value violations ({len(invalid_signal_positions)} positions): "
            f"{positions}. Omit any entire signal row that has an empty value or only identifies "
            "equipment without a visible value"
        )

    for index, signal in enumerate(raw_signals):
        if not isinstance(signal, list):
            continue
        values = _nonempty_strings(
            signal, location=f"compact signals[{index}] visible values"
        )
        before = copy.deepcopy(signal)
        raw_signals[index] = "; ".join(values)
        changes.append(
            {
                "kind": "join_model_emitted_signal_values",
                "signal_index": index,
                "value_count": len(values),
                "before_sha256": _digest(before),
                "after_sha256": _digest(raw_signals[index]),
            }
        )

    if set(result) != keys_before:
        raise AssertionError("representation canonicalization changed graph keys")
    if len(nodes) != len(candidate.get("nodes") or []):
        raise AssertionError("representation canonicalization changed node count")
    for before, after in zip(candidate.get("nodes") or [], nodes):
        if isinstance(before, list) and len(before) >= 2:
            expected_type = before[1].strip()
            if (
                len(before) == 3
                and isinstance(before[2], str)
                and len(expected_type) > COMPACT_TYPE_LIMIT
                and expected_type == before[2].strip()
            ):
                expected_type = "unit"
            if after[:2] != [before[0].strip(), expected_type]:
                raise AssertionError("representation canonicalization changed node identity or type")
    if len(raw_edges) != len(candidate.get("edges") or []):
        raise AssertionError("representation canonicalization changed edge count")
    for before, after in zip(candidate.get("edges") or [], raw_edges):
        if isinstance(before, list) and len(before) >= 2:
            if after[:2] != [str(before[0]).strip(), str(before[1]).strip()]:
                raise AssertionError("representation canonicalization changed edge endpoints")
    return result, changes


def canonicalize_trailing_node_labels(
    candidate: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Backward-compatible prototype name; now covers all compact visible fields."""

    return canonicalize_compact_visual_fields(candidate)
