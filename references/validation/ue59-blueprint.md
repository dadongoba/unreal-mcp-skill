# UE 5.9.0 Blueprint editor test

Windows, CL 61469031, AllToolsets, isolated module-free project, NullRHI.
One managed Epic MCP instance owned the temporary editor. All graph changes
were made to a new Actor Blueprint in that project.

| Step | Evidence |
|---|---|
| Create | `BlueprintToolset.Create` with `assetType.refPath` set to `/Script/Engine.Actor` returned the requested object path. `ListGraphs` included EventGraph. |
| Initial graph | `Read` returned an empty string with a revision. `Write` on that empty graph installed a BeginPlay PrintString event. The editor reformatted the input. |
| Simulated concurrent edit | A separate `Edit` changed the message to `simulated_manual`. A second edit with the previous revision and a currently matching string failed with `[revision-mismatch]`. Readback preserved the first change. |
| Guarded edit | The helper changed the message to `verified_final`. Compile returned an empty diagnostic list. The readback matched the predicted DSL and revision. Reusing the old snapshot stopped before dispatching Edit. |
| Persistence | Explicit `SaveAsset` returned null. The package existed on disk. `ReloadAsset` and a fresh scope read returned the edited text and the same revision. |
| Runtime | Added the asset to an untitled map using `AddToSceneFromAsset` with the package path and identity rotation and scale. PIE changed from stopped to running. The new `LogBlueprintUserMessages` entry identified the spawned Actor and contained `verified_final`. |
| Cleanup | Stopped PIE, confirmed `IsPIERunning` was false and removed only the returned Actor reference. `RemoveFromScene` returned true. |

For a repeat test use a fresh project, asset name and unique message. Match
the new log lines to the particular actor and PIE session. Null return values
from StartPIE, StopPIE or SaveAsset alone do not establish a state change.
This test did not cover multiplayer, rendering, or continuous human activity
tracking. Conflict detection uses explicit reads and server revision checks.
