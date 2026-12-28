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

### Live asset impact

On UE 5.9 inspect the current Asset Registry with `ue_asset_impact`. Supply
`instance`, the owning session's `task_id`, and a mounted `package` path.
The tool reads registry data without changing or saving assets. The CLI
equivalent for a task started with `ue_connect.py begin` is

```sh
python scripts/ue_asset_impact.py --instance main --task-id TASK --package /Game/Art/T_Wall --depth 2 --limit 24
```

- `direct_dependencies` are inputs used by this package. `direct_referencers`
  are packages that use it. Both count unique package paths, so multiple
  exported objects in one package count once.
- Each `affected` entry includes the minimum reverse distance and one
  shortest `chain` from the target to a consumer. Depth ranges from 1 to 3
  and defaults to 2. The default limit is 24 affected packages, maximum 64.
  At each expansion, project assets under /Game are listed first.
- `partial` means a list reached its cap or a query was incomplete. Inspect
  the list-specific truncation flags and `errors`. The CLI exits with 3 for
  partial, missing or PIE-blocked results, and 2 on invocation failure.
  A successful query covers only the requested depth. Dynamic loads, unsaved
  references and instance overrides need separate checks.
- The registry describes package relationships. It does not prove a visible
  or gameplay effect. Inspect the affected material, Blueprint or level in
  context before selecting follow-up tests.

The isolated UE 5.9.0 CL 61469031 test traced
`/Engine/EngineMaterials/T_Default_Material_Grid_M` through
`/Engine/EngineMaterials/DefaultMaterial` to `/Engine/BasicShapes/Sphere`.
The material's dependency list independently contained the texture. Another
sample returned 102 object paths representing 101 distinct consumer packages.

#### Saved external Actors

Use `depth=1` for direct consumers. A registry edge can point into
`__ExternalActors__` even when the editor's asset existence check returns
false. For standard One File Per Actor paths the tool derives a candidate
map, then calls `FindActors` with only `filter.levelPackage`. This reads
saved descriptors without opening the map or changing the current selection.

- `affected[].saved_actor` records the confirmed level, Actor path, label,
  GUID and class path. The row keeps the original external package and
  registry chain. Match by package and Actor path. Labels can repeat.
- Each registry walk reads at most eight distinct candidate maps, caching
  both successes and failures for that walk. An ambiguous descriptor,
  oversized response or unreadable map leaves a partial report. A multi-page
  scan checks the registry again with a fresh cache.
- At greater depths, `external_actor_referencers_unavailable` means the
  saved Actor was identified but its package cannot be expanded through the
  standard asset tools. Querying such a package directly can return `saved_actor` with
  `external_actor_registry_unavailable`. Neither result proves zero references.

#### Query saved package references through editor Python

When editor Python is appropriate, set `external_registry=true` on
`ue_asset_impact` or use the CLI flag below. It is off by default.

```sh
python scripts/ue_asset_impact.py --instance main --task-id TASK --package /Engine/EngineSky/SM_SkySphere --depth 2 --external-registry
```

The query runs only after a saved Actor has matched and the asset existence
check returned false. The tool checks the Python API and PIE state, then
uses `PythonScriptingTools.execute_python` with a fixed read-only query and
a validated package name. It accepts no Python source from the caller.
The interpreter has full editor access. Keep the flag off when scripting
is unavailable or outside the task's scope.

- Look for `registry_source` equal to `unreal.AssetRegistry` and the
  corresponding `direct_referencers`. Supplying the external package as
  the target also returns its `direct_dependencies`. These are on-disk
  package relationships, which can include script packages.
- Unavailable Python, a loading registry, a missing result or more than
  4,096 entries in a requested list leaves the branch partial. An explicit
  empty list is a successful result. A blocked execution is not retried
  on each subsequent Actor. No editor settings or plug-ins are changed.
- The isolated UE 5.9.0 sky sphere check found 14 affected packages at
  depth two, including both maps through their external Actor packages.
  The two map edges came from the registry independently of descriptor
  ownership. A direct query of the OpenWorld Actor also listed the mesh
  among its dependencies.

#### Unsaved Actor references

Add `scene="selection"` to check the current selection without changing it.
An empty selection stays empty. Use `scene="loaded"` to inspect loaded Actors
in the editor world. The default `off` skips live Actor property reads.

```sh
python scripts/ue_asset_impact.py --instance main --task-id TASK --package /Game/Art/M_Wall --scene selection
python scripts/ue_asset_impact.py --instance main --task-id TASK --package /Game/Art/M_Wall --scene loaded --actor-limit 16
```

- Loaded mode enumerates descriptors with `FindActors(filter.bLoadedOnly=true)`
  and no level package filter. It prioritizes selected Actors, matching classes
  and static mesh Actors. `actor_limit` bounds detailed reads to 1–64 Actors
  (default 24). Select the relevant Actors to narrow a large scan.
- `scene.matches` identifies each Actor by path. Each evidence row reports the
  class or property, optional component and observed reference. `direct`
  points into the requested package. `via_registry` points into a package in
  `affected`. Only that final reference was observed on the Actor. An instance
  override can change what renders even when the indirect chain exists.
- Check `registry_status` and `scene.status` separately. A complete scene
  scan can still have incomplete registry coverage.
- Only classes and structured `refPath` values exposed by
  `GetCanonicalActorState` are checked. Unloaded cells, runtime lookups,
  inherited material defaults and unsupported properties can be absent.
  Never infer that deleting an asset is safe from an empty match list.

On the isolated 5.9.0 build, two unsaved Actors exposed a Blueprint class,
a sphere mesh and its material override. The texture chain above also led
to the sphere through its mesh reference.

#### Continue a large scan

Use `scene_pages` to combine 1–8 pages in one response. The default is one.
For example, inspect up to 192 loaded Actors in a single call with

```sh
python scripts/ue_asset_impact.py --instance main --task-id TASK --package /Game/Art/M_Wall --scene loaded --actor-limit 64 --scene-pages 3
```

The tool checks the Actor list and available undo history after each page.
When it reads multiple pages, it also rechecks the registry before returning
the combined results. Use fewer pages if the client times out.

1. Keep each call's `scene.matches` and `scene.errors`. If `scene.next_cursor`
   is present and non-null, pass it unchanged as `scene_cursor` or append
   `--scene-cursor TOKEN` to the same CLI command. Keep the task, instance,
   package, mode, depth, registry limit and `external_registry` setting.
   Both page size and page count can
   change. Intermediate calls report `partial` and the CLI exits with 3.
2. `scene.pages` shows per-page offsets, attempts, reads, matches and failures.
   `inspected` and `matched` cover this call. Actors with both kinds of evidence
   count once under `direct_actors`. `indirect_only_actors` counts matches that
   have only registry paths in the returned evidence. `inspected_total` spans
   calls and `remaining` counts unattempted Actors. Check the last report for
   `scene.status="reviewed"` and compare `inspected_total` with `total`.
   A failed read or more than eight evidence
   rows per Actor keeps the scan partial even when no pages remain.
   `previous_incomplete` flags earlier gaps and `evidence_truncated` flags
   evidence limits reached during this call.
3. For `stale_cursor`, `scene_changed`, `registry_changed` or `level_changed`,
   discard the old reports and restart without a cursor after editing settles.
   The check uses Actor listings, reference chains and the latest 16 undo
   records and their undo position. With `history_checked=false` the history
   tool was unavailable. Unrecorded edits can escape detection. Rerun after
   known changes even if the cursor still works.

On UE 5.9.0, `/Engine/EngineSky/SM_SkySphere` had five direct consumers.
Two were external Actors with the same label in OpenWorld and ShapesFilter.
The live check found one mesh reference among 145 loaded Actors across pages
of 64, 64 and 17. Keep saved descriptors and live matches separate.

### Offline asset index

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
