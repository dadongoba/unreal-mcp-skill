"""Read or edit one native Blueprint DSL scope in an existing managed task."""
import argparse
import json
from pathlib import Path
import sys

from ue_mcp.instances import InstanceError, Store
from ue_mcp.runtime import call
from ue_mcp.native import unpack
from ue_mcp.transport import MCPError, ToolError, TransportError

DSL = "BlueprintToolsets.BlueprintDslToolset"
BP = "BlueprintToolsets.BlueprintToolset"


def read_scope(invoke, target):
    data = invoke(DSL, "Read", target)
    if (not isinstance(data, dict) or not isinstance(data.get("dsl"), str)
            or not isinstance(data.get("revision"), str) or not data["revision"]):
        raise ValueError("Expected canonical DSL and a revision")
    return {**target, "revision": data["revision"], "dsl": data["dsl"]}


def edit_scope(invoke, target, snapshot, old, new, report):
    if not isinstance(snapshot, dict) or any(snapshot.get(k) != v for k, v in target.items()):
        raise ValueError("Snapshot does not match the requested Blueprint and scope")
    if not old or old == new:
        raise ValueError("Supply a non-empty original and a different replacement")
    current = read_scope(invoke, target)
    if any(snapshot.get(k) != current[k] for k in ("revision", "dsl")):
        raise ValueError("Stale snapshot. Read again and reconcile changes before editing")
    text = current["dsl"]
    if text.find(old) < 0 or text.find(old) != text.rfind(old):
        raise ValueError("Original text must occur exactly once in this scope")
    expected = text.replace(old, new, 1)
    report["edit"] = "unconfirmed"
    change = invoke(DSL, "Edit", {**target, "revision": current["revision"],
                    "edits": [{"oldString": old, "newString": new}]})
    if (not isinstance(change, dict) or not isinstance(change.get("revision"), str)
            or not change["revision"]):
        raise ValueError("Edit result missing revision. Read back before proceeding")
    report.update(edit="acknowledged", revision=change["revision"],
                  warnings=change.get("warnings", []), entryFallbacks=change.get("entryFallbacks", 0))
    canonical = expected if change.get("bDslOmitted") is True else change.get("dsl")
    if not isinstance(canonical, str):
        raise ValueError("Missing canonical edit result. Read back before proceeding")
    report["compile"] = "unconfirmed"
    diagnostics = invoke(BP, "CompileBlueprint", {"blueprint": {"refPath": target["assetPath"]}})
    if not isinstance(diagnostics, list) or any(not isinstance(d, str) for d in diagnostics):
        raise ValueError("Unexpected Blueprint compiler response")
    report["diagnostics"] = diagnostics
    if any(not d.startswith("Warning:") for d in diagnostics):
        report["compile"] = "review_required"
        raise ValueError("Compiler returned errors or unknown diagnostics")
    report["compile"] = "warnings" if diagnostics else "clean"
    actual = read_scope(invoke, target)
    if actual["revision"] != change["revision"] or actual["dsl"] != canonical:
        raise ValueError("Readback differs from the edit result. Inspect the latest scope")
    if canonical != expected:
        raise ValueError("Editor normalized the replacement. Inspect the canonical DSL")
    report["edit"] = "verified"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--state-dir")
    parser.add_argument("--asset", required=True, help="Blueprint object path, e.g. /Game/BP/A.A")
    parser.add_argument("--scope", required=True, help="GraphName or GraphName/EntryName")
    commands = parser.add_subparsers(dest="command", required=True)
    read = commands.add_parser("read")
    read.add_argument("--out", type=Path, required=True, help="New local JSON snapshot")
    edit = commands.add_parser("edit")
    edit.add_argument("--snapshot", type=Path, required=True)
    edit.add_argument("--old", required=True)
    edit.add_argument("--new", required=True)
    args = parser.parse_args()
    if not args.scope.strip() or not args.asset.strip():
        parser.error("An explicit asset and non-empty graph scope are required")
    binding = {"instance": args.instance, "task": args.task_id}
    target = {"assetPath": args.asset, "scope": args.scope}
    report = {**target, "edit": "not_sent", "saveRequested": False}
    store = Store(args.state_dir)

    def invoke(toolset, name, arguments):
        report["step"] = name
        return unpack(call(store, name, arguments, args.instance, args.task_id, toolset, ue59_only=True))

    try:
        if args.command == "read":
            snapshot = {**binding, **read_scope(invoke, target)}
            with args.out.open("x", encoding="utf-8") as output:
                json.dump(snapshot, output, ensure_ascii=False, indent=2)
            report.update(revision=snapshot["revision"], snapshot=str(args.out))
        else:
            snapshot = json.loads(args.snapshot.read_text(encoding="utf-8-sig"))
            if not isinstance(snapshot, dict) or any(snapshot.get(k) != v for k, v in binding.items()):
                raise ValueError("Read a new snapshot for this instance and task")
            edit_scope(invoke, target, snapshot, args.old, args.new, report)
        print(json.dumps(report))
        return 0
    except (MCPError, InstanceError, OSError, ValueError) as exc:
        if isinstance(exc, ToolError):
            if report.get("step") == "Edit" and "[revision-mismatch]" in str(exc):
                report["edit"] = "revision_conflict"
            if report.get("step") == "CompileBlueprint":
                report["compile"] = "failed"
        report["error"] = str(exc)
        report["next"] = "Read the current scope and reconcile before another edit"
        print(json.dumps(report), file=sys.stderr)
        return 4 if isinstance(exc, TransportError) else 2
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
