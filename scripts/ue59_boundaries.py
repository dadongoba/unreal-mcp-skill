"""Cross-check UE 5.9 tool signatures. Only a reviewed allowlist can run as probes."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

from snapshot_toolsets import describe_tools, description_method, list_toolsets
from ue_mcp.instances import InstanceError, Store, process_identity
from ue_mcp.native import unpack
from ue_mcp.transport import Client, MCPError, ResponseTooLarge, ToolError

# Fully qualified, no arguments, no UI interaction. Never extend by name prefix.
READS = frozenset("""
AnimBlueprintToolset.AnimBlueprintDslToolset.Docs
AutomationTestToolset.AutomationTestToolset.GetTestStatus
BlueprintToolsets.BlueprintDslToolset.Docs
ChaosClothAssetToolset.ChaosClothAssetToolset.GetLiveClothSimulationStats
ConfigSettingsToolset.ConfigSettingsToolset.ListAvailablePlatforms
ConfigSettingsToolset.ConfigSettingsToolset.ListContainers
ControlRigEditor.ControlRigSequencerEditorLibrary.GetDefaultParentKey
ControlRigEditor.ControlRigSequencerEditorLibrary.GetWorldSpaceReferenceKey
DataRegistryToolset.DataRegistryTools.ListRegistries
DataflowAgent.DataflowAgentToolset.ListDataflowCompatibleAssetTypes
DataflowAgent.DataflowAgentToolset.ListNodeTypes
DataflowEditor.DataflowScriptingSubsystem.ListDataflowAssetClasses
EditorToolset.AssetToolset.GetAssetContentRoots
EditorToolset.EditorAppToolset.GetActiveEditorModes
EditorToolset.EditorAppToolset.GetOpenAssets
EditorToolset.EditorAppToolset.GetSelectedActors
EditorToolset.EditorAppToolset.GetSelectedAssets
EditorToolset.EditorAppToolset.IsPIERunning
EditorToolset.EditorAppToolset.ListEditorModes
EditorToolset.LevelToolset.GetCollisionChannels
EditorToolset.LevelToolset.GetCurrentLevel
EditorToolset.LevelToolset.GetDataLayers
EditorToolset.LevelToolset.GetFolders
GASToolsets.AttributeSetToolset.FindAttributeSetClasses
GASToolsets.GameplayCueToolset.FindCueTagsWithoutNotifies
GameFeaturesToolset.GameFeaturesToolset.GetConfiguredAdditionalMetadataKeys
GameFeaturesToolset.GameFeaturesToolset.ListDiscoveredGameFeaturePlugins
GameFeaturesToolset.GameFeaturesToolset.ListEnabledGameFeaturePlugins
GameplayTagsToolset.GameplayTagsToolset.ListTagSourceRoots
GameplayTagsToolset.GameplayTagsToolset.ListTagSources
LevelSequenceEditor.LevelSequenceEditorBlueprintLibrary.GetCurrentLevelSequence
LiveCodingToolset.LiveCodingToolset.IsLiveCodingReady
MetaSoundToolset.MetaSoundDiscoveryToolset.FindRegisteredPages
MetaSoundToolset.MetaSoundDiscoveryToolset.GetAllInterfaces
NavMeshToolset.NavMeshToolset.ListWorlds
NiagaraToolsets.NiagaraToolset_Assets.GetAssetDiscoveryInfo
NiagaraToolsets.NiagaraToolset_System.GetEmitterSchema
NiagaraToolsets.NiagaraToolset_System.GetSystemSchema
OptimusScripting.DeformerGraphScriptingSubsystem.ListComponentSources
OptimusScripting.DeformerGraphScriptingSubsystem.ListDataTypes
PCGEditor.PCGEditorSubsystem.GetExecutionSources
PCGEditor.PCGEditorSubsystem.ListGraphInstances
PCGEditor.PCGEditorSubsystem.ListNativeNodes
PCGToolset.PCGToolset.GetExecutionSources
PCGToolset.PCGToolset.ListAvailableSubgraphs
PCGToolset.PCGToolset.ListGraphInstances
PCGToolset.PCGToolset.ListNativeNodes
PerfToolset.MemoryToolset.GetProcessMemory
PerfToolset.StatsToolset.GetFrameTimings
PerfToolset.StatsToolset.ListStatGroups
RewindDebuggerToolset.RewindDebuggerToolset.GetSessionInfo
SequenceValidator.SequenceValidatorSubsystem.GetValidationRules
SequencerScripting.MovieSceneTimeWarpExtensions.GetTimeWarpClasses
SkeletalMeshEditor.SkeletalMeshEditorSubsystem.ListOpenMeshes
UMGEditor.UMGDebuggerSubsystem.GetWidgetLifetimeLogStatus
UMGEditor.WidgetBlueprintEditorSubsystem.ListWidgetClasses
""".split())
PLAY = "EditorToolset.EditorAppToolset.IsPIERunning"
DIRTY_READS = frozenset("MVVMToolset.MVVMToolset." + name for name in
                        ("ListWidgetViewModels", "ListWidgetViewBindings", "ListWidgetViewEventBindings"))
FIELDS = ("tool", "access", "parameters", "returns", "signature_sha256", "level", "observation", "caution")
TYPES = {"array": (list,), "object": (dict,), "string": (str,), "integer": (int,),
         "number": (float, int), "boolean": (bool,)}


def signature(row):
    data = [row.get(k) for k in ("inputSchema", "outputSchema")]
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def fields(schema):
    if schema is None:
        return {}
    if not isinstance(schema, dict):
        raise ValueError("Invalid tool schema")
    props = schema.get("properties", {})
    required = schema.get("required", [])
    if (schema.get("type") != "object" or not isinstance(props, dict)
            or not isinstance(required, list) or not set(required).issubset(props)
            or any(not k.isidentifier() or not isinstance(v, dict) for k, v in props.items())):
        raise ValueError("Unsupported parameter schema")
    result = {}
    for key, prop in props.items():
        kind = prop.get("type")
        kinds = kind if isinstance(kind, list) else [kind]
        if not kinds or any(k not in TYPES and k != "null" for k in kinds):
            raise ValueError("Unsupported parameter type")
        result[key] = "|".join(kinds) + ("!" if key in required else "")
    return result


def compare(name, row, other):
    access = row.get("annotations", {}).get("accessMode")
    params = fields(row["inputSchema"])
    returns = fields(row.get("outputSchema"))
    fingerprint = signature(row)
    if access not in ("read", "write", "execute"):
        raise ValueError("Unknown tool access mode")
    consistent = (row.get("name") == name
                  and isinstance(other, dict) and other.get("name") == name
                  and fingerprint == signature(other)
                  and other.get("annotations", {}).get("accessMode") == access
                  and other.get("annotations", {}).get("readOnlyHint") is (access == "read"))
    return {"tool": name, "access": access, "parameters": " ".join(f"{k}:{v}" for k, v in params.items()),
            "returns": " ".join(f"{k}:{v}" for k, v in returns.items()),
            "signature_sha256": fingerprint, "level": "L1" if consistent else "L0",
            "observation": "not_run" if consistent else "schema_mismatch",
            "caution": "may_dirty_widget_blueprint" if name in DIRTY_READS else ""}


def probe(client, record):
    name = record["tool"]
    if name not in READS or name in DIRTY_READS or record["level"] != "L1" or record["access"] != "read":
        return
    if "!" in record["parameters"] or not record["returns"].startswith("returnValue:"):
        record["observation"] = "contract_changed"
        return
    group, tool = name.rsplit(".", 1)
    try:
        value = unpack(client.call(tool, {}, group))
    except (ToolError, ValueError, ResponseTooLarge) as exc:
        record["observation"] = type(exc).__name__
        return
    kind = record["returns"].split(":", 1)[1].rstrip("!")
    if value is None:
        record["observation"] = "null"
    elif type(value) not in TYPES.get(kind, ()):
        record["observation"] = "shape_mismatch"
    else:
        record["level"] = "L2"
        # No paths, asset names, raw values, user state or error text in the report.
        record["observation"] = (f"{kind}:{len(value)}" if kind in ("string", "object", "array") else kind)


def describe_batch(client, names):
    result = client.request("tools/call", {"name": "describe_tools", "arguments": {"tool_names": names}})
    data = result.get("structuredContent")
    if data is None:
        data = json.loads(next(c["text"] for c in result["content"] if c.get("type") == "text"))
    if (not isinstance(data, dict) or not isinstance(data.get("tools"), dict)
            or not isinstance(data.get("errors", {}), dict) or set(data["tools"]) - set(names)):
        raise ValueError("Unexpected individual tool descriptions")
    return {k: v for k, v in data["tools"].items() if k not in data.get("errors", {})}


def collect(client, with_reads, verify):
    scopes, _ = list_toolsets(client)
    method = description_method(client)
    if method != "describe_toolsets":
        raise ValueError("UE 5.9 plural discovery required")
    records = {}
    for group in scopes:
        rows = describe_tools(client, group, method, definitions=True)
        names = sorted(rows)
        for i in range(0, len(names), 24):
            batch = names[i:i + 24]
            singles = describe_batch(client, batch)
            for name in batch:
                if name in records:
                    raise ValueError("Duplicate tool identity")
                records[name] = compare(name, rows[name], singles.get(name))
    verify()
    if with_reads:
        guard = records.get(PLAY)
        if (not guard or guard["level"] != "L1" or guard["access"] != "read" or guard["parameters"]
                or guard["returns"] != "returnValue:boolean!"):
            raise ValueError("No verified PIE guard")
        for name in sorted(READS.intersection(records)):
            if unpack(client.call("IsPIERunning", {}, "EditorToolset.EditorAppToolset")) is not False:
                raise ValueError("PIE active or unknown. Stop the probe run")
            probe(client, records[name])
    verify()
    return [records[key] for key in sorted(records)]


def summary(rows):
    return {"tools": len(rows), "toolsets": len({row["tool"].rsplit(".", 1)[0] for row in rows}),
            "levels": dict(Counter(row["level"] for row in rows)),
            "access": dict(Counter(row["access"] for row in rows))}


def differences(rows, baseline):
    """Compare exact identities only. An absent name may be a rename or a disabled plugin."""
    current = {row["tool"] for row in rows}
    previous = {name for names in baseline["toolsets"].values() for name in names}
    return {"common": len(previous & current), "only_current": sorted(current - previous),
            "only_baseline": sorted(previous - current)}


def write_report(path, rows):
    # Never overwrite earlier validation evidence.
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, help="Compare with a snapshot_toolsets JSON inventory")
    parser.add_argument("--probe", action="store_true", help="Also run the fixed read-only probes in an idle test editor")
    parser.add_argument("--state-dir")
    args = parser.parse_args()
    if args.out.suffix.lower() != ".csv" or args.out.exists():
        parser.error("Use a new CSV file")
    store = Store(args.state_dir)
    try:
        profile = store.resolve(args.instance)
        build = json.loads((Path(profile["engine"]) / "Engine/Build/Build.version").read_text(encoding="utf-8-sig"))
        if (build["MajorVersion"], build["MinorVersion"]) != (5, 9):
            raise ValueError("A registered UE 5.9 engine is required")
        with store.write_guard(profile, args.task_id) as identity:
            def verify():
                if process_identity(profile["url"], profile["project"]) != identity:
                    raise InstanceError("Editor changed during capability check")
                store.verify_task(profile, args.task_id, identity)

            with Client(profile["url"], timeout=90) as client:
                rows = collect(client, args.probe, verify)
        report = dict(summary(rows), changelist=build.get("Changelist"))
        if args.baseline:
            report["comparison"] = differences(rows, json.loads(args.baseline.read_text(encoding="utf-8-sig")))
        write_report(args.out, rows)
        print(json.dumps(report))
        return 3 if any(row["level"] == "L0" or row["observation"] in
                        ("shape_mismatch", "contract_changed", "ToolError", "ValueError", "ResponseTooLarge")
                        for row in rows) else 0
    except (InstanceError, MCPError, KeyError, TypeError, ValueError, StopIteration, OSError, sqlite3.Error) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
