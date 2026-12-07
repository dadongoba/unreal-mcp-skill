# Unreal technical selection | 技术选型

Use this guide when a user describes the result without naming a technology,
asks what approaches exist, or asks whether to change the project's approach.
Follow an explicitly requested technology when it fits the requirements. Explain
a concrete incompatibility if one would prevent the requested result.

## Make a recommendation

1. Identify who uses the feature, where it runs (editor, game, or both), and
   what must work in the first version. If a project is available, inspect the
   closest existing asset, module, plugin settings, and test before proposing
   a new dependency. For a general design question, use stated assumptions.
2. Give a default route and its reason. Include a competing route when a real
   requirement would change the recommendation. Ask one plain-language question
   only if inspection leaves a consequential choice unresolved. For a clear
   implementation request, carry the selected route into execution.
3. Check implementation separately. Choose the actual path through live MCP,
   a project tool, source plus UBT, or a managed commandlet based on the engine
   build, enabled plugins, and discovered tools. A missing MCP authoring
   operation does not establish that Unreal lacks the feature. Refer to
   [version evidence](capability_boundaries.md#version-quick-reference) and
   [project workflows](project-development.md) when execution is needed.
4. Describe what the user will be able to do or see and the verification that
   demonstrates it. Distinguish planned checks from observed results. Keep the
   recommendation brief and lead with the user's outcome.

## UI and interaction surfaces | UI、界面、背包、手柄

Choose the surface, input handling, and data update strategy separately.

| Requirement | Start with | Change the route when |
|---|---|---|
| Game HUD, simple menu, or flat inventory | UMG Widget Blueprint with events for data updates | Extract logic into reusable Blueprint/C++ widgets or components when screens share behavior. |
| Gamepad menus with stacked screens, modal focus, back routing, or changing button prompts | UMG and the project's existing CommonUI stack. For a new integration, inspect viewport/client and input settings. | For one simple screen, existing UMG navigation may suffice. Add CommonUI when the routing requirements justify it. |
| Multiple views of shared dynamic data | UMG with the project's existing event or ViewModel pattern | Consider UMG Viewmodel when shared binding and ownership are the problem. Check plugin and version status before adopting it. Keep gameplay state in its owning system. |
| A scene terminal or floating label | UMG plus Widget Component | Choose World or Screen space based on occlusion and interaction. For a pressable world terminal, verify the input path as well as rendering. |
| An editor panel for artists | Editor Utility Widget for an internal Blueprint-driven panel | Use an Editor module with Slate for deeper editor integration, custom Details panels, or code-owned native controls. Slate can also implement a specialized game widget when UMG composition is insufficient. |

Minimum check: verify displayed data, required input and focus behavior, and
that closing the screen returns control to the expected place. For a visual
requirement, verify a representative resolution in a rendered session.

References: [UMG](https://dev.epicgames.com/documentation/en-us/unreal-engine/umg-ui-designer-quick-start-guide-for-unreal-engine),
[CommonUI](https://dev.epicgames.com/documentation/unreal-engine/common-ui-plugin-for-advanced-user-interfaces-in-unreal-engine),
[UMG Viewmodel](https://dev.epicgames.com/documentation/unreal-engine/umg-viewmodel-for-unreal-engine),
[Widget Components](https://dev.epicgames.com/documentation/unreal-engine/widget-components-in-unreal-engine),
[Editor Utility Widgets](https://dev.epicgames.com/documentation/unreal-engine/editor-utility-widgets-in-unreal-engine),
[Slate](https://dev.epicgames.com/documentation/unreal-engine/slate-overview-for-unreal-engine).

## Gameplay and interaction | 玩法、门、拾取、冲刺、联机

- Start with an Actor Blueprint and an event-driven interaction for a single
  object. Use a component for reusable state and behavior, and an interface
  when unrelated actor types need a common interaction contract. Prefer a
  project C++ base for shared typed APIs or native functionality that the
  implementation requires. Retain Blueprint configuration where useful.
- Reuse an existing Gameplay Ability System (GAS) for abilities that fit it.
  In a new prototype, a simple local sprint or cooldown can be a component.
  Evaluate GAS when abilities share effects, tags, attributes, cancellation,
  or prediction requirements. Establish state ownership and replication at
  design time for multiplayer interactions.
- Minimum check: perform the action twice, exercise cancellation or exit if
  applicable, and observe the final state. For multiplayer state, verify from
  server and clients, including late-join behavior when required. The sample
  [PIE door verification](project-development.md#source-build-and-pie-evidence)
  illustrates an interaction assertion.

Reference: [Gameplay Ability System](https://dev.epicgames.com/documentation/en-us/unreal-engine/understanding-the-unreal-engine-gameplay-ability-system).

## NPC behavior | NPC、敌人、守卫、巡逻、追击、寻路

Separate movement and perception from decision logic. Reuse the project's
navigation setup and existing AI framework. A few fixed states can live in a
small Blueprint state machine. Consider StateTree for named stages with
explicit transitions and Behavior Tree for priority-based task selection.
Either can coexist with navigation and perception.

Minimum check: patrol reaches a destination, the stimulus changes behavior,
losing the target exits pursuit, and navigation failure reaches an expected
fallback. Inspect actual AI state in PIE when available.

References: [StateTree](https://dev.epicgames.com/documentation/en-us/unreal-engine/overview-of-state-tree-in-unreal-engine),
[Behavior Tree](https://dev.epicgames.com/documentation/en-us/unreal-engine/behavior-tree-in-unreal-engine---overview).

## Animation and cinematics | 动画、跑步、翻越、过场、脚底贴地

- Use an Animation Blueprint for gameplay-driven pose selection and blending,
  and a Montage for a triggered action that needs playback or blend control.
- Use Sequencer when choreography or cameras follow an authored timeline.
  Consider Control Rig for custom bone controls, animation authoring in
  Sequencer, or procedural pose corrections in an Animation Blueprint.
- Reuse skeletons, slots, and the gameplay system that already owns action
  state. Test the intended entry/exit pose, blend, and interruption. For a
  cinematic, verify timeline playback and the return to gameplay when required.

References: [Animation Blueprints](https://dev.epicgames.com/documentation/en-us/unreal-engine/animation-blueprints-in-unreal-engine),
[Animation Montage](https://dev.epicgames.com/documentation/en-us/unreal-engine/animation-montage-in-unreal-engine),
[Sequencer](https://dev.epicgames.com/documentation/en-us/unreal-engine/how-to-animate-with-sequencer),
[Control Rig](https://dev.epicgames.com/documentation/en-us/unreal-engine/control-rig-in-animation-blueprints-in-unreal-engine).

## Scene generation | 场景生成、布置、路灯、植被、PCG

Use direct placement for a small art-directed result. Use a spline Blueprint
or reusable editor utility for a local repeated pattern. Consider PCG when
rules or generation inputs must be reused across regions or maps. Choose
editor generation for review and stable placement when it fits the project.
Choose runtime generation when the layout depends on runtime inputs and
verify the intended regeneration, cleanup, and performance.

Minimum check: regenerate on the same input to verify the intended result,
change one input to verify its effect, and inspect duplicates and placement.
Check persistence after reopen for saved output; check the packaged runtime
when the generation must happen in game.

Reference: [PCG Framework](https://dev.epicgames.com/documentation/en-us/unreal-engine/procedural-content-generation-framework-in-unreal-engine).

## Additional fields | 更多选型

- [Multiplayer and state ownership | 联机与状态归属](selection-network-state.md)
- [Saving and gameplay data | 存档与数据](selection-save-data.md)
- [Materials and rendering | 材质与渲染](selection-material-rendering.md)

## Decision examples

| Request | Evidence that changes the answer |
|---|---|
| “做个背包，手柄可以操作，还要能退回游戏。” | Reuse an existing CommonUI stack if present. For a small standalone menu, evaluate UMG navigation first. Verify focus on open, navigation, and input restoration on close. |
| “给角色加冲刺。” | Empty local prototype: component or existing movement Blueprint. Existing GAS project: use its ability conventions. Client prediction required: inspect the movement/ability prediction path before selecting implementation. |
| “守卫看到玩家后追，丢失后搜索再巡逻。” | Named stages suggest StateTree on a new project. Existing Behavior Tree and Blackboard conventions justify extending that tree. Keep pathfinding separate. |
| “做一段跑步后停下开门的过场。” | A one-off authored shot uses Sequencer. If the action must work at arbitrary locations during gameplay, use gameplay movement and Anim Blueprint/Montage, with Control Rig only as posing requires. |
| “沿路放灯，可改间距，多张图都能用。” | A single reusable spline pattern can start as a Blueprint. Choose PCG when multiple generation inputs, shared rules, or region regeneration are required. Verify repeat generation and saved placement. |
