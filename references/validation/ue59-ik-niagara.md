# UE 5.9 骨骼求解与 Niagara 参数隔离

后续[第三轮 PIE 实测](ue59-niagara-pie.md)已覆盖 Niagara 运行时参数隔离与 CPU 粒子模拟。下文保留第二轮的环境和验证范围。

2026-12-28，Windows，UE 5.9.0 CL 61469031，AllToolsets，原生 Epic MCP，NullRHI。两个独立编辑器进程先后打开同一临时工程。仅测试资产在 `/Game/BoundaryProbe14` 下。示例资产不随 Skill 分发。按[能力分级](ue59-boundaries.md)计为 L3，未在 PIE 中验证这两条流程。

## 复用只读 IK 检查

先绑定正确实例和任务，确认目标包已保存，PIE 已停止。使用当前 MCP 会话的 `ue_begin_task` 返回值替换 TASK。调用 `ue_ik_check`，或在使用同一状态目录的命令行执行以下示例。结束后释放任务。

```json
{
  "instance": "main",
  "task_id": "TASK",
  "package": "/Game/BoundaryProbe14/IK_Boundary",
  "goal": "HandGoal_L",
  "target_cm": [43.45479267854038, 12.96047368506667, 114.33408140993512],
  "anchors": ["root", "hand_r"],
  "tolerance_cm": 0.1
}
```

```sh
python scripts/ue59_ik_check.py --instance main --task-id TASK --package /Game/BoundaryProbe14/IK_Boundary --goal HandGoal_L --target-cm 43.45479 12.96047 114.33408 --anchor root --anchor hand_r
```

包名不带对象后缀。坐标为组件空间绝对位置，单位厘米。选择预计不动的锚点，最多 16 个，省略则不核对锚点。默认容差 0.1 cm。只检查平移，不评估关节角度、骨骼旋转、穿插或动画连续性。

1. 检查 PIE、包脏标记、ValidateIKRig、目标绑定和启用的求解器。本检查支持 1 至 64 个求解器。遇到脏包、状态未知、缺失骨骼或目标未连接时终止，不自动保存、重载或停止 PIE。
2. 调用 `IKRigEditor.IKRetargetEvaluationToolset.SolveIKRig` 三次。均使用 `inputPose={}` 和默认单位变换。先无目标，再传入单个组件空间目标，最后无目标复算。目标的 positionAlpha 为 1，rotationAlpha 为 0。每次求解前后检查编辑器状态。
3. 按 boneNames 对齐 worldSpacePoses，核对目标误差、锚点漂移与全部骨骼前后两次基线位置差。任一超差返回 `failed`。全部在容差内，但请求位移或实测位移不足以区分静止时返回 `inconclusive`。其余返回 `passed`。CLI 通过返回 0，失败或证据不足返回 3，参数、状态或调用错误返回 2。

| 重启后实测目标 | 手部位移 cm | 目标误差 cm | 结果 |
|---|---:|---:|---|
| 上述目标 | 11.111990 | < 0.001 | passed，root 与 hand_r 位置漂移均为 0 |
| [200, 200, 200] | 55.334557 | 222.411884 | failed，target_missed |
| 初始手部坐标 | 0 | 0 | inconclusive |

三次检查均覆盖 161 根骨骼，参考姿势复算最大位置差为 0。首次进程中直接向原生求解器传入不存在的目标时得到工具错误。随后无目标复算仍得到原手部位置。

## IK Rig 创建与持久化

使用 SKM_Biped_Template，先通过 GetBoneParent 确认 upperarm_l → lowerarm_l → hand_l。在新包 CreateIKRig 后 SetSkeletalMesh，将重定向根设为 pelvis。用 GetSolverTypes 发现 IKRigLimbSolver，AddSolver 后使用返回索引。在 hand_l 建立 HandGoal_L，SetStartBone 设为 upperarm_l，再 ConnectGoalToSolver。新增 LeftArm 链，起止骨为 upperarm_l 和 hand_l，引用同一目标。

本样本 GetEndBone 返回字符串 `None`。应同时检查目标绑定、求解器连接、链和实际位移。ValidateIKRig 通过，保存后脏标记为 false。重启后骨架路径、重定向根和 LeftArm 链一致，求解结果可复现。未测试跨骨架动画重定向。

## Niagara 系统默认值与组件覆盖

1. 读取 NS_Smoke_Plume 模板的三个用户变量。用 `NiagaraToolsets.NiagaraToolset_System.CreateNiagaraSystem` 在新路径创建 NS_Boundary，核对初始值与模板一致。
2. 在新系统上调用 AddUserVariables。保留原变量的 type 与 defaultValue 结构，只改浮点值。该构建中同名同类型变量可更新。User.Spawn Rate 从 10 改为 17.5，User.Sprite Size 从 100 改为 82。新增 User.BoundaryStrength 为 0.625，User.Smoke Color 保持原值。新增参数仅用于验证存储，未验证其参与粒子计算。
3. 等待编译结束，保存并重启。按名称比对全部四个默认值，结果一致。GetSystemCompileState 返回 UpToDate，bIsCompiling、bIsStale、bHasErrors、bHasWarnings 均为 false。模板的三个默认值未变，两个系统都没有未保存修改。
4. 首次进程中在临时关卡放置两个实例，分别按 NiagaraComponent 类型取得唯一组件。组件工具集 GetVariable 使用 `var={name,type}`。SetVariable 使用 `variable={name,type,value}`，其中 value 复用系统默认值的结构，浮点数据在 `value.value` 内。只写第一个组件，再分别读取两组件和系统。

| User.Spawn Rate | 组件 A | 组件 B | 新系统 | 原模板 |
|---|---:|---:|---:|---:|
| 覆盖前 | 17.5 | 17.5 | 17.5 | 10 |
| 覆盖后 | 6.25 | 17.5 | 17.5 | 10 |

移除两个临时 Actor 后，145 条已加载 Actor 路径与起点一致。未保存关卡，未检查组件覆盖跨进程保留、粒子数量或画面效果。接口参数见[实机声明表](../ue59-schemas.md#selected-live-input-schemas)。
