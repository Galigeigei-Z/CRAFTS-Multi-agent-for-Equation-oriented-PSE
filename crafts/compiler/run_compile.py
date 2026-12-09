#!/usr/bin/env python3
"""Write a hermetic BuildPlanIR from a TopologyIR and optional SpecIR."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from compiler.compile import compile_topology, validate_build_plan


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("topology_ir")
    parser.add_argument("--spec-ir")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    topology = json.loads(Path(args.topology_ir).read_text(encoding="utf-8"))
    spec_ir = json.loads(Path(args.spec_ir).read_text(encoding="utf-8")) if args.spec_ir else None
    try:
        plan = compile_topology(topology, spec_ir)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    errors = validate_build_plan(plan)
    if errors:
        raise SystemExit("build plan validation failed:\n" + "\n".join(f"- {error}" for error in errors))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"schema_version": plan["schema_version"], "unit_count": len(plan["units"]), "arc_count": len(plan["arcs"])}, indent=2))


if __name__ == "__main__":
    main()
