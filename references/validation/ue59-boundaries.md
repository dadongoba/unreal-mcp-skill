# UE 5.9.0 能力边界实测 / Capability audit

2026-12-28，Windows，CL 61469031。独立无 C++ 模块工程，启用 AllToolsets、原生 Epic MCP。默认使用 NullRHI，第三轮 Niagara 另测 D3D12 离屏模式。测试生成的资产仅在临时工程中。以下结论限定在这个构建、插件组合和测试对象上。

## 如何读结果

[逐工具核验表](ue59-audit-cl61469031.csv) 按完整工具名索引。用完整名称区分同名接口，例如两个 PCG 工具集都提供 `CreateGraph`，其创建后是否自动保存的声明不同。

| 级别 | 达标条件 | 本轮证据 |
|---|---|---|
| L0 发现 | 编辑器列出接口，尚未核对声明 | 120 组，共 2,357 个完整名称、2,161 个短名称 |
| L1 接口 | 逐组和逐工具返回的完整名称、输入输出定义和访问模式一致，单项只读提示符合访问模式 | 2,357 项通过。只证明声明一致，不能保证具体参数取值有效 |
| L2 执行 | 在绑定的编辑器中实际调用并核对返回类型 | 只读批次 56 项中 55 项通过，覆盖 32 组。另有 1 项返回 null |
| L3 持久化 | 创建或修改样本后保存，重载或重启后核对具体属性 | 6 个跨进程样本和 2 个同进程重载样本，范围见下表 |
| L4 运行与恢复 | 有运行时行为证据，实测一个失败条件，退出后复核恢复 | Actor 蓝图 BeginPlay、Niagara 参数隔离和 CPU 粒子采样、失败条件及临时对象清理 |

CSV 的 `level` 只统计自动扫描，2,302 行止于 L1，55 行达到 L2。手工设计的写入和运行验证单独按工作流记录。某个工作流通过不代表参与的所有接口在任意参数下达到同一级别。

访问声明为 read 970、write 1,297、execute 90。665 个工具没有声明输出结构。表内 `!` 表示必填，`signature_sha256` 覆盖嵌套输入与输出，包含描述文本，摘要变化后仍要核对实际差异。逐工具响应多出 `readOnlyHint`，不能直接比较两个响应的完整 JSON。

## 只读风险 / MVVM

**以下三个工具声明为 read，首次查询没有 MVVM View 的控件蓝图时会使包进入未保存状态。** 避免将它们用于无人值守的只读盘点。需要查控件树时优先使用 `UMGEditor.WidgetBlueprintEditorSubsystem.GetWidgets`。资产上的未保存内容属于用户，不能为了消除标记自动保存或重载。

| MVVMToolset.MVVMToolset 方法 | 隔离样本实测 |
|---|---|
| `ListWidgetViewModels` | 两份新建控件蓝图首次调用均返回空数组，IsDirty 从 false 变为 true。保存后再次查询保持 false |
| `ListWidgetViewBindings` | 空数组，IsDirty 变为 true。仅在一次性样本上丢弃改动并重载后重测，结果相同 |
| `ListWidgetViewEventBindings` | 与上一项独立验证，重载前后均可复现 |
| `GetWidgetViewConfig` | 在另一份没有 View 的新蓝图上返回 No MVVM View，随后 IsDirty 为 false。该错误不能解释为已经有空配置 |

每份样本先创建、编译、保存，检查 IsDirty 为 false，再调用 GetWidgets 并确认仍为 false。引擎源文件 `MVVMToolset.cpp` 中，前三个方法使用的 GetWidgetView 会调用 RequestView。CSV 的 `caution` 列单独标出实测风险。没有标记的接口仍可能存在其他副作用。

## 工作流实测

| 领域 | 结果与证据 | 尚未覆盖 |
|---|---|---|
| UMG | L3。CreateWidgetBlueprint 创建 UserWidget，CreateAndAddWidget 添加 VerticalBox 根和 TextBlock 子项。编译诊断为空，重启后 GetWidgets 的数量、类、父子关系与原始结果完全相同 | 实际像素、输入、布局适配和数据绑定 |
| PCG | L3。PCGToolset.PCGToolset.CreateGraph 与 AddNode 创建名为 ScopePoints 的 Create Points 节点。跨进程 GetGraphStructure 完整结果相同 | 连线、执行及生成点坐标 |
| GAS | L3。CreateGameplayAbility 使用 GameplayAbility 父类。编译诊断为空，重启后 ListGraphs 仍有 Gameplay Ability Graph | 授予、激活、冷却和网络复制 |
| Material | L3。CreateMaterial 与 AddExpression 写入 MaterialExpressionConstant，重启后 GetExpressions 保留同一表达式路径 | 材质输出连线、渲染及着色器耗时 |
| Sequencer | L3。CreateLevelSequence 与 SetPlaybackRange 写入起始 7 和结束 71。保存并 ReloadAsset 后两个帧号相同 | 轨道、求值、出片及编辑器焦点 |
| IK Rig | L3。首轮空资产同进程重载后为 0 个求解器、空链表。第二轮[绑定骨架与左臂求解](ue59-ik-niagara.md)跨进程复现，161 根骨骼，左手移动 11.112 cm，根骨和右手无位置漂移 | 动画片段、多目标、跨骨架重定向与运行时表现 |
| Niagara | L3。[新建系统与组件覆盖](ue59-ik-niagara.md)验证四个默认值跨进程保留，编译状态 UpToDate。L4。[PIE 参数隔离与采样](ue59-niagara-pie.md)验证临时覆盖、重新播放恢复、无效参数与离屏 CPU 粒子位置计数 | 实例覆盖跨进程持久化、GPU 粒子、渲染观感及性能 |
| Actor Blueprint + PIE | L4，限[该样本](ue59-blueprint.md)。重启后放置测试蓝图，StartPIE 后确认运行，新增日志包含该实例唯一名称和 verified_final。GetCurrentLevel 在 PIE 期间明确拒绝，StopPIE 后恢复。移除测试实例后 145 条对象路径与起点完全一致 | 多人联机、帧渲染、用户业务玩法 |

前四个样本在新编辑器进程中重查，读前读后 IsDirty 都是 false。PCG 保存后曾因编辑器 slow task 拒绝下一次 Exists。等待后只重试被拒绝的读取，未重放已成功的创建或保存。SaveAsset 返回 null 时仍需检查包、脏标记和重载结果。

## 如何使用只读样本

- 55 次类型匹配中有 14 次空数组。空结果说明本次调用可执行，不足以验证非空对象的内容。无活动序列时 GetCurrentLevelSequence 返回 null，本次保留在 L1。
- 最终扫描列出 141 个 UMG 控件类、两个 PCG 接口各 212 个节点类型、26 个 MetaSound 接口和 200 个统计分组。对象数随工程状态变化。第二次扫描中两个列表的长度发生变化，名称和结构摘要都保持一致。
- 性能工具返回进程内存和帧计时字段。NullRHI 下不能据此判断 GPU 实际负荷。IsLiveCodingReady 返回 false 只证明可查询状态。Control Rig 的两个参考键、动画蓝图 DSL 文档及空布料统计不证明能制作绑定、编辑完整动画图或执行布料仿真。
- 原生 MCP、编辑器 Python 和自定义 C++ 分开评估。外部 Actor 的 [Python 只读反查](../project-development.md#query-saved-package-references-through-editor-python) 有单独实测，本扫描不执行 Python 工具、命令行或 C++ 编译。当前构建的关卡蓝图读写、渲染、打包和网络复制仍待专项验证，旧构建结论不能直接套用。

## 版本对照

CL 60738873 的 [旧清单](../ue59_baseline.json) 来自命令行注册表，CL 61469031 的 [新清单](ue59-cl61469031.json) 来自活编辑器。按完整名称比较，共有 102 组，18 组仅新清单存在，4 组仅旧清单存在。共有 1,843 个同名工具，514 个仅见于新清单，29 个仅见于旧清单。环境与采集方式不同，不能将这 29 项直接判定为删除。

优先查找这些迁移候选，再用 describe_tools 核实参数。ConsoleToolset 下的工具可从 Engine.ConsoleSubsystem 或 Engine.LogSubsystem 查起，WidgetAnimationToolset 的功能可从 UMGEditor.WidgetBlueprintEditorSubsystem 查起，旧版图 DSL 可从 BlueprintToolsets.BlueprintDslToolset 查起。不要通过短名称自动重放旧调用。

## 复跑

在空闲的隔离编辑器中用 CLI 开始并持有同一任务。输出使用新的 CSV 路径。省略 `--probe` 时只做发现和声明对照。不会自动创建或修改上述样本。

```sh
python scripts/ue59_boundaries.py --instance main --task-id TASK --out audit.csv --probe --baseline references/ue59_baseline.json
```

允许列表固定为 56 个完整名称。仅执行当前仍声明为 read、无需必填参数且通过双重核验的样本。检查编辑器进程身份和任务，PIE 启动后停止探测。输出不保留原始返回内容、项目路径或错误正文。退出码 0 表示扫描完成，仍要查看 null、空数组和实际覆盖数量。3 表示存在声明冲突、调用失败或结果类型不符。2 表示启动、连接、数据或文件错误。
