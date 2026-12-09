"""NC v5 run terminal and scoring eligibility rules."""

from __future__ import annotations

from typing import Iterable

from .suite_contract import FULL450_PROTOCOL, HISTORICAL_V5_PROTOCOL, completed_state


TERMINAL_CASE_OUTCOMES = {"succeeded", "failed", "timed_out", "stopped"}


def primary_scoring_eligibility(
    case_rows: Iterable[dict[str, object]],
    *,
    fixed_denominator: int = 82,
    workflow_protocol: str = HISTORICAL_V5_PROTOCOL,
) -> dict[str, object]:
    rows = list(case_rows)
    indices = [row.get("suite_index") for row in rows]
    outcomes = [row.get("outcome") for row in rows]
    complete_indices = indices == list(range(1, fixed_denominator + 1))
    all_terminal = all(outcome in TERMINAL_CASE_OUTCOMES for outcome in outcomes)
    no_stopped_case = "stopped" not in outcomes
    terminal_denominator = (
        len(rows) == fixed_denominator
        and complete_indices
        and all_terminal
        and no_stopped_case
    )
    if workflow_protocol == HISTORICAL_V5_PROTOCOL:
        eligible = terminal_denominator and all(
            outcome == "succeeded" for outcome in outcomes
        )
        schema_version = "complete-run-eligibility/v5"
    elif workflow_protocol == FULL450_PROTOCOL:
        if fixed_denominator != 450:
            raise ValueError("full450 protocol requires fixed_denominator=450")
        eligible = terminal_denominator
        schema_version = "complete-run-eligibility-full450/1"
    else:
        raise ValueError(f"unsupported formal workflow protocol: {workflow_protocol}")
    return {
        "schema_version": schema_version,
        "case_count": len(rows),
        f"indices_exact_1_through_{fixed_denominator}": complete_indices,
        "all_cases_terminal": all_terminal,
        "stopped_prefix_absent": no_stopped_case,
        "all_cases_succeeded": all(outcome == "succeeded" for outcome in outcomes),
        "failed_or_timed_out_score_policy": (
            "zero_on_fixed_denominator"
            if workflow_protocol == FULL450_PROTOCOL
            else "ineligible_historical_v5"
        ),
        "primary_scoring_allowed": eligible,
        "fixed_denominator": fixed_denominator,
        "required_state": completed_state(fixed_denominator) if eligible else "INELIGIBLE",
    }
