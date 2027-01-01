# 07.74 · UG 后台建模兼容性检查

先检查运行环境，再决定是否提交。V2 服务使用独立的 Python 3.12，UG 运行 Python Journal 时使用自己的解释器。安装外部 Python 不会升级 UG。不要替换 UG 的 DLL、修改系统 PATH 或往 UG 目录安装 Python 包。

## 给本机 Agent 的只读检查提示词

```text
只做 UG 环境检查，不打开 UG、不提交模型、不改系统设置。
调用 nxak2_adapt 的 dev_discover_nx，参数 {"shape":"flange"}。分别列出每个安装的 build 和 requested_runtime 中的 external_python、embedded_python、python_module_state、managed_state、channel、supported_shapes、reason 和 next_action。
如果已选定安装，可以用 nxak2_api 的 dev_environment 核对该安装的 box_runtime。
请区分静态候选和实机验证。多个安装无法区分、版本冲突或文件异常时停止并说明原因。没有 requested_runtime 时先核对是否加载 07.74 第三轮。不要发送本机路径和许可信息。
```

无 MCP 时，从解压根目录运行以下命令。将示例路径改成本机目标安装根目录。

```powershell
py -3.12 -I -B v2/runtime774.py --root "D:\Program Files\Siemens\NX1872" --shape cylinder
```

## 后台如何选路

独立服务 nxak2_background 的 nx_background_submit 默认使用 engine=auto。安装器显示的 box_runtime.channel 仅针对长方体。按实际形状查询 requested_runtime.channel，提交时自动复查。安装器在受限环境中只为独立后台服务配置提交、状态、结果三个工具，并按实际候选限定 shape 选项。

| 本机条件 | 自动处理 |
|---|---|
| 检出 Python 3.7 及更高的 3.x | 默认 Python，仍须核对 NXOpen、配方和许可 |
| Python 3.6 | 优先匹配 C#，Python 可作为十二种形状（下方十一种加 arc_extrude）的候选 |
| Python 3.5 | 优先匹配 C#，Python 仅支持四种基础形状 |
| 更早的解释器 | 仅考虑同一安装中匹配的 C# 组件 |
| 多个版本 DLL、路径不安全、缺少运行器 | 停止，检查目标安装 |
| 已识别的运行器缺 Python DLL 或 NXOpen.pyd | 托管组件匹配时可走 C#，否则停止 |

基础形状为长方体 box、球体 sphere、圆柱 cylinder 和圆锥或圆台 cone。supported_shapes 中的星号只表示运行环境层不限制形状。版本化 DLL、NXOpen.pyd 及托管程序集提供静态证据，无法证明许可可用或旧版 UG 支持 C# Journal。若无法读取运行器版本，Agent 应停止并核对安装，不能把 python_unverified 当作验证成功。

C# 另支持以下七种组合零件。尺寸单位均为毫米，预检与提交使用相同的 shape 和 params。

| shape | params 示例 |
|---|---|
| tube 圆管 | `{"od":40,"id":24,"h":30}` |
| flange 均布孔法兰 | `{"od":80,"id":30,"h":10,"pcd":60,"hole_d":8,"count":4}` |
| shaft 沿 +X 的阶梯轴 | `{"segments":[{"d":20,"l":10},{"d":12,"l":20}]}` |
| plate 带孔板 | `{"l":80,"w":50,"h":8,"holes":[[15,20,6],[60,25,8]]}` |
| extrude 凹轮廓带孔拉伸 | `{"vertices":[[0,0],[50,0],[50,20],[30,20],[30,40],[0,40]],"distance":10,"holes":[[10,10,6]]}` |
| revolve 凸轮廓旋转 | `{"vertices":[[1,1],[4,1],[4,6],[1,6]],"axis_start":[0,0],"axis_end":[0,1],"angle":360}` |
| array_plate 阵列孔板 | `{"l":100,"w":60,"h":20,"rows":1,"cols":2,"pitch_x":76,"pitch_y":0,"hole_d":8,"chamfer":1,"corner_r":5}` |

C# 保存后重开，检查单实体、包围盒和体积。对孔及轴段另核对圆柱面位置和尺寸。

## NX 12.0.2.9 排障

旧版报错 `No module named contextvars` 时，不用替换 python36.dll 或向 UG 注入第三方模块。使用本轮独立目录生成的配置，新开会话核对 dev_discover_nx 支持 shape。若使用 WorkBuddy 原生插件，可调用 nxak2-api 的 dev_environment 检查 box_runtime，确认插件已升级。official_mcp.available 只描述官方服务，与本项目后台服务分开判断。

本轮以 Python 3.6.5 嵌入版（python36.dll 文件版本 3.6.5150.1013）验证几何模块加载、基础形状与八种组合配方的模拟调用。NX 12 的 NXOpen 与许可仍需实机核对。首次验证请用下方长方体，不要直接提交生产件。

提交后短暂等待启动回执。worker_exited_before_start 表示后台进程在确认前退出。若诊断为 journal_contextvars_missing，核对实际加载的 Journal 版本。若为 managed_compile_error，检查该版本的托管接口。诊断仅匹配部分运行器输出，不回传原始日志。只有 python_candidate=true 时才可显式选择 engine=python，失败后禁止自动切换重试。

任务停在 queued 超过 15 秒且未见启动标记时，状态返回 worker_start_unconfirmed。检查外部 Python 启动权限和任务目录。此提示不能证明任务已停止，不应手动重跑 worker 或重复提交。

## 授权后的验证

只在获准新建隔离零件后提交一次。长方体示例参数为 `{"shape":"box","length":20,"width":12,"height":5}`。显式测试 C# 时，先确认形状在 csharp_shapes 中，再将 `"engine":"csharp"` 加入同一次提交。其他形状使用 params 对象。

保留 task_id，用同一服务查询 nx_background_status 和 nx_background_result。成功时核对 channel、artifact_integrity 和相对路径。C# 还需 reopened=true 和实测体积，示例预期为 1200 mm³。若请求失败、超时或状态不明，保留记录并停止，不能自动换通道重提。旧任务可能没有 channel 字段。

本轮范围仅限独立后台建模。前台实时桥、图纸 Journal、检查与编辑等操作有各自要求。复杂零件不能自动改成基础形状。
