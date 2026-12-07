---
name: unreal-mcp
description: >-
  Choose Unreal Engine implementation approaches from user goals, or operate
  Unreal Engine through supported MCP backends: connect independent editor
  instances, author and verify Blueprints, scenes, physics, materials, Niagara,
  Sequencer, ControlRig, PCG and UMG. Includes local experience capture and
  explicitly opted-in contributions to dadongoba/unreal-mcp-skill.
metadata:
  version: "3.21.0"
---

# Unreal MCP

## Route by the requested outcome

| User wants | Use |
|---|---|
| An explanation, reference, or offline design review | Read the relevant knowledge. Use the workspace files, ue_knowledge_read, or launch.py knowledge read. |
| To choose a UE implementation approach | Use [technical selection](references/technical-selection.md) before choosing the execution path. |
| To inspect or change a running project | Use managed MCP calls on the selected editor. |
| A bulk compile, validation, cook, or scripted asset job | Use the [native batch workflow](references/ue-cli-batch.md). Use scripts/ue_batch.py for batch jobs that can write project state. |
| To add a callable tool or a registered Unreal skill | Read [Toolset authoring](references/toolset-authoring.md) or [Project Agent Skill authoring](references/project-agent-skill-authoring.md). |

For asset impact queries, reusable project operations, source builds or
repeatable PIE checks, use the [project workflow](references/project-development.md).
Use C++ and the project's build tools for source changes that belong there.
Reuse existing project patterns. Proceed on clear intent and reversible choices;
ask when a material choice or destructive scope remains unresolved after
inspection.

## Select the target and discover tools

For live work, resolve the intended .uproject and editor instance before calling
project tools. Use ue_status when you need the instance list or runtime status.
For an unavailable connection, diagnose the selected project and listener before
taking recovery action. Use ue_plugin_status for read-only compatibility checks
and ue_setup_project for authorized setup. See [connection diagnostics](references/capabilities/env-session.md#connection-and-tool-discovery-troubleshooting)
and [instance management](references/multi-instance.md). The [shared runtime](references/universal-runtime.md)
covers client configuration, package updates and rollback.

Use ue_capabilities for a new or changed endpoint. With Epic tool search,
describe the relevant toolset directly when its live name is known, or list
toolsets to find it. Reuse a schema confirmed for the same session and editor
generation. Match the live names and arguments. Handle other backends through
their [advertised interface](references/backends.md). A capability listed in a
baseline or a schema still needs verification for the task.

Load relevant project instructions through AgentSkillToolset when project
conventions could change the workflow. Inspect its live schema, then call the
advertised ListSkills/GetSkills through ue_call with the selected instance's
task_id. Use matching entries as project guidance within the user's scope.

## Execute and verify

Begin a managed task before non-discovery editor calls. Reuse that binding
through execution and readback, then finish it even if work fails. The CLI
equivalents are ue_connect.py begin, mcp_call.py, and ue_connect.py end. Follow
[instance management](references/multi-instance.md) for the exact arguments.
Keep the binding with its owning session and editor generation. After reconnect
or editor restart, verify and bind the intended target again. For a long
operation, keep any backend-issued operation ID, the editor identity, and the
test filter or asset paths. After a timeout or disconnect, query the original
operation's status and result when available. An MCP request ID is a transport
identifier unless the backend documents otherwise. If the operation cannot be
identified, check the editor logs and read back the affected state. Retry a
write only after establishing its outcome and replay safety.

The UE 5.8 Automation Test toolset exposes current or most recent results
without a run ID. Match the requested tests and check for concurrent runs
before attributing those results. Tie compile diagnostics to the requested
compile. Report completion, editor readback and runtime evidence separately.
An idle compiler or empty error log can occur without a new compilation.

Choose the smallest change that satisfies the request. For an existing graph,
inspect the affected subgraph before editing it. Compile graph edits and read
back changed connections and any nodes expected to disappear. Match the final
check to the goal: PIE or a runtime assertion for behavior, a saved asset check
for persistence, and visual review for visual outcomes. Use structured state
and logs when they can answer the question. Report exactly what was verified.

Finish the task without an experience record when there is no reusable lesson.
If retaining one, use the [experience workflow](references/experience-contribution.md)
and record only generic facts with their actual verification. Public
contributions require the user's explicit local opt-in.

## Continue after manual editor changes

Use a structured live state response when available to identify the current
world, selection, play state and diagnostics. Check the source Blueprint,
instance overrides and affected asset references before editing a shared
asset. Selection changes inform later requests while an in-progress edit
stays bound to its original target.

If the host and backend support recording between turns, collect the report
before the next turn in the same project and editor instance. Check its
coverage and truncation, and read referenced archives when details were
offloaded. Summarize subtree changes by the affected root, descendant count,
and meaningful property changes. Keep raw details available for investigation.

When recording is unavailable, compare targeted live reads with any
pre-handoff snapshot. Describe the observed differences and distinguish
actions inferred from them. Before writing again, recheck the properties the
plan depends on. Preserve unrelated changes and surface unresolved conflicts
where both edits affect the same value. After external file changes, verify
whether automatic import already processed the expected revision before
requesting an explicit import, reimport or build. Check whether that operation
would interrupt active PIE.

## Look up the relevant reference

Use the live schema for arguments and the tested version, build, and language
for behavior. Start with [version-specific capability boundaries](references/capability_boundaries.md#version-quick-reference)
when capability is in question. The 5.8 DSL examples need live confirmation on
another build or backend. UE 5.9 exposes a different native DSL toolset.

| Domain | Reference |
|---|---|
| Blueprints, components and graphs | [Blueprint workflow](references/capabilities/blueprint.md) |
| Actors and levels | [Scene operations](references/capabilities/scene-actors.md) |
| Collision and triggers | [Physics and collision](references/capabilities/physics-collision.md) |
| Materials and assets | [Material and asset operations](references/capabilities/materials-assets.md) |
| Sequencer | [Sequencer](references/capabilities/anim-sequencer.md) |
| Control Rig | [Control Rig](references/capabilities/anim-controlrig.md) |
| Skeletal meshes | [Skeletal meshes](references/capabilities/skeletal-mesh.md) |
| Niagara | [Niagara](references/capabilities/niagara-vfx.md) |
| PCG | [PCG](references/capabilities/pcg.md) |
| UMG and data | [UI and data](references/capabilities/data-ui.md) |

For graph syntax and IDs use [DSL syntax](references/dsl_syntax.md),
[node types](references/node_types.md), and scripts/search_node_dict.py. Treat
[templates](references/templates/README.md) as examples to adapt. Read
[core rules](references/core-workflows.md#common-pitfalls-law-groups) by topic
and [teaching notes](references/teaching.md) when the user asks to learn.

For MCP-only loading, follow next_offset when a document is paginated.
