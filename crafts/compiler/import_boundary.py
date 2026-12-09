#!/usr/bin/env python3
"""Import-boundary checks for the hermetic compiler."""

from __future__ import annotations

import json
import subprocess
import sys


DENYLIST_ROOTS = {
    "idaes",
    "idaes_examples",
    "watertap",
    "dispatches",
    "stage3_specs_solve",
    "family_registry",
}

PROBE = (
    "import json,sys;"
    "from compiler.compile import compile_topology;"
    "ir=json.load(open(sys.argv[1]));"
    "compile_topology(ir);"
    "print(json.dumps(sorted(sys.modules)))"
)


def assert_hermetic_compile(topology_ir_path: str) -> list[str]:
    proc = subprocess.run(
        [sys.executable, "-c", PROBE, topology_ir_path],
        capture_output=True,
        text=True,
        check=True,
    )
    loaded = json.loads(proc.stdout.strip().splitlines()[-1])
    bad = sorted(module for module in loaded if module.split(".", 1)[0] in DENYLIST_ROOTS)
    if bad:
        raise AssertionError(f"oracle/family modules reachable from compile path: {bad}")
    return loaded
