"""Measure a UE 5.9 IK goal on the reference pose, in component-space centimeters."""
import argparse
import json
import sqlite3
import sys

from ue_mcp.ik_check import ik_check
from ue_mcp.instances import InstanceError, Store
from ue_mcp.transport import MCPError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("instance", "task-id", "package", "goal"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--target-cm", type=float, nargs=3, required=True, metavar=("X", "Y", "Z"))
    parser.add_argument("--anchor", dest="anchors", action="append", help="Bone expected to stay still. Repeatable")
    parser.add_argument("--tolerance-cm", type=float, default=0.1)
    parser.add_argument("--state-dir")
    args = vars(parser.parse_args())
    try:
        store = Store(args.pop("state_dir"))
        try:
            result = ik_check(store, **args)
        finally:
            store.close()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["status"] == "passed" else 3
    except (MCPError, InstanceError, ValueError, OSError, sqlite3.Error) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
