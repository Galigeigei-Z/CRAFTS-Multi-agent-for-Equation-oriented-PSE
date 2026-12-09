"""Create an immutable cooperative stop request for one NC v5 run namespace."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from orchestrator.nc_v5.stop_control import build_stop_request, write_stop_request


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--namespace-root", type=Path, required=True)
    parser.add_argument("--run-namespace", required=True)
    parser.add_argument("--after-case", type=int)
    parser.add_argument("--reason", default="operator_requested_stop")
    args = parser.parse_args()
    path = args.namespace_root.resolve() / "stop_request.json"
    request = build_stop_request(
        run_namespace=args.run_namespace,
        stop_after_case=args.after_case,
        reason=args.reason,
    )
    write_stop_request(path, request)
    print(json.dumps({"passed": True, "stop_request": str(path), **request}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
