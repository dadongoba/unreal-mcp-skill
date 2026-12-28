"""Compare UE 5.9 undo history across managed tasks on one editor instance."""
import argparse
import json
import sqlite3
import sys

from ue_mcp.changes import editor_changes
from ue_mcp.instances import InstanceError, Store
from ue_mcp.transport import MCPError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("mark", "report"))
    parser.add_argument("--instance", required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--state-dir")
    args = parser.parse_args()
    try:
        store = Store(args.state_dir)
        try:
            result = editor_changes(store, args.instance, args.task_id, args.action)
        finally:
            store.close()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (InstanceError, MCPError, OSError, ValueError, sqlite3.Error) as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
