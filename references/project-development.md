# Project development and verification

Use these optional integrations for projects that need asset dependency queries,
reusable editor operations, source builds or repeatable play tests. The
[managed instance workflow](multi-instance.md) still owns the selected editor
and project. Samples were exercised on UE 5.8.4 / Windows; check the engine
and backend before applying the same assumptions to a different build.

The Windows verification used isolated projects. It captured an asset
dependency, updated and saved a material through managed MCP, ran the door
test through PIE with a CPU/frame trace, built and packaged a separate C++
game, and passed Gauntlet UE.BootTest on that packaged client. A local
Remote Control preset and a project-scoped DDC fill were also exercised.

## Asset context

Run an on-disk asset snapshot in an idle project. Refresh it after saved assets
or dependencies change. Select a mounted root such as /Game or a plugin mount
point. Supply other tags with repeated --tag options.

```text
python scripts/ue_project.py index --editor <UnrealEditor-Cmd> --project <Project.uproject> --log <new-index.log> --output <new-index.json>
python scripts/ue_project.py affected --index <index.json> --package /Game/Props/BP_Door
```

The reverse query reports shortest dependency distance over packages in the
snapshot. Dynamic loads and unsaved objects require additional evidence from
the running project. Use discovered level, selection and actor property tools
for a live target or instance override. Keep project-generated indexes local.

## Reusable editor operations

The optional plugin at integrations/AgentWorkflow ships as source. Add it under
the selected project's Plugins directory and enable it, or build it against
the selected engine with RunUAT BuildPlugin before installing the binary.
Keep the ToolsetRegistry and Python plugins enabled for its material tools.

Discover AgentMaterialTools in the selected editor and use managed MCP calls.
Call read_scalar for the exact material instance and global scalar parameter,
then update_scalar with the observed value, desired value and an explicit
save flag. It verifies readback. A saved package can also be checked in a new
editor session. If the call outcome is uncertain, inspect the value before
retrying. Use the same pattern for other recurring project operations.

## Source build and PIE evidence

```text
python scripts/ue_project.py build --engine <UE_ROOT> --project <Project.uproject> --target <ProjectEditorTarget> --log <new-build.log>
python scripts/ue_project.py verify --editor <UnrealEditor-Cmd> --project <Project.uproject> --filter Project.AgentWorkflow.DoorOverlap --door --trace --log <new-test.log> --report-dir <new-report-directory>
```

Build invokes UBT, which handles UHT. Verify uses the editor automation queue
and requires an explicit passing report even if the editor process exits zero.
The sample test makes a transient test map, starts PIE, and exercises a door
fixture with overlap input. It requires closed, opened and closed observations.
Use a project automation test for a real project Blueprint or actor.

The verification run writes agent-result.json with test names, durations,
errors and sampled events. The optional CPU/frame trace can be loaded in
Unreal Insights. Use structured test observations for behavior and rendered
tests for visual differences. Capture comparable traces before and after a
performance change. Record task duration, UE call count and human
interventions separately when comparing agent workflows.

## BuildGraph, packaged play tests and DDC

Use project targets that exist in the selected engine. Compile Editor, Validate,
Cook and Package are available in the sample BuildGraph. Use --list-only to
inspect the graph. Package requires a new --archive-dir. Set --cook-platform
when targeting a different platform. The build and automation commands share
the managed project lock. Use --state-dir if the MCP bridge uses a nondefault
state directory.

```text
python scripts/ue_project.py pipeline --engine <UE_ROOT> --project <Project.uproject> --editor-target <ProjectEditorTarget> --game-target <GameTarget> --target Package --archive-dir <new-archive> --log <new-package.log>
python scripts/ue_project.py playtest --engine <UE_ROOT> --project <Project.uproject> --build-path <packaged-build> --test UE.BootTest --artifacts <new-artifact-directory> --log <new-playtest.log>
python scripts/ue_project.py warm-cache --editor <UnrealEditor-Cmd> --project <Project.uproject> --log <new-ddc.log>
```

For project-specific packaged gameplay tests, use a suitable Gauntlet test node
or UE.TargetAutomation with --run-test. DDC warming is explicit and scoped to
project content. Sharing DDC requires the project's own cache configuration;
the workflow uses the cache already selected by Unreal.

## Optional Remote Control tuning

Enable Remote Control only on the intended editor. Use a local HTTP listener
and a preset with a single bound scalar or boolean property. This tool checks
that the Remote Control listener and the registered MCP endpoint belong to the
same editor process. It does not start Remote Control or expose additional
properties. Writes require a task lease, an expected value and a readback.

```text
python scripts/ue_tune.py --instance <ID> --task-id <TASK> --port <LOCAL_RC_PORT> --preset <NAME> --property <LABEL>
python scripts/ue_tune.py --instance <ID> --task-id <TASK> --port <LOCAL_RC_PORT> --preset <NAME> --property <LABEL> --expect 100 --value 150
```

The tuning tool changes the exposed property in memory and leaves asset
persistence to the project's workflow. Keep stock Remote Control listeners
local, including any WebSocket listener enabled in that project. Use the MCP
asset tools when the task is to author or save assets.

Epic API references: [Asset Registry](https://dev.epicgames.com/documentation/unreal-engine/asset-registry-in-unreal-engine),
[Automation Tests](https://dev.epicgames.com/documentation/unreal-engine/automation-test-framework-in-unreal-engine),
[BuildGraph](https://dev.epicgames.com/documentation/unreal-engine/buildgraph-for-unreal-engine),
and [Remote Control](https://dev.epicgames.com/documentation/unreal-engine/remote-control-for-unreal-engine).
