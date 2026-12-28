"""Check UE import metadata, optionally stage one reviewed PNG texture change."""
import argparse
import json
import sqlite3
import sys

from ue_mcp.asset_refresh import asset_refresh
from ue_mcp.instances import InstanceError, Store
from ue_mcp.transport import MCPError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--package", required=True, help="/Game package path without object suffix")
    parser.add_argument("--source", required=True, help="File inside the registered project")
    parser.add_argument("--apply", help="Plan token from a check in the same task")
    parser.add_argument("--wait-seconds", type=int, default=0, help="Recheck after a 0-15 second import window")
    parser.add_argument("--state-dir")
    args = parser.parse_args()
    try:
        store = Store(args.state_dir)
        try:
            report = asset_refresh(store, args.instance, args.task_id, args.package,
                                   args.source, args.apply, args.wait_seconds)
        finally:
            store.close()
        print(json.dumps(report, indent=2))
        return 4 if report["status"] in ("unknown", "unverified") else 0
    except (InstanceError, MCPError, OSError, ValueError, sqlite3.Error) as error:
        print(str(error), file=sys.stderr)
        if args.apply:
            print("Read back before any further import. Do not automatically retry.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
