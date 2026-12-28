#!/usr/bin/env python3
"""Cross-platform schema drift guard (macOS/Linux/Windows) - Python twin of
refresh_schemas.ps1. DEFAULT (offline, UE NOT required): cross-checks the two baked
sources against each other:
    references/tool_schemas.md    (core toolset signatures)
    references/capabilities/*.md  (per-domain param tables, section 3)
Reports DRIFT / WARN / INFO. --live additionally pulls toolset schemas from a running
UE MCP server and checks tool_schemas.md or the scoped ue59-schemas.md table.

Usage:
    python3 refresh_schemas.py            # offline cross-check
    python3 refresh_schemas.py --live     # + live diff (UE must be running)
"""
import argparse
import glob
import os
import re
import sys

from ue_mcp.transport import MCPError

STOPWORDS = {"str", "ref", "bool", "int", "float", "num", "obj", "optional", "empty",
             "all", "none", "true", "false", "eg", "ie", "etc", "and", "or", "the",
             "with", "for", "use", "default", "if"}

TOOLSETS = [
    "editor_toolset.toolsets.blueprint.BlueprintTools",
    "editor_toolset.toolsets.actor.ActorTools",
    "editor_toolset.toolsets.primitive.PrimitiveTools",
    "editor_toolset.toolsets.object.ObjectTools",
    "editor_toolset.toolsets.scene.SceneTools",
    "editor_toolset.toolsets.asset.AssetTools",
    "EditorToolset.EditorAppToolset",
    "EditorToolset.LogsToolset",
    "editor_toolset.toolsets.skeletal_mesh.SkeletalMeshTools",
    "editor_toolset.toolsets.static_mesh.StaticMeshTools",
    "PhysicsToolsets.PhysicsAssetToolset",
    "editor_toolset.toolsets.material.MaterialTools",
]


def skill_dir():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def parse_param_cell(cell):
    if not cell:
        return []
    c = cell.replace("`", "")
    idx = c.find("\u2014")  # em-dash
    if idx >= 0:
        c = c[:idx]
    c = re.sub(r"\([^)]*\)", " ", c)
    # Commas inside nested option objects separate fields of a single parameter.
    while re.search(r"\{[^{}]*\}", c):
        c = re.sub(r"\{[^{}]*\}", "", c)
    names = []
    for seg in c.split(","):
        s = seg.strip()
        s = re.sub(r"[\[\]{}?<>=].*$", "", s).strip()
        if ":" in s:
            s = s.split(":")[0].strip()
        else:
            s = s.split()[0] if s.split() else ""
        if re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", s) and len(s) > 1 and s.lower() not in STOPWORDS:
            names.append(s)
    seen = []
    for n in names:
        if n not in seen:
            seen.append(n)
    return seen


ROW_RE = re.compile(r"^\|\s*`([^`]+)`\s*\|(.+)\|\s*$")


def parse_tool_schemas(path):
    m = {}
    if not os.path.exists(path):
        return m
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            r = ROW_RE.match(line)
            if not r:
                continue
            tool = r.group(1).strip()
            if "/" in tool:
                continue  # merged rows, not diffable
            m[tool] = parse_param_cell(r.group(2).strip())
    return m


def parse_capability_docs(dirpath):
    m = {}
    if not os.path.isdir(dirpath):
        return m
    for fp in sorted(glob.glob(os.path.join(dirpath, "*.md"))):
        with open(fp, "r", encoding="utf-8") as f:
            for line in f:
                r = ROW_RE.match(line)
                if not r:
                    continue
                tool = re.sub(r"^\w+:\s*", "", r.group(1).strip())
                cell = r.group(2).strip()
                if "/" in tool or not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", tool):
                    continue
                if not re.search(r"[,:]", cell) and cell.strip() != "":
                    continue
                if re.match(r"^(YES|NO|UNKNOWN|silent-fail)", cell):
                    continue  # idempotency-guards tables
                p = parse_param_cell(cell)
                if tool in m:
                    for x in p:
                        if x not in m[tool]:
                            m[tool].append(x)
                else:
                    m[tool] = p
    return m


def offline_check(sd):
    print("=== OFFLINE CROSS-CHECK: tool_schemas.md vs capabilities/*.md ===")
    schemas = parse_tool_schemas(os.path.join(sd, "references", "tool_schemas.md"))
    caps = parse_capability_docs(os.path.join(sd, "references", "capabilities"))
    print("parsed: tool_schemas.md = {} tools, capabilities = {} tools".format(len(schemas), len(caps)))

    drift = warn = info = 0
    for t in sorted(set(schemas) | set(caps)):
        in_s, in_c = t in schemas, t in caps
        if in_s and in_c:
            sp, cp = schemas[t], caps[t]
            inter = [x for x in sp if x in cp]
            only_s = [x for x in sp if x not in cp]
            only_c = [x for x in cp if x not in sp]
            if not inter and (sp or cp):
                print("DRIFT  {}: schemas=[{}] caps=[{}]".format(t, ",".join(sp), ",".join(cp)))
                drift += 1
            elif only_s or only_c:
                print("WARN   {}: only-in-schemas=[{}] only-in-caps=[{}]".format(t, ",".join(only_s), ",".join(only_c)))
                warn += 1
        else:
            src = "tool_schemas-only" if in_s else "caps-only"
            print("INFO   {}: single-source ({})".format(t, src))
            info += 1
    print("--- offline summary: {} DRIFT, {} WARN, {} single-source INFO ---".format(drift, warn, info))
    if drift:
        print("ACTION: fix DRIFT rows first (same tool, disjoint params = one side is stale).")
    coverage_failed = not (set(schemas) & set(caps))
    if coverage_failed:
        print("FAILED: no overlapping documented tools could be checked")
    return schemas, bool(drift or coverage_failed)


def live_check(schemas, url, selected=None, identity_check=None):
    from snapshot_toolsets import Client, describe_tools, description_method, list_toolsets

    failures = 0
    live_map = {}
    with Client(url, timeout=180) as client:
        available, _ = list_toolsets(client)
        method = description_method(client)
        candidates = TOOLSETS
        if method == "describe_toolsets":
            native = parse_tool_schemas(os.path.join(skill_dir(), "references", "ue59-schemas.md"))
            if not native:
                raise ValueError("Missing native UE 5.9 schema reference")
            schemas = native
            candidates = sorted({key.rsplit(".", 1)[0] for key in native})
        toolsets = selected or [name for name in candidates if name in available]
        if not toolsets and method == "describe_toolsets":
            raise ValueError("No documented native toolsets in the live inventory")
        toolsets = toolsets or available
        print(f"=== LIVE PULL: {len(toolsets)} toolsets ===")
        for name in dict.fromkeys(toolsets):
            try:
                if name not in available:
                    raise ValueError("Toolset absent from live inventory")
                tools = describe_tools(client, name, method)
                live_map.update(tools)
                print(f"{name}: {len(tools)} tools parsed")
            except (MCPError, ValueError) as error:
                failures += 1
                print(f"{name} FAILED: {error}")
        if identity_check:
            identity_check()

    by_short_name = {}
    for name in live_map:
        by_short_name.setdefault(name.rsplit(".", 1)[-1], []).append(name)
    print("=== LIVE vs documented parameter names ===")
    checked = drift = warnings = 0
    for documented, params in sorted(schemas.items()):
        names = [documented] if documented in live_map else by_short_name.get(documented, [])
        if len(names) > 1:
            failures += 1
            print(f"LIVE-FAILED {documented}: ambiguous documentation key ({', '.join(names)})")
            continue
        if not names:
            if "." in documented and documented.rsplit(".", 1)[0] in toolsets:
                failures += 1
                print(f"LIVE-FAILED {documented}: missing from selected toolset")
            continue
        name = names[0]
        checked += 1
        live = set(live_map[name])
        missing = sorted(set(params) - live)
        extra = sorted(live - set(params))
        if missing:
            drift += 1
            print(f"LIVE-DRIFT {name}: documented parameters absent: {', '.join(missing)}")
        if extra:
            warnings += 1
            print(f"LIVE-WARN {name}: undocumented parameters: {', '.join(extra)}")
    print(f"--- live summary: {checked} compared, {drift} DRIFT, {warnings} WARN, {failures} FAILED ---")
    return bool(drift or failures or not checked)


def main():
    from ue_mcp.instances import InstanceError, Store, process_identity

    ap = argparse.ArgumentParser(description="Cross-platform schema drift guard")
    ap.add_argument("--strict", action="store_true", help="fail on confirmed drift or missing check coverage")
    ap.add_argument("--live", action="store_true", help="also pull live UE schemas")
    ap.add_argument("--toolset", action="append", help="exact live toolset to check; repeat to select multiple")
    ap.add_argument("--url", help="MCP server URL")
    ap.add_argument("--instance")
    ap.add_argument("--state-dir")
    args = ap.parse_args()
    if args.toolset and not args.live:
        ap.error("--toolset requires --live")

    schemas, failed = offline_check(skill_dir())
    if args.live:
        try:
            store = Store(args.state_dir)
            try:
                profile = store.resolve(args.instance, args.url)
            finally:
                store.close()
            check = None
            if profile.get("project"):
                identity = process_identity(profile["url"], profile["project"])

                def check():
                    if process_identity(profile["url"], profile["project"]) != identity:
                        raise InstanceError("Editor changed during live schema checks")

            failed |= live_check(schemas, profile["url"], args.toolset, check)
        except (InstanceError, MCPError, OSError, ValueError) as error:
            print(f"LIVE FAILED: {error}", file=sys.stderr)
            failed = True
    else:
        print("\n(offline mode only - add --live with UE running to also diff live server schemas)")
    return int(args.strict and failed)


if __name__ == "__main__":
    sys.exit(main())
