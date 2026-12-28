"""Read a Niagara user float on NiagaraActors in one running UE 5.9 PIE world."""
import argparse
import json
import sqlite3
import sys

from ue_mcp.instances import InstanceError, Store
from ue_mcp.niagara_pie import niagara_pie
from ue_mcp.transport import MCPError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("instance", "task-id", "package", "variable"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--sample-positions", action="store_true",
                        help="Capture one transient simulation frame per active match (max two small systems)")
    parser.add_argument("--state-dir")
    args = vars(parser.parse_args())
    try:
        store = Store(args.pop("state_dir"))
        try:
            result = niagara_pie(store, **args)
        finally:
            store.close()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["status"] == "observed" else 3
    except (MCPError, InstanceError, ValueError, OSError, sqlite3.Error) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
