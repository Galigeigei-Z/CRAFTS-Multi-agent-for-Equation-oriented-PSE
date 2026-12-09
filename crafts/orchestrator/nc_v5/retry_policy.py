"""Typed, bounded failure actions for formal NC v5 execution."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RetryDecision:
    owner: str
    action: str
    maximum: int
    model_repair_allowed: bool


RETRY_POLICY = {
    "transport": RetryDecision("transport", "identical_request_resend", 5, False),
    "structured_parse": RetryDecision("owning_model_role", "structured_repair", 1, True),
    "semantic_contract": RetryDecision("owning_model_role", "semantic_repair", 1, True),
    "identity": RetryDecision("identity_resolver", "terminal", 0, False),
    "visibility": RetryDecision("context_gateway", "terminal", 0, False),
    "environment": RetryDecision("runtime", "terminal_infrastructure", 0, False),
    "compiler_binding": RetryDecision("compiler", "terminal_binding", 0, False),
    "numerical": RetryDecision("native_runner", "deterministic_solver_retry", 1, False),
    "post_solve_binding": RetryDecision("post_solve_audit", "terminal", 0, False),
    "controller_timeout": RetryDecision("control_plane", "terminal", 0, False),
}


def retry_decision(failure_kind: str, *, semantic_repair_enabled: bool = True) -> RetryDecision:
    try:
        decision = RETRY_POLICY[failure_kind]
    except KeyError as exc:
        raise ValueError(f"unknown failure kind: {failure_kind}") from exc
    if failure_kind == "semantic_contract" and not semantic_repair_enabled:
        return RetryDecision("owning_model_role", "terminal", 0, False)
    return decision
