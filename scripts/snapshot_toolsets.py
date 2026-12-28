#!/usr/bin/env python3
"""Capture and compare Epic MCP tool inventories using structured schemas."""
import argparse
from datetime import date
import json
import os
import re
import sys
from pathlib import Path

from ue_mcp.backends import inventory, properties
from ue_mcp.transport import Client, MCPError

NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*$")


def parse_toolsets(raw):
    """Return (real_toolsets, phantom_entries)."""
    toolsets, others = [], []
    for line in raw.split("\n"):
        stripped = line.strip()
        if not stripped.startswith("- "):
            continue
        name = stripped[2:].split(":", 1)[0].strip()
        if not NAME_RE.match(name):
            continue          # description bullet line, not an entry
        if "." in name:
            toolsets.append(name)
        else:
            others.append(name)
    return sorted(set(toolsets)), sorted(set(others))


def description_method(client):
    for tool in inventory(client):
        if tool["name"] == "describe_toolsets":
            fields = properties(tool["inputSchema"])
            if {"toolset_names", "include_schemas"}.issubset(fields):
                return "describe_toolsets"
    return "describe_toolset"


def describe_tools(client, toolset, method="describe_toolset", *, definitions=False, native=False):
    if method == "describe_toolsets":
        result = client.request("tools/call", {
            "name": method,
            "arguments": {"toolset_names": [toolset], "include_schemas": True},
        })
    elif native:
        result = client.request("tools/call", {"name": method, "arguments": {"toolset_name": toolset}})
    else:
        result = client.call(method, {"toolset_name": toolset})
    payloads = [result.get("structuredContent"), result]
    for item in result.get("content", []):
        if item.get("type") != "text":
            continue
        raw = item.get("text", "").strip()
        fenced = re.findall(r"```(?:json)?\s*([\s\S]*?)```", raw, re.IGNORECASE)
        for candidate in [raw, *fenced]:
            try:
                payloads.append(json.loads(candidate))
            except ValueError:
                continue

    for payload in payloads:
        if method == "describe_toolsets":
            if not isinstance(payload, dict) or "toolsets" not in payload:
                continue
            errors = payload.get("errors", {})
            if isinstance(errors, dict) and toolset in errors:
                raise ValueError(f"{toolset}: {errors[toolset]}")
            groups = payload["toolsets"]
            if not isinstance(groups, dict) or toolset not in groups:
                raise ValueError(f"Missing requested toolset {toolset}")
            payload = groups[toolset]
        if isinstance(payload, dict) and "toolset" in payload and isinstance(payload["toolset"], dict):
            payload = payload["toolset"]
        descriptions = payload.get("tools") if isinstance(payload, dict) else payload
        if not isinstance(descriptions, list) or not descriptions:
            continue
        tools = {}
        for tool in descriptions:
            if not isinstance(tool, dict) or not isinstance(tool.get("name"), str):
                raise ValueError(f"Invalid tool definition in {toolset}")
            name = tool["name"]
            schema = tool.get("inputSchema")
            props = schema.get("properties", {}) if isinstance(schema, dict) else None
            if not NAME_RE.fullmatch(name) or not isinstance(props, dict):
                raise ValueError(f"Invalid tool schema in {toolset}")
            if "." in name and not name.startswith(toolset + "."):
                raise ValueError(f"Tool {name} is outside the requested toolset {toolset}")
            full_name = name if name.startswith(toolset + ".") else toolset + "." + name
            if full_name in tools:
                raise ValueError(f"Duplicate tool {full_name}")
            tools[full_name] = tool if definitions else props
        return tools
    raise ValueError(f"No structured tools parsed for {toolset}")


def list_toolsets(client):
    result = client.call("list_toolsets")
    text = "\n".join(item.get("text", "") for item in result.get("content", [])
                     if item.get("type") == "text")
    toolsets, others = parse_toolsets(text)
    if not toolsets:
        raise ValueError("No Epic toolsets parsed from the live inventory")
    return toolsets, others


def snapshot(url, identity_check=None, engine=None):
    with Client(url, timeout=180) as client:
        toolsets, others = list_toolsets(client)
        method = description_method(client)
        inventory = {ts: sorted(describe_tools(client, ts, method)) for ts in toolsets}
        if identity_check:
            identity_check()
    short_names = {name.removeprefix(ts + ".") for ts, names in inventory.items() for name in names}
    return {
        "verified": date.today().isoformat(),
        "capture_method": f"Epic list_toolsets + {method} (structured schema)",
        "backend": "epic-toolsets",
        "identity_verified": identity_check is not None,
        "engine": engine or {"version": None, "changelist": None},
        "toolset_count": len(inventory),
        "tool_count": sum(len(names) for names in inventory.values()),
        "unique_tool_name_count": len(short_names),
        "phantom_list_toolsets_entries": others,
        "toolsets": inventory,
    }


def diff(old, new):
    ot, nt = old.get("toolsets", {}), new.get("toolsets", {})
    lines = []
    for ts in sorted(set(ot) | set(nt)):
        if ts not in ot:
            lines.append("+ TOOLSET  {}".format(ts))
        elif ts not in nt:
            lines.append("- TOOLSET  {}".format(ts))
        else:
            old_names = {name.removeprefix(ts + ".") for name in ot[ts]}
            new_names = {name.removeprefix(ts + ".") for name in nt[ts]}
            added = sorted(new_names - old_names)
            removed = sorted(old_names - new_names)
            for t in added:
                lines.append("  + {:28s} {}".format(t, ts))
            for t in removed:
                lines.append("  - {:28s} {}".format(t, ts))
    if not lines:
        lines.append("no differences")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Snapshot the live UE MCP tool inventory")
    ap.add_argument("--url")
    ap.add_argument("--instance")
    ap.add_argument("--state-dir")
    ap.add_argument("--out", help="output path (default references/ue_baseline.json)")
    ap.add_argument("--diff", help="compare against this baseline JSON and print the delta")
    args = ap.parse_args()

    from ue_mcp.instances import InstanceError, Store, process_identity
    store = Store(args.state_dir)
    try:
        profile = store.resolve(args.instance, args.url)
        engine = None
        check = None
        if profile.get("project"):
            identity = process_identity(profile["url"], profile["project"])

            def check():
                if process_identity(profile["url"], profile["project"]) != identity:
                    raise InstanceError("Editor changed during snapshot capture")

        if profile.get("engine"):
            build_file = Path(profile["engine"]) / "Engine/Build/Build.version"
            if build_file.is_file():
                build = json.loads(build_file.read_text(encoding="utf-8-sig"))
                engine = {"version": "{MajorVersion}.{MinorVersion}.{PatchVersion}".format(**build),
                          "changelist": build.get("Changelist"),
                          "metadata_source": "registered engine Build.version"}
        snap = snapshot(profile["url"], check, engine)
    except (MCPError, InstanceError, OSError, ValueError, KeyError) as error:
        print(str(error), file=sys.stderr)
        return 2
    finally:
        store.close()

    if args.diff:
        with open(args.diff, encoding="utf-8") as f:
            old = json.load(f)
        print("=== drift vs {} ===".format(os.path.basename(args.diff)))
        print("old: {} toolsets / {} tools".format(old.get("toolset_count"), old.get("tool_count")))
        print("new: {} toolsets / {} tools".format(snap["toolset_count"], snap["tool_count"]))
        print()
        print(diff(old, snap))
        return 0

    out = args.out
    if not out:
        here = os.path.dirname(os.path.abspath(__file__))
        out = os.path.join(here, os.pardir, "references", "ue_baseline.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(snap, f, indent=1)
    print("toolsets: {}  tools: {}  unique: {}".format(
        snap["toolset_count"], snap["tool_count"], snap["unique_tool_name_count"]))
    if snap["phantom_list_toolsets_entries"]:
        print("phantom list_toolsets entries (not real toolsets): {}".format(
            ", ".join(snap["phantom_list_toolsets_entries"])))
    print("wrote {}".format(os.path.abspath(out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
