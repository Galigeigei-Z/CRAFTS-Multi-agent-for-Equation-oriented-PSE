"""Frozen opaque-to-canonical identity resolution for NC v5."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from .state import CaseIdentity


def _canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


class AliasBindingResolver:
    def __init__(self, document: dict[str, Any]) -> None:
        if document.get("schema_version") != "case-alias-binding/v5":
            raise ValueError("invalid alias binding schema")
        rows = document.get("bindings")
        if not isinstance(rows, list) or not rows:
            raise ValueError("alias binding requires non-empty bindings")
        self.binding_sha256 = hashlib.sha256(_canonical_bytes(document)).hexdigest()
        self._by_key: dict[tuple[str, str], dict[str, Any]] = {}
        suite_ids: set[str] = set()
        suite_indices: set[int] = set()
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                raise ValueError(f"bindings[{index}] must be an object")
            required = {
                "suite_case_id",
                "canonical_process_id",
                "native_runner_id",
                "opaque_intent_candidate_id",
                "suite_index",
            }
            if set(row) != required:
                raise ValueError(f"bindings[{index}] fields differ from the frozen contract")
            suite_id = str(row["suite_case_id"])
            opaque = str(row["opaque_intent_candidate_id"])
            suite_index = int(row["suite_index"])
            key = (suite_id, opaque)
            if key in self._by_key or suite_id in suite_ids or suite_index in suite_indices:
                raise ValueError("ambiguous or duplicate suite identity binding")
            suite_ids.add(suite_id)
            suite_indices.add(suite_index)
            self._by_key[key] = row

    def resolve(self, suite_case_id: str, opaque_candidate_id: str) -> CaseIdentity:
        row = self._by_key.get((suite_case_id, opaque_candidate_id))
        if row is None:
            raise KeyError("opaque candidate does not resolve for the bound suite case")
        return CaseIdentity(
            suite_case_id=str(row["suite_case_id"]),
            canonical_process_id=str(row["canonical_process_id"]),
            native_runner_id=str(row["native_runner_id"]),
            opaque_intent_candidate_id=str(row["opaque_intent_candidate_id"]),
            alias_binding_sha256=self.binding_sha256,
            suite_index=int(row["suite_index"]),
        )
