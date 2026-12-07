# Workflow examples

Use these examples to see how routing and verification change with the task.

## 1. Read-only question

**Request**: “UE 5.9 能读关卡蓝图吗？”
**Approach**: Consult the versioned capability evidence. Opening the editor and
reading the graph are distinct capabilities. A conceptual request needs no
connection, update check, or editor task.

## 2. Existing graph, small edit

**Request**: “把 BP_Door 的开门速度改成 2。”
**Approach**: Resolve the exact asset and property. If speed is already a
variable, change that value and verify the readback. If graph wiring must
change, inspect and edit the affected nodes, then compile and read them back.
Use PIE when the requested outcome is motion at the new speed.

## 3. Ambiguous target

**Request**: “让那个方块碰到玩家后下沉。”
**Approach**: Inspect the user's current selection or the relevant level actors.
When multiple targets remain plausible, ask which one. Confirm whether the
behavior belongs on this actor or on all instances of its Blueprint. Verify the
targeted actor in PIE.

## 4. Editor says the call timed out

**Request**: “刚才创建资源超时了，继续。”
**Approach**: Check the selected project's state at the intended asset path. If
the asset exists, inspect and continue from its current state. If verification
shows the operation did not take effect, retry only the missing step.

## 5. Template-based placement

**Request**: “放一个能在 PIE 里测试的交互门。”
**Approach**: Adapt the door template using live node and tool schemas. Read the
target ground height when placement is unspecified. Compile and read back the
graph, then verify the intended trigger and motion in PIE when available.

## 6. Editor is unavailable

**Request**: “检查整个项目的蓝图编译错误。”
**Approach**: Use the native batch workflow on the selected project and engine.
Report the commandlet exit code and diagnostics. Editor connection recovery is
relevant only if the requested result needs live state.
