"""Review watched or explicitly selected UE source imports without writing assets."""
import argparse
import json
import sqlite3
import sys

from ue_mcp.asset_review import asset_review
from ue_mcp.instances import InstanceError, Store
from ue_mcp.transport import MCPError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--file", action="append", nargs=2, metavar=("SOURCE", "PACKAGE"),
                        help="Repeat to check specific sources. Defaults to the pending journal.")
    parser.add_argument("--state-dir")
    args = parser.parse_args()
    files = [{"source": src, "package": pkg} for src, pkg in args.file] if args.file else None
    try:
        store = Store(args.state_dir)
        try:
            result = asset_review(store, args.instance, args.task_id, files)
        finally:
            store.close()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 3 if result["status"] == "partial" else 0
    except (InstanceError, MCPError, ValueError, OSError, sqlite3.Error) as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
