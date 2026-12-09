"""Reproducible runtime-environment fingerprint without credentials or host secrets."""

from __future__ import annotations

from functools import lru_cache
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
LOCK_PATH = Path(__file__).resolve().parent / "requirements.lock"
V3_ENVIRONMENT_ROOT = ROOT / "experiment/environments/native_runtime_v3"
V3_PREFIX = V3_ENVIRONMENT_ROOT / "venv"
V3_LOCK_PATH = V3_ENVIRONMENT_ROOT / "requirements.lock"
V5_ENVIRONMENT_ROOT = ROOT / "experiment/environments/native_runtime_v5"
V5_PREFIX = V5_ENVIRONMENT_ROOT / "venv"
V5_LOCK_PATH = V5_ENVIRONMENT_ROOT / "requirements.lock"
PACKAGES = (
    "langgraph",
    "langchain-core",
    "langchain-openai",
    "pydantic",
    "requests",
    "idaes-pse",
    "pyomo",
    "watertap",
    "watertap-solvers",
    "prommis",
    "dispatches",
    "fastapi",
    "uvicorn",
    "pillow",
    "torch",
    "torchvision",
    "transformers",
    "accelerate",
    "safetensors",
    "peft",
    "bitsandbytes",
)


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


@lru_cache(maxsize=1)
def runtime_environment() -> dict[str, Any]:
    packages: dict[str, str | None] = {}
    for name in PACKAGES:
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    solver_path = shutil.which("ipopt")
    solver_version = None
    if solver_path:
        try:
            result = subprocess.run(
                [solver_path, "-v"],
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=5,
            )
            solver_version = (result.stdout or "").splitlines()[0].strip() or None
        except (OSError, subprocess.TimeoutExpired):
            solver_version = None
    active_prefix = Path(sys.prefix).absolute()
    if active_prefix == V5_PREFIX.absolute():
        lock_path = V5_LOCK_PATH
    elif active_prefix == V3_PREFIX.absolute():
        lock_path = V3_LOCK_PATH
    else:
        lock_path = LOCK_PATH
    lock_bytes = lock_path.read_bytes() if lock_path.is_file() else b""
    core = {
        "schema_version": "runtime-environment/1",
        "python_version": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "python_executable": str(Path(sys.executable).absolute()),
        "platform": platform.platform(),
        "packages": packages,
        "solver": {"name": "ipopt", "path": solver_path, "version": solver_version},
        "lock_file": str(lock_path.relative_to(ROOT)),
        "lock_file_sha256": _sha256_bytes(lock_bytes) if lock_bytes else None,
    }
    encoded = json.dumps(core, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return {**core, "environment_sha256": _sha256_bytes(encoded)}


def verify_environment_digest(expected_sha256: str) -> dict[str, Any]:
    environment = runtime_environment()
    actual = str(environment["environment_sha256"])
    if expected_sha256 and expected_sha256 != actual:
        raise ValueError(
            f"runtime environment SHA-256 mismatch: expected {expected_sha256}, actual {actual}"
        )
    return environment
