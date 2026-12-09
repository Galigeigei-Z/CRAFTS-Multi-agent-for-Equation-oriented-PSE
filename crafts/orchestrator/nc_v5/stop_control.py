"""Cooperative, case-boundary stop control for NC v5 suite runs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any


STOP_REQUEST_SCHEMA_VERSION = "nc-v5-stop-request/1"
MAX_SUPPORTED_CASE_INDEX = 450


def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def build_stop_request(
    *,
    run_namespace: str,
    stop_after_case: int | None,
    reason: str,
) -> dict[str, Any]:
    if not run_namespace.strip():
        raise ValueError("run_namespace must be non-empty")
    if stop_after_case is not None and stop_after_case not in range(0, MAX_SUPPORTED_CASE_INDEX + 1):
        raise ValueError(f"stop_after_case must be in 0..{MAX_SUPPORTED_CASE_INDEX}")
    return {
        "schema_version": STOP_REQUEST_SCHEMA_VERSION,
        "requested_at_utc": _timestamp(),
        "run_namespace": run_namespace,
        "stop_after_case": stop_after_case,
        "reason": reason.strip() or "operator_requested_stop",
    }


def write_stop_request(path: Path, request: dict[str, Any]) -> None:
    """Create one immutable stop request; replacement is deliberately forbidden."""

    validate_stop_request(request, expected_run_namespace=str(request.get("run_namespace") or ""))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(request, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def validate_stop_request(
    value: dict[str, Any], *, expected_run_namespace: str
) -> dict[str, Any]:
    if value.get("schema_version") != STOP_REQUEST_SCHEMA_VERSION:
        raise ValueError("stop request schema mismatch")
    if value.get("run_namespace") != expected_run_namespace:
        raise ValueError("stop request namespace mismatch")
    stop_after_case = value.get("stop_after_case")
    if stop_after_case is not None and (
        not isinstance(stop_after_case, int)
        or stop_after_case not in range(0, MAX_SUPPORTED_CASE_INDEX + 1)
    ):
        raise ValueError(
            f"stop_after_case must be null or an integer in 0..{MAX_SUPPORTED_CASE_INDEX}"
        )
    if not str(value.get("requested_at_utc") or "").strip():
        raise ValueError("stop request timestamp is required")
    if not str(value.get("reason") or "").strip():
        raise ValueError("stop request reason is required")
    return value


@dataclass
class StopController:
    request_path: Path
    run_namespace: str
    signal_name: str | None = None
    observed_request: dict[str, Any] | None = None

    def request_from_signal(self, signal_name: str) -> None:
        self.signal_name = signal_name

    def poll(self) -> dict[str, Any] | None:
        if self.observed_request is not None:
            return self.observed_request
        if self.signal_name is not None:
            self.observed_request = {
                "schema_version": STOP_REQUEST_SCHEMA_VERSION,
                "requested_at_utc": _timestamp(),
                "run_namespace": self.run_namespace,
                "stop_after_case": None,
                "reason": f"received_{self.signal_name}",
                "source": "process_signal",
            }
            return self.observed_request
        if not self.request_path.is_file():
            return None
        try:
            value = json.loads(self.request_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid stop request JSON: {self.request_path}") from exc
        if not isinstance(value, dict):
            raise ValueError("stop request must be a JSON object")
        self.observed_request = validate_stop_request(
            value, expected_run_namespace=self.run_namespace
        )
        self.observed_request = {**self.observed_request, "source": "stop_request_file"}
        return self.observed_request

    def should_stop(self, completed_indices: list[int]) -> bool:
        request = self.poll()
        if request is None:
            return False
        stop_after_case = request.get("stop_after_case")
        if stop_after_case is None:
            return True
        return max(completed_indices, default=0) >= int(stop_after_case)
