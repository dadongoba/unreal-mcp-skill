# UE 5.9 Niagara 运行时参数与粒子模拟

2026-12-28，Windows，UE 5.9.0 CL 61469031，AllToolsets、原生 Epic MCP、编辑器 Python，临时工程。使用[第二轮创建的 NS_Boundary](ue59-ik-niagara.md)，一个 CPU 发射器 SmokePlume。在[能力边界表](ue59-boundaries.md)中，本例的运行时参数隔离和模拟采样达到 L4。没有评估 GPU 粒子、最终画面、性能、多人复制或打包。

## 如何核对运行时实例

编辑器组件在 PIE 期间仍能成功返回编辑器值。测试中 PIE 世界位于 `/Temp/UEDPIE_0_…`，实际组件位于 `/Memory/UEDPIE_0_…`。不要用编辑器路径加前缀猜测运行时路径。应在当前 PIE 世界枚举 NiagaraActor，再取得实际组件并核对系统对象路径。只在本次播放期间使用返回的组件引用。停止或重启后重新枚举。

新工具 `ue_niagara_pie` 使用固定的编辑器 Python 查询，适合允许 Python 的工程。绑定同一实例的任务后，在已运行的单个非专用服务器 PIE 世界调用。命令不会自行启停 PIE、写参数、保存资产或手动推进模拟。以下为 MCP 参数，资产只存在于测试工程。

```json
{
  "instance": "main",
  "task_id": "TASK",
  "package": "/Game/BoundaryProbe14/NS_Boundary",
  "variable": "User.Spawn Rate",
  "sample_positions": true
}
```

```sh
python scripts/ue59_niagara_pie.py --instance main --task-id TASK --package /Game/BoundaryProbe14/NS_Boundary --variable "User.Spawn Rate" --sample-positions
```

- 默认只读浮点变量、激活状态、世界、游戏时间和组件路径。只涵盖 NiagaraActor 及其子类上的 NiagaraComponent。挂在普通 Actor、角色或其他蓝图上的组件不在此次枚举范围。最多检查 512 个 NiagaraActor，最多返回 32 个匹配组件。
- 仅对小型系统启用位置采样。最多匹配两个组件。对活动组件建立临时 SimCache，调用 capture_niagara_sim_cache_immediate，保持 advance_simulation=False。读取单帧各发射器 Position 数组的长度，返回计数，不保存缓存。捕获与数组读取可能占用游戏线程时间和内存。计数代表成功读出的属性条目，不等于画面中可见的粒子数量。
- `observed` 表示请求的数据齐全。即使 active 为 false，也可能读到参数。`partial` 表示存在无效浮点值或请求采样却缺少有效帧/发射器计数。`no_match` 表示本次查询范围无匹配项。CLI 依次返回 0、3、3，调用错误返回 2。停止 PIE 或世界不唯一时拒绝检测。
- `value: null` 表示浮点读取无效。`positions: null` 表示未请求采样、未激活或没有可用帧。单个发射器计数为 0 表示其位置数组为空。用 sample_positions、active 和 status 一起判读。不同时间点的结果不能用数组下标配对，应核对世界和组件路径。

## 对照结果

### NullRHI 下的运行时隔离

放置两个组件。只把编辑器 A 的 User.Spawn Rate 从系统默认值 17.5 改为 6.25。通过 PIE 枚举取得 A 的实际组件引用，在隔离实验中用原生 NiagaraToolset_Component.SetVariable 临时改为 3.125。用 Python get_variable_float 和原生 GetVariable 交叉核对。新检查工具本身不执行这次写入。

| 阶段 | PIE A | PIE B | 编辑器 A | 编辑器 B |
|---|---:|---:|---:|---:|
| 首次播放 | 6.25 | 17.5 | 6.25 | 17.5 |
| 只覆盖 PIE A | 3.125 | 17.5 | 6.25 | 17.5 |
| 停止播放 | — | — | 6.25 | 17.5 |
| 再次播放 | 6.25 | 17.5 | 6.25 | 17.5 |

两次播放的组件均未激活。该构建 NiagaraComponent.cpp 在 FApp::CanEverRender() 为 false 时跳过激活。NullRHI 可以验证参数和隔离，不能据此确认粒子已经模拟。

### D3D12 离屏运行

同一工程以 `-RenderOffScreen` 启动，使用 D3D12，两个组件都激活。以下是同一轮中三个时间点的 SmokePlume 位置数组长度，未手动推进模拟。

| 游戏时间（秒） | A，生成率 6.25 | B，生成率 17.5 |
|---:|---:|---:|
| 1.392 | 6 | 18 |
| 2.058 | 10 | 30 |
| 2.725 | 15 | 42 |

另一次运行将 A 设为 0。A 始终处于激活状态，读到 `[0.0, true]`，不存在的 User.NotATestVar 返回 `[0.0, false]`。A 前两次位置计数为 0，第三次未取得有效单帧计数。B 同期依次为 38、50、61。缺失帧的原因未确定。以上数字是实测样本，不能作为固定帧数的回归阈值。

通过新 MCP 工具独立复查时，两个组件的位置计数分别为 48 和 120，缺失参数返回 partial。CLI 读到相同的两个有效参数。停止 PIE 后再次查询被拒绝。各轮均移除两个临时对象，复核 145 条已加载 Actor 路径与起点一致，系统默认值未改变，资产没有未保存修改。
