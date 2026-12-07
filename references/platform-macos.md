# Unreal MCP on macOS

Use the same [shared runtime](universal-runtime.md) and [instance workflow](multi-instance.md)
as on other supported platforms. Use an available Python 3 interpreter to run
the portable scripts. The skill directory belongs to the host adapter, and
the instance profile determines the port.

## Select the correct Unreal executable

The editor executable is inside the app bundle at
UnrealEditor.app/Contents/MacOS/UnrealEditor. Use the inner binary when passing
project and startup arguments. Register the chosen engine and project with
ue_connect.py, then check that instance. The managed bridge may start before
Unreal; live calls require a reachable editor.

## CLI examples

- Node lookup: python3 scripts/search_node_dict.py -q SpawnActorfromClass --exact
- Check an editor: python3 scripts/ue_connect.py check --instance <ID>
- Managed tool call: python3 scripts/mcp_call.py --instance <ID> --task-id <TASK_ID> --tool <NAME> --toolset <TOOLSET> --args-file args.json
- Offline schema checks: python3 scripts/refresh_schemas.py --strict

For files with spaces, quote each full path. Preserve the live names and casing
advertised by the selected editor. Node palette categories may depend on the
editor language; see [node conventions](node_types.md). If a first-start
firewall prompt blocks the listener, diagnose the selected editor and resolve
the prompt through the host's authorized workflow.
