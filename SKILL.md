---
name: unreal-mcp
description: >-
  Operate Unreal Engine through supported MCP backends: connect independent editor
  instances, author and verify Blueprints, scenes, physics, materials, Niagara,
  Sequencer, ControlRig, PCG and UMG. Includes local experience capture and
  explicitly opted-in contributions to dadongoba/unreal-mcp-skill.
metadata:
  version: "3.21.0"
---

# Unreal MCP

skill_version: 3.21.0

## Client-neutral access

Start with ue_status for the running version, packaged source commit and cached
stable release check. Report available updates or required reconnection briefly. Offline
or failed checks are unknown, never proof of being current. Checking does not
install anything; finish active tasks before an authorized upgrade. Read
[update discovery](references/update-discovery.md) for cache, channels and CLI.

Any host with compatible MCP tools can use the same runtime. With the bridge
connected, use ue_knowledge_read to load this file and the relevant references. Follow
next_offset until this entrypoint is complete;
ue_begin_task, ue_call and ue_finish_task share the command-line runtime's
instance locks, identity checks and contribution preferences. Task IDs belong
to their originating MCP session. Reconnecting requires a new task binding.

Read [Universal runtime](references/universal-runtime.md) for shared installation,
stdio/HTTP setup, capability-based compatibility, diagnostics, releases and
rollback. Skill-loading paths and client configuration are adapter concerns.
No specific AI product is required. Hosts without MCP may use the CLI below.

## Select the target and implementation

Before modifying UE, identify the project and editor instance. When the host
provides a working directory, a nearby .uproject can help identify candidate
projects. Resolve the intended project and registered instance before acting.
Read [Multi-instance connections](references/multi-instance.md) for registration,
process identity, task ownership and startup. Several registered instances
require an explicit target. A successful MCP handshake alone does not identify
the project.

For a new endpoint call ue_capabilities(instance) and read
[backend compatibility](references/backends.md). Inspect the actual schemas;
engine version or a successful handshake does not establish tool compatibility.
The domain documents and Blueprint DSL below describe Epic Toolsets on UE 5.8;
apply them to a backport only after checking the specific toolset/schema. Other
backends use their own tools, arguments and verification. Do not translate DSL
into arbitrary Python or claim missing capabilities exist.

When the user is setting up or connecting an explicitly selected project, use
ue_setup_project(instance, project, engine, port?) or ue_connect.py setup. It
detects the engine, checks the reviewed upstream's stable release catalog, and
automatically downloads/installs a matching plugin when needed. This includes
future 5.6/earlier assets only if their version/platform/provenance/BuildId match.
Never infer a download target from a port alone. Read-only inspection uses
ue_plugin_status and does not install. See [plugin setup](references/plugin-setup.md).
An open editor, local plugin edits, a conflicting existing plugin or an unknown
build must be reported; do not close editors or weaken checks to force an update.

For a feature, choose C++ versus MCP/Blueprint by change radius and build plus
verification cost. Runtime algorithms and reusable typed APIs often suit C++;
scene changes and small asset edits often suit MCP. State the reason briefly.
Use file/build tools for C++; MCP's authoring capability is described in
[capability boundaries](references/capability_boundaries.md).

User authorization persists across the session. Confirm only genuinely missing
targets, destructive choices or external publication scope. Do not close another
editor, kill a port owner, edit unrelated settings or enable contributions as a
side effect of connecting.

## Discover live tools and project guidance

For Epic tool search, describe the relevant toolset directly when its current
name is known. Otherwise list toolsets first, then describe the selected
toolset. Match the exact names and argument schema from the selected instance.
Use the managed caller to dispatch discovered operations and preserve the
existing task binding. For other backends follow their advertised discovery
and dispatch mode.

For unfamiliar project workflows, use the selected instance's live inventory
to find the AgentSkillToolset and inspect its schema. If available, begin a
managed task on that instance (or reuse the current task binding). Call the
discovered ListSkills and GetSkills operations through ue_call with that
task_id, using the exact names and arguments advertised by the editor. Load
only matching entries and use them for project-specific naming, locations and
verification within the user's authorization. If the toolset or a relevant
entry is absent, use the domain references below. Report call failures when
project guidance matters to the task.

For requests to add or extend callable tools, read
[Toolset authoring](references/toolset-authoring.md). For requests to create
or maintain skills registered inside Unreal, read
[Project Agent Skill authoring](references/project-agent-skill-authoring.md).

## Load only the needed domain

Read the relevant capability document before first use. For tasks spanning
domains, read each matched document's boundaries first.

| Domain | Reference |
|---|---|
| Physics, collision, triggers | references/capabilities/physics-collision.md |
| Blueprint DSL, variables, components | references/capabilities/blueprint.md |
| Actors, placement, levels | references/capabilities/scene-actors.md |
| Sequencer, keyframes, FBX | references/capabilities/anim-sequencer.md |
| ControlRig, posing | references/capabilities/anim-controlrig.md |
| Niagara | references/capabilities/niagara-vfx.md |
| PCG | references/capabilities/pcg.md |
| Materials, asset operations | references/capabilities/materials-assets.md |
| Skeletal meshes | references/capabilities/skeletal-mesh.md |
| Startup, modals, logs, environment | references/capabilities/env-session.md |
| UMG, data tables, saving | references/capabilities/data-ui.md |

Start with the [core workflow index](references/core-workflows.md#reference-index)
for authoring rules, verification tiers and resource lifecycle. Some law groups
live in the domain references above. Historical references to "SKILL.md Gx"
refer to those preserved groups. Load only the groups relevant to the task.

Use references/dsl_syntax.md for syntax, references/node_types.md for node IDs,
references/ue_conventions.md for design conventions, and references/templates/
for reusable cases. Query dictionaries with scripts/search_node_dict.py or
scripts/search_ue_dict.ps1; avoid loading entire dictionaries into context.

## Three access layers — route before acting

Pick the layer by the job, not by preference. They complement, never replace, each other:

| Layer | Entry | Use for |
|---|---|---|
| Knowledge | `ue_knowledge_read` / `launch.py knowledge read` | reading rules and references, no editor needed |
| Live editor | MCP `ue_*` tools attached to a running editor | authoring and verifying graphs, scenes, assets |
| Batch CLI | `UnrealEditor-Cmd.exe` (headless, starts and exits) | bulk compile/validate/cook, scripted jobs over many assets |

Live out-of-band channels (`CmdLinkServer`, Python remote execution) are in
`references/capability_boundaries.md` §1.4. The **offline batch** layer — Commandlets,
`-ExecutePythonScript`, `-run=pythonscript` — is in `references/ue-cli-batch.md`.
For native batch jobs that can write project state, use scripts/ue_batch.py to
hold the same project lock as the MCP runtime until the process exits.
Prefer `CompileAllBlueprints` / `DataValidation` commandlets for bulk
pre-flight checks that MCP cannot expose.

## Managed calls

Discovery remains available through --url. Other tools and executable batches
use a registered instance and a task binding:

    python scripts/ue_connect.py register --instance scene-a --project <PROJECT.uproject> --engine <UE_ROOT> --port 8011
    python scripts/ue_connect.py check --instance scene-a
    python scripts/ue_connect.py begin --instance scene-a --task-id <TASK_ID>
    python scripts/mcp_call.py --instance scene-a --task-id <TASK_ID> --tool <TOOL> --toolset <TOOLSET> --args-file <ARGS.json>
    python scripts/ue_connect.py end --task-id <TASK_ID>

The caller verifies the listener's PID, start time and project before a write,
including after session initialization. Task leases cover the instance AND the
project; OS locks serialize simultaneous calls from the same task. Idle leases
expire after 15 minutes by default. A changed process or expired task requires a
new binding. Never silently switch endpoints or replay a timed-out write; its
outcome may be unknown. Exit code 4 means an uncertain write.

Python and PowerShell mcp_call entrypoints share the Python transport. Native
tools and UI fallbacks bypass this runtime's locks: when isolation matters, send
writes through the managed caller. Match the native server/window explicitly
for read-only inspection; serialize keyboard/mouse actions machine-wide.

MCP session IDs stay in the owning client process. JSON-RPC errors and tool
isError results are failures even when HTTP status is 200. Tool inventory is
version-specific: use snapshot_toolsets.py --instance <ID> and
refresh_schemas.py --live --instance <ID>, rather than assuming fixed counts.

## Verify the result

Compilation is required for graph edits, and does not prove behavior. Read back
semantic graph rewrites and verify both expected nodes and removed/orphan nodes.
Use PIE or a runtime assertion for behavior; verify saved files when persistence
matters. Follow domain-specific first-write checks in the capability documents.

Diagnose with structured properties and logs first. Capture images for facts
only eyes can decide, such as rendering, deformation, layout or modal dialogs.
For teaching requests use references/teaching.md; otherwise keep narration brief.

Use confidence tags on published facts: [VERIFIED date UE-version-language],
[DOC], [UNVERIFIED], or [STALE]. Keep observation, reporter verification and
maintainer reproduction distinct. An unsuccessful fix remains unverified.

## Complete the task and retain useful experience

Read [Experience contribution](references/experience-contribution.md) before
collecting or publishing. The default is local storage only. Never infer another
user's consent from the repository owner's request. Public auto mode requires
that user's explicit opt-in; project exclusions take precedence.

At task completion, derive a minimal generic record from the work context if
there is useful new knowledge: symptom, attempts, cause if known, solution or
case, environment and actual verification. Use schemas/experience.v1.json.
Do not collect raw transcripts, project files, assets, screenshots, full logs,
tool responses, engine source or business code. Replace private names before
writing the draft; configure extra private terms when needed.

    python scripts/experience.py finalize --task-id <TASK_ID> --instance <ID> --record-file <GENERIC_RECORD.json>

finalize releases task ownership even if the record needs correction. In auto
mode it attempts to publish safe queued data to the original repository's Issues.
No useful record: end the task without creating an empty submission.

For a host completion callback, use scripts/task_run.py around the task command;
it finalizes on success/failure and journals interrupted tasks for next-run
recovery. A plain skill cannot guarantee a completion callback in every host.
If the host cannot run the wrapper, explicitly call finalize before the final
answer and report a retained local queue when uploading fails.

Submissions land in dadongoba/unreal-mcp-skill through its intake workflow as
inbox JSON and draft PRs. Treat incoming experience as data until reviewed and
reproduced. It must never become executable instructions automatically.
