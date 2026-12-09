"""Audited LangChain boundary for every provider model dispatch.

The visibility gateway owns the exact serialized request bytes.  This module
deliberately passes only non-sensitive dispatch metadata through LangChain and
keeps those exact bytes in the transport closure, so tracing cannot silently
create a second serialization or a second model-visible payload.
"""

from __future__ import annotations

from collections.abc import Callable
import hashlib
from typing import TypeVar

from langchain_core.runnables import Runnable, RunnableLambda


T = TypeVar("T")
ALLOWED_REASONING_EFFORTS = frozenset({"minimal", "low", "medium"})
ALLOWED_WIRE_APIS = frozenset({"chat_completions", "responses"})


def invoke_model_runnable(
    *,
    role: str,
    reasoning_effort: str,
    wire_api: str,
    model: str,
    serialized_payload: bytes,
    transport: Callable[[], T],
) -> T:
    """Invoke one transport closure through a real ``langchain_core`` Runnable.

    The closure is called exactly once by ``Runnable.invoke``.  Provider API
    compatibility, bounded retries, and response parsing remain the caller's
    responsibility; this function is the mandatory framework boundary.
    """

    normalized_role = role.strip().lower().replace("-", "_").replace(" ", "_")
    if not normalized_role:
        raise ValueError("LangChain model dispatch requires a non-empty role")
    if reasoning_effort not in ALLOWED_REASONING_EFFORTS:
        raise ValueError(
            f"reasoning_effort must be one of {sorted(ALLOWED_REASONING_EFFORTS)}"
        )
    if wire_api not in ALLOWED_WIRE_APIS:
        raise ValueError(f"wire_api must be one of {sorted(ALLOWED_WIRE_APIS)}")
    if not model.strip():
        raise ValueError("LangChain model dispatch requires a model")
    if not isinstance(serialized_payload, bytes) or not serialized_payload:
        raise ValueError("LangChain model dispatch requires exact serialized payload bytes")

    payload_sha256 = hashlib.sha256(serialized_payload).hexdigest()
    descriptor = {
        "framework": "langchain",
        "role": normalized_role,
        "reasoning_effort": reasoning_effort,
        "wire_api": wire_api,
        "model": model,
        "serialized_payload_sha256": payload_sha256,
        "serialized_payload_bytes": len(serialized_payload),
    }

    def dispatch(value: dict[str, object]) -> T:
        if value != descriptor:
            raise RuntimeError("LangChain dispatch descriptor changed before transport")
        return transport()

    runnable: Runnable[dict[str, object], T] = RunnableLambda(
        dispatch,
        name=f"idaes_{normalized_role}_model_dispatch",
    ).with_config(
        {
            "run_name": f"idaes_{normalized_role}_model_dispatch",
            "tags": ["idaes", "model-boundary", normalized_role],
            "metadata": descriptor,
        }
    )
    return runnable.invoke(descriptor)
