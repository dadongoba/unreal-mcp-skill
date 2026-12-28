"""Inspect one UE package's direct dependencies and reverse reference chains."""
import argparse
import json
import sqlite3
import sys

from ue_mcp.asset_impact import asset_impact
from ue_mcp.instances import InstanceError, Store
from ue_mcp.transport import MCPError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--package", required=True)
    parser.add_argument("--depth", type=int, default=2)
    parser.add_argument("--limit", type=int, default=24)
    parser.add_argument("--scene", choices=("off", "selection", "loaded"), default="off",
                        help="Also check live Actor and component references")
    parser.add_argument("--actor-limit", type=int, default=24, help="Inspect 1–64 Actors per page")
    parser.add_argument("--scene-pages", type=int, default=1, help="Combine up to 1–8 scene pages per call")
    parser.add_argument("--scene-cursor", help="Resume with scene.next_cursor from the same task and query")
    parser.add_argument("--external-registry", action="store_true",
                        help="Use a fixed editor Python registry query for verified external Actor packages")
    parser.add_argument("--state-dir")
    args = parser.parse_args()
    try:
        store = Store(args.state_dir)
        try:
            report = asset_impact(store, args.instance, args.task_id, args.package, args.depth,
                                  args.limit, args.scene, args.actor_limit, args.scene_cursor, args.scene_pages,
                                  external_registry=args.external_registry)
        finally:
            store.close()
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["status"] == "reviewed" else 3
    except (InstanceError, MCPError, ValueError, OSError, sqlite3.Error) as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
