"""Select guidance per editor generation. Only live schemas authorize automatic tool mappings."""
import json
from pathlib import Path
import re

from .transport import ToolError


def metadata(path):
    try:
        value = Path(path).read_text(encoding="utf-8-sig")
        data = json.loads(value)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def build_info(engine):
    data = metadata(Path(engine) / "Build" / "Build.version")
    parts = [data.get(k) for k in ("MajorVersion", "MinorVersion", "PatchVersion")]
    if parts[2] is None:
        parts.pop()
    if any(type(n) is not int or not 0 <= n <= 999 for n in parts) or not parts[0]:
        return None
    cl = data.get("Changelist")
    return {"version": ".".join(map(str, parts)), "changelist": cl if type(cl) is int and cl >= 0 else None}


def editor_build(executable):
    # Works for Windows, Linux and Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS.
    for parent in Path(executable).parents:
        if parent.name.lower() == "binaries" and parent.parent.name.lower() == "engine":
            return build_info(parent.parent)
    return None


def discovery(caps):
    if not caps or caps.get("backend") != "epic-toolsets":
        return None
    tools = {t["name"]: t.get("inputSchema", {}).get("properties", {}) for t in caps["tools"]}
    plural, single = tools.get("describe_toolsets"), tools.get("describe_toolset")
    if isinstance(plural, dict) and {"toolset_names", "include_schemas"} <= plural.keys():
        return "describe_toolsets"
    if isinstance(single, dict) and "toolset_name" in single:
        return "describe_toolset"
    return None


def route(profile, identity, caps=None):
    """Do not infer engine version from the MCP protocol, port, plugin or tool counts."""
    running = (identity or {}).get("build")
    registered = build_info(Path(profile["engine"]) / "Engine") if profile.get("engine") else None
    assoc = metadata(profile["project"]).get("EngineAssociation") if profile.get("project") else None
    project = assoc if isinstance(assoc, str) and re.fullmatch(r"\d{1,3}\.\d{1,3}(?:\.\d{1,3})?", assoc) else None
    build = running or registered or {}
    version = build.get("version") or project
    source = ("editor_build" if running else "registered_build" if registered else
              "project" if project else "unknown")
    versions = {k: v for k, v in (("editor", (running or {}).get("version")),
                                  ("registered", (registered or {}).get("version")),
                                  ("project", project)) if v}
    minors = {".".join(v.split(".")[:2]) for v in versions.values()}
    family = ".".join(version.split(".")[:2]) if version else None
    adapter = {"5.8": "ue58", "5.9": "ue59"}.get(family)
    status = ("conflict" if len(minors) > 1 else "unknown" if not version else
              "unsupported" if not adapter else "detected" if running else "provisional")
    backend = caps["backend"] if caps else profile.get("backend", "epic-toolsets")
    method = discovery(caps)
    if status == "conflict" or backend != "epic-toolsets":
        adapter = None
    guide = {
        "ue58": ("Use BlueprintTools and inspect the live 5.8 graph/DSL schema. Avoid 5.9-only helpers.",
                 ["references/capabilities/blueprint.md", "references/tool_schemas.md",
                  "references/ue583_baseline.json"]),
        "ue59": ("Check BlueprintDslToolset.Docs and revision before Edit. Avoid read-labelled MVVM queries on fresh widgets.",
                 ["references/ue59-schemas.md", "references/validation/ue59-boundaries.md"]),
    }.get(adapter, ("Use live discovery only. Resolve any version conflict before automation.",
                    ["references/backends.md"]))
    return {"engine_version": version, "changelist": build.get("changelist"), "source": source,
            "versions": versions, "status": status, "backend": backend, "adapter": adapter,
            "description_method": method, "guidance": guide[0], "references": guide[1],
            "inspection_available": bool(method and adapter)}


def require_ue59(profile, identity):
    info = route(profile, identity)
    if info["status"] not in {"detected", "provisional"} or not info["engine_version"].startswith("5.9"):
        raise ToolError("UE 5.9 workflow unavailable for this instance. Check ue_capabilities and the editor build")


# Only allow named, read-only operations. Never translate arbitrary writes by case conversion.
APP = "EditorToolset.EditorAppToolset."
OLD = "editor_toolset.toolsets."
ASSET = OLD + "asset.AssetTools."
NEW = "EditorToolset.AssetToolset."
# 5.8 name, 5.9 name, permitted argument keys, payload kind
OPERATIONS = {
    "current_level": (OLD + "scene.SceneTools.get_current_level", "EditorToolset.LevelToolset.GetCurrentLevel", (), None),
    "pie_state": (APP + "IsPIERunning", APP + "IsPIERunning", (), None),
    "selected_actors": (APP + "GetSelectedActors", APP + "GetSelectedActors", (), None),
    "selected_assets": (APP + "GetSelectedAssets", APP + "GetSelectedAssets", (), None),
    "asset_exists": (ASSET + "exists", NEW + "Exists", ("path",), "string"),
    "asset_class": (ASSET + "get_asset_class", NEW + "GetAssetClass", ("asset_path", "assetPath"), "string"),
    "dependencies": (ASSET + "get_dependencies", NEW + "GetDependencies", ("asset_path", "assetPath"), "string"),
    "referencers": (ASSET + "get_referencers", NEW + "GetReferencers", ("asset_path", "assetPath"), "string"),
    "blueprint_graphs": (OLD + "blueprint.BlueprintTools.list_graphs", "BlueprintToolsets.BlueprintToolset.ListGraphs",
                         ("blueprint",), "object"),
    "widgets": ("UMGToolSet.UMGToolSet.GetWidgets", "UMGEditor.WidgetBlueprintEditorSubsystem.GetWidgets",
                ("widget_blueprint", "widgetBlueprint"), "object"),
    "actor_transform": (OLD + "actor.ActorTools.get_actor_transform", "EditorToolset.ActorToolset.GetActorTransform",
                        ("actor",), "object"),
}


def arguments_for(definition, keys, kind, target):
    schema = definition.get("inputSchema")
    notes = definition.get("annotations", {})
    if (not isinstance(schema, dict) or not isinstance(notes, dict)
            or notes.get("accessMode", "read") != "read" or notes.get("readOnlyHint", True) is not True
            or notes.get("destructiveHint", False) is not False):
        raise ToolError("Invalid or non-read schema for inspection")
    props = schema.get("properties", {})
    required = schema.get("required", [])
    if not isinstance(props, dict) or not isinstance(required, list) or not all(isinstance(k, str) for k in required):
        raise ToolError("Invalid inspection parameters")
    args = {}
    if keys:
        found = [k for k in keys if k in props]
        if len(found) != 1 or not isinstance(target, str) or not target.startswith("/") or len(target) > 2048:
            raise ToolError("Expected one known argument and an absolute Unreal target path")
        key = found[0]
        rule = props[key]
        if not isinstance(rule, dict) or rule.get("type") != kind:
            raise ToolError("Unexpected target type in live schema")
        if kind == "object":
            fields = rule.get("properties")
            required_fields = rule.get("required", [])
            if (not isinstance(fields, dict) or not isinstance(fields.get("refPath"), dict)
                    or fields["refPath"].get("type") != "string" or not isinstance(required_fields, list)
                    or any(field != "refPath" for field in required_fields)):
                raise ToolError("Expected an Unreal refPath object")
            args[key] = {"refPath": target}
        else:
            args[key] = target
    elif target is not None:
        raise ToolError("This inspection does not take a target")
    if set(required) - args.keys():
        raise ToolError("Unexpected required arguments in live schema")
    return args


def inspect_live(client, info, operation, target, verify):
    from snapshot_toolsets import describe_tools
    if operation not in OPERATIONS or not info["inspection_available"]:
        raise ToolError("No matching version and Epic schema for this inspection. Check ue_capabilities")
    older, newer, keys, kind = OPERATIONS[operation]
    full = older if info["adapter"] == "ue58" else newer
    group, name = full.rsplit(".", 1)
    definitions = describe_tools(client, group, info["description_method"], definitions=True, native=True)
    if full not in definitions:
        raise ToolError("Expected tool missing in live schema: " + full)
    args = arguments_for(definitions[full], keys, kind, target)
    verify()
    result = client.call(name, args, group)
    verify()
    return {"operation": operation, "tool": full, "route": info, "result": result}
