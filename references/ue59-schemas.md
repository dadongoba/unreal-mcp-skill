# UE 5.9 native MCP discovery

On UE 5.9.0 CL 61469031 a module-free Windows project with AllToolsets
advertised 120 toolsets and 2,357 scoped tools with 2,161 distinct short names.
The [verified inventory](validation/ue59-cl61469031.json) records discovery.
See the [capability audit](validation/ue59-boundaries.md) for the double-checked
schema inventory, executed probes, MVVM side effects and persistence tests.
The selected parameter table below covers a smaller set of frequently used tools.
The [older registry capture](ue59_baseline.json) covers CL 60738873.
Counts depend on the project and plugins. Discover the connected build's
catalog before choosing names. Keep the Epic toolset backend for this contract.

Use the advertised `describe_toolsets` with `toolset_names` and
`include_schemas: true`. Select the requested key under `toolsets` and
inspect the parallel `errors` map. For an individual schema use
`describe_tools` with `tool_names` containing fully qualified names.
For dispatch, pass the full toolset name, short tool name and `arguments` to
`call_tool` through the managed client. With older Epic servers that expose
only the singular `describe_toolset`, pass `toolset_name` instead.

## Blueprint changes in a shared editor

An [isolated editor test](validation/ue59-blueprint.md) covered creation,
conflict rejection, compilation, persistence and PIE for one Actor Blueprint.
Verify the target's native tool schemas before using the same workflow.

1. Read `BlueprintToolsets.BlueprintDslToolset.Docs` and inspect the target
   with `Read`. Use the object path (for example `/Game/BP/MyActor.MyActor`).
   Choose `GraphName` or `GraphName/EntryName` for a narrow change. An empty
   scope includes all graphs.
2. Keep the canonical DSL and revision together for the same asset and scope.
   Use `Edit` with a unique, nonempty match and the latest revision. If a
   human edits the asset or the revision conflicts, read again and reconcile
   their changes. Never retry a stale edit as a whole-document `Write`.
3. Use the new revision after success. If `bDslOmitted` is true, keep the
   matching canonical text. Read the affected scope again and inspect
   `CompileBlueprint` diagnostics before PIE. For an unknown write outcome
   after a disconnect, read back before deciding whether to retry.

The legacy `bp_template.py` and `verify_bp.py` target the older Python toolsets.

### Edit one scope

Use [ue59_blueprint.py](../scripts/ue59_blueprint.py) for an exact replacement
in an existing graph. In an active managed task, run the following commands
with the same instance, task, object path and scope. Use a fresh local file
outside source control. It contains project DSL. Inspect it before editing.

```sh
python scripts/ue59_blueprint.py --instance NAME --task-id TASK --asset /Game/BP/MyActor.MyActor --scope EventGraph read --out before.json
python scripts/ue59_blueprint.py --instance NAME --task-id TASK --asset /Game/BP/MyActor.MyActor --scope EventGraph edit --snapshot before.json --old probe_v1 --new probe_v2
```

The script checks the current revision and text, requires one unique match,
and passes the original revision to the editor. A later human edit can still
race the request. On a conflict, read a fresh snapshot and re-evaluate the
change. On a disconnect, assume an edit may have landed. Never replay blindly.
If the editor normalizes the replacement, inspect the canonical result.

`edit=verified` means the revision and exact predicted DSL matched after
compilation. Check `compile`, `diagnostics`, `warnings` and `entryFallbacks`
for compiler warnings or rebuilt entries. If an edit was acknowledged before
a later error, it can remain in memory. No automatic save, rollback or PIE
is performed. Saving affects the entire asset. Check for other unsaved work
first. Never use `ReloadAsset` on shared unsaved work to verify persistence.

## Repeat the checks

Use the registered instance and a new output path to preserve past baselines.

```sh
python scripts/snapshot_toolsets.py --instance NAME --out live-inventory.json
python scripts/refresh_schemas.py --strict --live --instance NAME
```

For URL-based diagnostics from PowerShell use
`./scripts/refresh_schemas.ps1 -Live -McpUrl $url -PythonExe $python`.
Omitting `-PythonExe` retains the legacy PowerShell checker.

The offline check compares the legacy documentation sources. The live check
selects the table below when the server advertises plural schema discovery.
Use `--toolset EditorToolset.EditorAppToolset` to narrow the check. Missing
plugins limit coverage. Check the comparison count before reporting success.

## Selected live input schemas

The table lists top-level parameter names observed through schema discovery.
Use the live schema for required fields, defaults and nested types. The
strict live check compares these rows within the selected toolsets.

| Qualified tool | Parameters |
|---|---|
| `BlueprintToolsets.BlueprintDslToolset.Docs` | |
| `BlueprintToolsets.BlueprintDslToolset.Read` | assetPath, scope, bIncludePositions |
| `BlueprintToolsets.BlueprintDslToolset.Edit` | assetPath, edits, revision, scope |
| `BlueprintToolsets.BlueprintDslToolset.Write` | assetPath, dsl, scope |
| `BlueprintToolsets.BlueprintDslToolset.Schema` | assetPath, nodeType |
| `BlueprintToolsets.BlueprintDslToolset.FindNodeReferences` | assetPath, query |
| `BlueprintToolsets.BlueprintDslToolset.Diff` | oldAssetPath, newAssetPath |
| `BlueprintToolsets.BlueprintToolset.Create` | folderPath, assetName, assetType |
| `BlueprintToolsets.BlueprintToolset.ListGraphs` | blueprint |
| `BlueprintToolsets.BlueprintToolset.GetGraph` | blueprint, graphName |
| `BlueprintToolsets.BlueprintToolset.CompileBlueprint` | blueprint, bWarningsAsErrors |
| `EditorToolset.EditorAppToolset.GetSelectedActors` | |
| `EditorToolset.EditorAppToolset.GetSelectedAssets` | |
| `EditorToolset.EditorAppToolset.SelectActors` | actors, bSelectSelectionParents |
| `EditorToolset.ActorToolset.SetLabel` | actor, label |
| `EditorToolset.ActorToolset.GetCanonicalActorState` | actor |
| `EditorToolset.ActorToolset.SetActorTransform` | actor, translation, rotation, scale, bWorldSpace |
| `EditorToolset.UndoHistoryToolset.GetRecentTransactions` | count, offset |
| `EditorToolset.UndoHistoryToolset.GetTransactionDetails` | transactionId, maxObjects |
| `EditorToolset.UndoHistoryToolset.GetTransactionRecencyIndex` | transactionId |
| `EditorToolset.UndoHistoryToolset.SearchTransactions` | query, count, offset |
| `EditorToolset.EditorAppToolset.IsPIERunning` | |
| `EditorToolset.EditorAppToolset.StartPIE` | options |
| `EditorToolset.EditorAppToolset.StopPIE` | |
| `EditorToolset.EditorAppToolset.ExitEditor` | bDiscardUnsavedChanges |
| `EditorToolset.AssetToolset.FindAssets` | filter |
| `EditorToolset.AssetToolset.Exists` | path |
| `EditorToolset.AssetToolset.GetAssetTags` | assetPath |
| `EditorToolset.AssetToolset.GetAssetClass` | assetPath |
| `EditorToolset.AssetToolset.GetReferencers` | assetPath |
| `EditorToolset.AssetToolset.GetDependencies` | assetPath |
| `EditorToolset.AssetToolset.IsDirty` | assetPath |
| `EditorToolset.TextureToolset.ImportFile` | folderPath, assetName, sourceFile, bReplaceExisting, bSave |
| `EditorToolset.TextureToolset.GetSize` | texture |
| `EditorToolset.AssetToolset.SaveAsset` | assetPath |
| `EditorToolset.AssetToolset.ReloadAsset` | assetPath |
| `EditorToolset.LevelToolset.GetCurrentLevel` | |
| `EditorToolset.LevelToolset.FindActors` | filter |
| `EditorToolset.LevelToolset.AddToSceneFromAsset` | assetPath, name, xform, parent, bSnapToGround, bAllowSingletonDuplicate |
| `EditorToolset.LevelToolset.RemoveFromScene` | actor |
| `editor_toolset.toolsets.python_scripting.PythonScriptingTools.read_me` | |
| `editor_toolset.toolsets.python_scripting.PythonScriptingTools.get_symbol` | name |
| `editor_toolset.toolsets.python_scripting.PythonScriptingTools.execute_python` | script |
| `ToolsetRegistry.AgentSkillToolset.ListSkills` | |
| `ToolsetRegistry.AgentSkillToolset.GetSkills` | skillPaths |
| `AutomationTestToolset.AutomationTestToolset.DiscoverTests` | bForceRediscover |
| `AutomationTestToolset.AutomationTestToolset.ListTests` | nameFilter, tagFilter, limit |
| `AutomationTestToolset.AutomationTestToolset.RunTests` | testNames |
| `AutomationTestToolset.AutomationTestToolset.GetTestStatus` | |
| `AutomationTestToolset.AutomationTestToolset.GetTestResults` | |
| `IKRigEditor.IKRigToolset.CreateIKRig` | inPackagePath, inAssetName |
| `IKRigEditor.IKRigToolset.GetSkeletalMesh` | iKRig |
| `IKRigEditor.IKRigToolset.SetSkeletalMesh` | iKRig, skeletalMesh |
| `IKRigEditor.IKRigToolset.SetRetargetRoot` | iKRig, rootBoneName |
| `IKRigEditor.IKRigToolset.GetRetargetRoot` | iKRig |
| `IKRigEditor.IKRigToolset.GetNumSolvers` | iKRig |
| `IKRigEditor.IKRigToolset.GetSolverTypes` | iKRig |
| `IKRigEditor.IKRigToolset.AddSolver` | iKRig, inIKRigSolverType |
| `IKRigEditor.IKRigToolset.GetSolverEnabled` | iKRig, solverIndex |
| `IKRigEditor.IKRigToolset.GetStartBone` | iKRig, solverIndex |
| `IKRigEditor.IKRigToolset.SetStartBone` | iKRig, rootBoneName, solverIndex |
| `IKRigEditor.IKRigToolset.GetEndBone` | iKRig, solverIndex |
| `IKRigEditor.IKRigToolset.AddNewGoal` | iKRig, goalName, boneName |
| `IKRigEditor.IKRigToolset.GetBoneForGoal` | iKRig, goalName |
| `IKRigEditor.IKRigToolset.ConnectGoalToSolver` | iKRig, goalName, solverIndex |
| `IKRigEditor.IKRigToolset.IsGoalConnectedToSolver` | iKRig, goalName, solverIndex |
| `IKRigEditor.IKRigToolset.AddRetargetChain` | iKRig, chainName, startBoneName, endBoneName, goalName |
| `IKRigEditor.IKRigToolset.GetRetargetChains` | iKRig |
| `IKRigEditor.IKRigToolset.ValidateIKRig` | iKRig, skeletalMesh |
| `IKRigEditor.IKRetargetEvaluationToolset.SolveIKRig` | iKRig, inputPose, goals, skeletalMesh, componentToWorld |
| `EditorToolset.SkeletalMeshToolset.GetBoneNames` | mesh |
| `EditorToolset.SkeletalMeshToolset.GetBoneParent` | mesh, boneName |
| `NiagaraToolsets.NiagaraToolset_System.CreateNiagaraSystem` | assetName, assetPath, templateSystem |
| `NiagaraToolsets.NiagaraToolset_System.AddUserVariables` | system, variablesToAdd |
| `NiagaraToolsets.NiagaraToolset_System.GetUserVariables` | system |
| `NiagaraToolsets.NiagaraToolset_System.GetSystemCompileState` | system |
| `NiagaraToolsets.NiagaraToolset_System.GetSystemSummary` | system |
| `NiagaraToolsets.NiagaraToolset_Component.GetVariable` | component, var |
| `NiagaraToolsets.NiagaraToolset_Component.SetVariable` | component, variable |
| `NiagaraToolsets.NiagaraToolset_Component.GetUserVariables` | component |
| `EditorToolset.ActorToolset.GetComponents` | actor, componentType, bIncludeEditorOnly |
