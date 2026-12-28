# UE 5.8 / 5.9 自动版本识别

同一个 Skill 可同时管理不同版本的编辑器。切换的是当前任务的接口、参数和参考资料。不会升级工程、改写 .uproject、安装插件或替换编辑器。不要按端口号、目录名、MCP 协议版本或上一次任务选择引擎版本。

## 连接与切换

1. 为每个工程[注册独立实例](multi-instance.md)。用 `ue_capabilities` 检查实例，用 `ue_begin_task` 绑定任务。两者都返回 `route`。
2. 查看 engine_version、changelist、source 和 versions。路由优先读取监听端口的编辑器可执行文件对应的 Engine/Build/Build.version，再核对注册的引擎根和工程的 EngineAssociation。自定义 GUID 不当作版本号。
3. 在当前会话内使用该任务的 task_id。将它传给 `ue_knowledge_search`，搜索会优先返回所选版本的参考资料，并排除另一版的专用清单和部分专用文档。共用资料仍需看版本标记。不传 task_id 时保留通用搜索。
4. 查询优先使用 `ue_inspect`。它先读取当前后端和目标工具集的声明，再用匹配的完整工具名和参数调用。结果中的 tool 是实际选择的接口，result 保留原始 MCP 返回。检查具体值，空结果只能说明调用成功。
5. 修改使用当前版本的原生 `ue_call` 或对应专用工具。不会自动转换写操作或失败后改用另一个实例重放。使用 `ue_finish_task` 释放任务。重启编辑器或更新运行时后重新绑定。

| route.status | 依据与处理 |
|---|---|
| detected | 已从实际编辑器路径读到 5.8 或 5.9 构建。adapter 分别为 ue58 或 ue59，仅在 Epic Toolsets 后端启用 |
| provisional | 只有注册引擎或工程的数字版本可用。用实时声明核对，不作为实机版本证明 |
| conflict | 主要版本或次版本不一致。自动查询和 5.9 专用助手停用。核对所选进程与注册信息，不自动改工程 |
| unknown | 未取得可信数字版本。检查引擎根和 Build.version |
| unsupported | 其他版本不套用这两套规则。按实时接口单独确认 |

`description_method` 取决于编辑器实际公布的参数。支持 describe_toolsets 时请求 toolset_names 与 include_schemas，否则使用已声明的 describe_toolset 和 toolset_name。接口形式不作为引擎版本证据。inspection_available 只表示可以尝试查询。缺插件、缺方法、参数不兼容或访问声明与读取冲突时终止该次自动调用。

## 同一命令，两个实例

以下名称代表已注册的实例，任务 ID 每次都要更新。一个实例的任务不能用来操作另一个实例。

```sh
python scripts/ue_connect.py check --instance game58
python scripts/ue_connect.py begin --instance game58 --task-id task58-a
python scripts/ue_connect.py begin --instance game59 --task-id task59-a
python scripts/ue_connect.py inspect --instance game58 --task-id task58-a --operation current_level
python scripts/ue_connect.py inspect --instance game59 --task-id task59-a --operation current_level
python scripts/ue_connect.py end --task-id task58-a
python scripts/ue_connect.py end --task-id task59-a
```

MCP 调用 `ue_inspect` 时使用当前会话真实的 task_id。蓝图、控件和 Actor 需要完整的对象路径。

```json
{"instance":"game59","task_id":"TASK","operation":"blueprint_graphs","target":"/Game/Test/BP_Test.BP_Test"}
```

| operation | target | UE 5.8 / UE 5.9 |
|---|---|---|
| current_level | 省略 | SceneTools.get_current_level / LevelToolset.GetCurrentLevel |
| pie_state、selected_actors、selected_assets | 省略 | 两版均查询 EditorAppToolset |
| asset_exists、asset_class、dependencies、referencers | 包路径，如 /Game/Test/M_Test | AssetTools / AssetToolset，按声明选择 path、asset_path 或 assetPath |
| blueprint_graphs | 蓝图对象路径 | BlueprintTools.list_graphs / BlueprintToolset.ListGraphs |
| widgets | 控件蓝图对象路径 | UMGToolSet.GetWidgets / WidgetBlueprintEditorSubsystem.GetWidgets |
| actor_transform | 当前世界内的 Actor 对象路径 | ActorTools.get_actor_transform / ActorToolset.GetActorTransform |

UE 5.8 使用[蓝图工作流](capabilities/blueprint.md)和[旧版参数参考](tool_schemas.md)。UE 5.9 使用[原生接口与蓝图修订流程](ue59-schemas.md)及[能力审计](validation/ue59-boundaries.md)。5.9 专用的资产检查、导入、撤销历史、IK 和 Niagara PIE 助手不会在 5.8 上直接执行。源文件监控仍可独立运行。

## 验证范围

- UE 5.9.0 CL 61469031，Windows、AllToolsets、NullRHI。能力检查与任务绑定一致。11 项查询均在隔离工程执行，包含非空蓝图图表、控件树与 Actor 变换。选中对象和部分依赖结果为空。
- UE 5.8.3 使用库内历史工具清单核对 11 个工具名。双端口 HTTP 测试使用模拟进程身份和模拟接口，交替调用 5.8、5.9、5.8，验证不同的参数名、知识搜索、跨实例拒绝和重启保护。本轮未连接 5.8 真机。
