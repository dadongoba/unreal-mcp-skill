# unreal-mcp-skill

[English](README.md) · **简体中文**

**v3.22.0 支持同一份 Skill 按实例切换 UE 5.8 和 5.9。** 连接检查和任务绑定会返回 `route`，包括版本来源、构建号、适配规则和建议文档。新工具 `ue_inspect` 对 11 项常用查询自动选择接口，写入仍使用当前编辑器确认过的原生参数。详见[自动版本识别与使用示例](references/version-routing.md)。

> 一个面向不同 AI 客户端的 **标准 Agent Skill 与 MCP 运行时**，采用三层接入模型：知识层、活编辑器 MCP 层、原生批处理 CLI 层。真机验证版本为 UE 5.8.3/5.8.4 与 UE 5.9.0；UE 5.7 目前只有适配器的协议测试覆盖，在真机采集完成前其能力结论全部保持 `[UNV]`。

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

## 这是什么

UE 5.9 使用前可查阅[能力边界与实测记录](references/validation/ue59-boundaries.md)和[逐工具核验表](references/validation/ue59-audit-cl61469031.csv)。已核对 2,357 个接口的声明。部分标为只读的 MVVM 查询会使控件蓝图出现未保存改动，详见实测记录。

已保存的 IK Rig 可在停止 PIE 后用 `ue_ik_check` 只读检查目标误差、锚点漂移和参考姿势的重复性。以下示例使用临时测试资产，实际使用时换成当前任务、资产、目标和骨名。坐标单位为厘米，采用组件空间。详见 [IK 求解和 Niagara 实例隔离实测](references/validation/ue59-ik-niagara.md)。

```sh
python scripts/ue59_ik_check.py --instance main --task-id TASK --package /Game/BoundaryProbe14/IK_Boundary --goal HandGoal_L --target-cm 43.45479 12.96047 114.33408 --anchor root --anchor hand_r
```

已进入 PIE 时，可用 [ue_niagara_pie](references/validation/ue59-niagara-pie.md) 读取运行时 NiagaraActor 的浮点参数、组件路径和激活状态。它会执行固定的编辑器 Python 查询。小型特效可追加 `--sample-positions` 采样一帧粒子位置数量。

```sh
python scripts/ue59_niagara_pie.py --instance main --task-id TASK --package /Game/BoundaryProbe14/NS_Boundary --variable "User.Spawn Rate"
```

一个可移植的知识包与 Python 运行时，通过 Epic 的 **ModelContextProtocol** 工具集操作 UE（实际工具集取决于引擎版本和启用的插件）。不同客户端可以使用 MCP、原生 Skills 或命令行接入：

- **蓝图 DSL 工作流** —— 创建蓝图、变量、函数、跨蓝图调用、编译、PIE 验证；一套类 Scheme 的 DSL（`write_graph_dsl`），含 27 条实战验证过的语法法则
- **场景 / 物理 / 碰撞** —— 组件选取规则、触发器模式、运行时物理激活
- **材质 / UMG / Niagara / Sequencer / PCG / ControlRig / 骨骼网格** —— 每个领域都有验证过的流程
- **一键连接（One-Click Connect）** —— `ue_connect.py` 自动诊断编辑器/端口/插件状态并帮你启动 UE（对新手友好）
- **踩坑法则库** —— 从真实故障复盘提炼出的通用与分领域法则：调色板名与工具 id 的命名空间差异、Cast 节点命名陷阱、中文语言环境的显示名本地化、幽灵端口占用……
- **离线节点字典 + 检索工具** —— 1665 个节点的字典 + PIE 验证过的补充节点，秒级检索

证据标签区分实测记录（`[VERIFIED <日期> UE<版本>-<语言>]`）、文档记载（`[DOC]`）和待验证结论（`[UNVERIFIED]`）。具体验证方法见对应证据。

## 三层接入 —— 按任务选层

按任务选层，三者互补而非互相替代：

| 层 | 入口 | 适用场景 |
|---|---|---|
| 知识层 | `ue_knowledge_read` / `launch.py knowledge read` | 读取规则与参考文档，无需编辑器 |
| 活编辑器层 | 连接到运行中编辑器的 MCP `ue_*` 工具 | 创作并验证图表、场景、资产 |
| 批处理 CLI 层 | `UnrealEditor-Cmd.exe`（无头，启动即退出） | 批量编译/校验/烘焙，跨大量资产的脚本任务 |

批处理层就是 UE 自带的命令行 —— `CompileAllBlueprints`、`DataValidation`、commandlet、`-run=pythonscript`，已在 5.8.4 测试床上端到端验证。它**不占用**编辑器实例。会写入项目状态的任务使用 `scripts/ue_batch.py`，详见[UE 原生 CLI 批处理](references/ue-cli-batch.md)的项目互斥与日志说明。

## 可选的项目开发工具

[项目开发与验证](references/project-development.md)提供资产索引、项目 Toolset 示例、PIE 验证、UBT/BuildGraph/Gauntlet 调用，以及带读回的 Remote Control 调参。

## 快速开始

`install --source .` 安装当前检出的源码。已发布的便携包见 [GitHub Releases](https://github.com/dadongoba/unreal-mcp-skill/releases)。自动更新检查以已发布的 Release 为准。若 `master` 上已有更新版本而便携包尚未发布，可通过源码安装。安装后用 `doctor` 查看当前版本和可用的源码提交号。

1. **安装共享运行时**，在可信的仓库目录执行：
   ~~~text
   python scripts/unreal_mcp.py install --source .
   python scripts/unreal_mcp.py config
   python scripts/unreal_mcp.py doctor
   ~~~
   将生成的配置按客户端要求接入 MCP。支持 Skills 的客户端再安装小型入口：
   `python scripts/unreal_mcp.py adapter --skill-dir <客户端技能目录>/unreal-mcp`。
   详见[通用运行时与接入标准](references/universal-runtime.md)。
2. **准备一个 UE5.8+ 项目**，其 `.uproject` 需启用以下插件（技能可在你同意后自动添加）：
   `ModelContextProtocol` · `ToolsetRegistry` · `EditorToolset` · `PythonScriptPlugin` · `AllToolsets`
3. **注册目标编辑器**，需要 Python 3.10+，运行库仅使用标准库：
   ~~~text
   python scripts/ue_connect.py register --instance main --project <PROJECT.uproject> --engine <UE_ROOT> --port 8011
   python scripts/ue_connect.py launch --instance main
   python scripts/ue_connect.py wait --instance main
   ~~~
   多个编辑器使用[多实例连接](references/multi-instance.md)。受管写操作必须先绑定任务；旧版直接写调用需要迁移。

## UE 5.9 人机协作与源文件监听

开启 `ue_asset_watch` 后，指定文件的新建、内容变化和删除会记录在本机。使用
`ue_begin_task` 并设置 `track_changes=true`，即可同时读取编辑器操作、文件变化和
`asset_review` 资产检查结果。连续导出会合并检查。PIE 期间暂缓的检查会留到下一次协作任务。
监听默认持续 15 分钟，关闭所属 MCP 会话也会停止。监听不会自动导入或保存资产。

命令行示例（从 Skill 目录运行，按项目替换路径）

```text
python scripts/ue_asset_watch.py --instance main run --file SourceArt/T_Wall.png /Game/Art/T_Wall --seconds 900
python scripts/ue_asset_watch.py --instance main report
python scripts/ue_asset_review.py --instance main --task-id TASK
```

第一条命令持续运行并输出事件，第二条可在另一终端查询。第三条在已绑定的任务中批量核对来源和导入版本，请将 `TASK` 换成当前任务 ID。也可以重复传入 `--file 源文件 /Game/资产路径` 检查指定资产。详见[监听与交接](references/asset-watch.md)、[编辑器操作记录](references/editor-changes.md)和[导入检查](references/asset-refresh.md)。

## UE 5.9 资产影响检查

批量检查时，源文件有变化的资产会附带直接引用它的资产包总数和最多 5 个示例。修改共享纹理前，可以在已绑定的任务中调用 `ue_asset_impact`，或者运行下列命令。

```text
python scripts/ue_asset_impact.py --instance main --task-id TASK --package /Game/Art/T_Wall --depth 2 --limit 24
```

`direct_dependencies` 列出目标依赖的资源，`affected` 列出引用目标的资产及其最短路径。默认查询资产注册表，遇到标准 `__ExternalActors__` 包时会额外核对已保存的关卡描述，无需打开地图。

只想知道哪些对象直接使用了资产，可设 `--depth 1`。外部 Actor 匹配成功后，查看 `affected[].saved_actor` 中的地图、对象路径、标签、GUID 和类路径。同名对象可能来自不同关卡。

遇到 `external_actor_referencers_unavailable` 或 `external_actor_registry_unavailable`，可使用 MCP 参数 `external_registry=true`，或在命令行添加 `--external-registry`。例如，追查天空球网格的两级引用可运行

```sh
python scripts/ue_asset_impact.py --instance main --task-id TASK --package /Engine/EngineSky/SM_SkySphere --depth 2 --external-registry
```

该选项默认关闭。开启后，仅对已核实且普通资产接口无法识别的外部 Actor 包，使用 UE 编辑器 Python 运行固定的只读查询。结果以 `registry_source` 标明来源。Python 工具不可用、注册表仍在加载或未返回有效数据时，结果保留为 `partial`。续查时请保持此选项一致。

要检查未保存的场景修改，可在上面的命令后追加 `--scene selection` 检查选中的 Actor，或用 `--scene loaded --actor-limit 24` 优先检查选中对象，再检查其他已加载对象。MCP 对应参数为 `scene` 和 `actor_limit`。

大场景可以用 `scene_pages` 一次汇总 1–8 批，默认 1 批。例如，下列命令最多检查 192 个已加载的 Actor。

```sh
python scripts/ue_asset_impact.py --instance main --task-id TASK --package /Game/Art/T_Wall --scene loaded --actor-limit 64 --scene-pages 3
```

- `scene.pages` 列出每批进度。每个命中的 Actor 只计一次，按本次返回的证据分为直接引用 `direct_actors` 和仅间接关联 `indirect_only_actors`。
- 如果 `scene.next_cursor` 有值，保存本次命中与错误，把它原样作为 `scene_cursor` 传入同一任务的下一次查询，命令行使用 `--scene-cursor TOKEN`。中间结果为 `partial`，命令行退出码为 3。最后核对 `scene.inspected_total`、`scene.total` 和 `scene.status`。
- 遇到 `stale_cursor`、`scene_changed`、`registry_changed` 或 `level_changed` 时，等编辑结束，丢弃旧结果并从头检查。没有记录到撤销历史的改动可能无法识别。

`scene.matches` 中的 `direct` 表示对象类或组件等属性直接指向目标包，`via_registry` 表示经注册表推导的间接关系。请分别核对 `registry_status`、`scene.status` 和已检查数量。出现 `partial` 时查看截断标记和错误。未加载的场景、动态引用和部分继承属性可能遗漏。详见[实时引用检查](references/project-development.md#live-asset-impact)。

## 自动选择与更新上游插件

- ue_setup_project 识别目标 UE 版本，从已接入上游的稳定 GitHub Releases 自动选择、下载、安装或更新匹配包。
- 使用时检查，每 24 小时刷新目录，也可强制刷新；未来同一上游发布符合约定的 5.6 或更早版本包时可自动发现，不将尚无安装包的版本宣称为已支持。
- 校验 SHA256、包内来源记录和引擎二进制 BuildId，保留项目备份和独立端口；不覆盖本地修改，不关闭编辑器。
- ue_plugin_status 只检查不安装；全新仓库或接口需适配。详见[插件安装与更新](references/plugin-setup.md)。

## 后端与更新发现

- 新增 ue_capabilities，根据实际工具 Schema 识别 Epic、Avatar，或显式使用原生 MCP 调用。详见[兼容范围与验证证据](references/backends.md)。
- ue_status 自动检查原仓库的稳定 Release，多个客户端共享 24 小时缓存；ue_check_update 可立即刷新或离线读取。
- 网络失败明确返回“未知”；只有旧源码 Release、没有可升级安装包时，返回“尚未发布便携包”。
- 检查不会安装更新；更新仍受活动任务保护，支持回滚，并提示已有客户端重连。详见[更新发现机制](references/update-discovery.md)。

## 版本化能力知识（5.7 / 5.8 / 5.9）

已记录的 UE 5.8.4 测试环境有 52 个工具集，UE 5.9.0 测试环境有 106 个。这些数量对应具体构建和已启用的插件。目标编辑器的能力以实时发现为准。

能力结论是按版本限定的，不会跨版本继承。每个引擎大版本一份基线：`ue583_baseline.json`（5.8.3）、`ue59_baseline.json`（5.9.0）、`ue57_baseline.json`（5.7 占位，全部 `[UNV]`）。`[ABS]`（确认不存在）结论只对采集它的具体 build + 工具集集合有效；超过一个小版本即降为 `[STALE]`。

- **UE 5.9** 新增了若干工具集，推翻了 5.8 的多条“不可能”结论（控制台命令、文件 I/O、源码控制、性能分析、MetaSound、Gameplay Ability 创作），并全量重命名了工具集命名空间。承诺某项能力前，务必先读对应版本的复查结论，见[能力边界](references/capability_boundaries.md) §6.3–§6.5。
- **版本隔离策略**：在数据/运行层隔离（每 major 一份基线、每进程独立实例与端口、每版本独立测试工程、后端按实时 schema 选择），但共享同一个 skill 包和同一套 CLI 层。不要为每个版本拆出一份包。见同文档 §8。
- 5.7 使用第三方后端，不是 Epic 原生 MCP。它的能力文件只是占位，真机采集完成前不要把 5.8/5.9 的 `[V]`/`[ABS]` 结论继承过去。

## 共享运行层

- 提供标准 MCP stdio 和带认证的本机 HTTP 接口，核心不依赖特定 AI 软件。
- 任务归属各自 MCP 会话；不支持 Skills 的客户端也可检索、读取正式知识。
- 核心统一安装，客户端仅保留小型入口；提供诊断和版本检查。
- 安装校验文件清单与摘要，任务中禁止切换版本，可回退上一包。
- 社区经验经过候选、复现、审核和发布，再进入各客户端使用的知识库。

- 按实例和项目协调写入，校验监听进程身份，分别建立会话。
- 支持 JSON/SSE，区分工具错误；写入结果未知时不盲目重放。
- 本地经验队列、脱敏检查，以及用户明确启用后的原仓库投稿。
- 为命令行宿主提供可恢复的[任务结束包装器](references/experience-contribution.md)。
- 本机状态放在 ~/.unreal-mcp，与技能安装目录分离。

投稿工作流需要先合入 master，并由仓库所有者开启 Actions 创建 PR 的权限。
默认只在本机保存；每位用户自行选择是否启用公开上传。
详见[投稿设置与隐私说明](references/experience-contribution.md)。

验证范围：模拟 HTTP/SSE、本地状态回归、官方 SDK 互通，
[Windows UE 5.8.3 真实双编辑器测试](references/validation/ue583-dual-editor-20261019.md)：
无渲染模式下的路由、蓝图保存与读回、PIE 行为已验证；此外在 UE 5.8.4 与 UE 5.9.0 上做了真机能力边界与 GUI 复测（见[能力边界](references/capability_boundaries.md) §6.1–§6.7）。渲染、地图持久化和公开入库链路不在此次通过范围内。


桥接服务可先于 UE 启动；开始编辑任务前，需要注册目标实例并启动 UE。
修改 MCP 配置或切换运行版本后，重新连接客户端。工具发现时机由具体宿主决定。

## ⚠️ 已知限制：请使用英文版编辑器界面

已记录的 UE 5.8 和 UE 5.9 编辑器验证使用 **英文（EN）界面**。
通过 MCP 驱动编辑器时，**不要**把编辑器切成中文（或其他本地化界面）：

- 节点的 `type_id` 是按调色板/注册表名称匹配的。在本地化编辑器里，部分类别会被改名（例如 Cast 类别 `Utilities|Casting|` 在中文编辑器里显示为 `工具|Casting|`），导致按 id 创建节点静默失败。
- 验证标签记录实际测试的构建版本和编辑器语言。应用到其他构建或语言前，请检查对应版本的证据。

**如果你的编辑器是中文**：通过 `Edit → Editor Preferences → Region & Language → Editor Language = English` 切换，然后重启编辑器。注意控制台命令 `culture = en` **无效** —— 它不会影响蓝图节点的显示名（详见 `references/ue_conventions.md` 第 10 节）。

## 平台支持

| | Windows | macOS |
|---|---|---|
| 启动编辑器 | `UnrealEditor.exe` | `.app` 内部二进制 —— 见 `references/platform-macos.md` |
| 辅助脚本 | PowerShell 版（`.ps1`） | Python 版（`.py`，仅用标准库） |
| MCP 层 | 完全一致（端口 8000，HTTP JSON-RPC） | 完全一致 |

## 仓库结构

```
SKILL.md                     # 任务路由、执行和验证流程 —— 从这里开始读
references/
  core-workflows.md          # 编写法则、分领域索引与验证级别
  toolset-authoring.md       # 新建和扩展 Unreal Toolset
  project-agent-skill-authoring.md # 编写注册在 Unreal 内的 Skill
  capabilities/*.md          # 11 个分领域能力文档（设计规则 + 工具参数）
  capability_boundaries.md   # 按版本的可做性地图 + §6 复测 + §8 隔离策略
  ue-cli-batch.md            # 第三层：无头原生 CLI / commandlet
  ue583_baseline.json        # UE 5.8.3 工具集/工具清单
  ue59_baseline.json         # UE 5.9.0 registry 清单
  ue57_baseline.json         # UE 5.7 占位，全部结论 [UNV]
  dsl_syntax.md              # DSL 语法 R1-R27 及验证过的示例
  node_types.md              # 节点 type_id 参考（命名空间法则）
  ue_conventions.md          # 设计期知识（组件/碰撞/UI/中文语言环境）
  node_dict_extras.json      # 主字典中缺失、但经 PIE 验证的节点
  node_dictionary_merged.json# 1665 个节点的引擎字典（可检索，不建议通读）
  platform-macos.md          # macOS 环境对应说明
  few_shots.md               # 任务分流与验证示例
  history/                   # 测试成果 + 一个真实故障案例复盘
  templates/                 # 17 个验证过的工作流模板（要改着用，别照抄）
scripts/
  ue_connect.py              # 一键连通性（check/launch/wait/all）
  mcp_call.py / .ps1         # MCP HTTP 调用器（参数走文件，免去转义地狱）
  search_node_dict.py / .ps1 # 离线节点/引脚检索
  refresh_schemas.py / .ps1  # schema 漂移守卫（离线交叉校验 + --live）
  bp_template.py, verify_bp.py, import_asset.ps1 ...
```

## 语言

技能内容以英文为主，同时保留中文触发词（该技能诞生于中英混合的工作流——中文用户可以直接说「连不上」「帮我打开项目」这类原生说法）。欢迎使用任意一种语言贡献。

## 贡献

提交已诊断并验证的经验时，请遵循[经验贡献流程](references/experience-contribution.md)。[核心工作流](references/core-workflows.md#self-maintenance-protocol)说明了验证经验在知识库中的组织方式。

## 许可

[MIT](LICENSE) —— 覆盖知识库、脚本与模板。Unreal Engine 是 Epic Games, Inc. 的商标；本项目与 Epic Games 无隶属关系，也未获其背书。
