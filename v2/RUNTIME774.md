# 07.74 · UG 后台建模兼容性检查

先检查运行环境，再决定是否提交。V2 服务使用独立的 Python 3.12，UG 运行 Python Journal 时使用自己的解释器。安装外部 Python 不会升级 UG。不要替换 UG 的 DLL、修改系统 PATH 或往 UG 目录安装 Python 包。

## 给本机 Agent 的只读检查提示词

```text
只做 UG 环境检查，不打开 UG、不提交模型、不改系统设置。
调用 nxak2_adapt 的 dev_discover_nx，参数 {"shape":"flange"}。分别列出每个安装的 build 和 requested_runtime 中的 external_python、embedded_python、python_module_state、managed_state、channel、supported_shapes、reason 和 next_action。
如果已选定安装，可以用 nxak2_api 的 dev_environment 核对该安装的 box_runtime。
请区分静态候选和实机验证。多个安装无法区分、版本冲突或文件异常时停止并说明原因。没有 requested_runtime 时先核对是否加载 07.74 第六轮。不要发送本机路径和许可信息。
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
| Python 3.6 | 优先匹配 C#，Python 可作为十二种形状（四种基础形状、七种组合零件及 arc_extrude）的候选 |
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

## C# 复杂零件与原生特征

第六轮 C# 覆盖后台入口的 23 种配方名称。除上面的 11 种外，还有以下 12 种。此数量只表示当前代码可处理这些配方。每台电脑仍需核对组件、许可及目标版本的实际行为。所有组合步骤按顺序操作一个结果实体。已有零件只按已验证的任务号和摘要选择，不能传入脚本或文件路径。

| shape | 用法与边界 |
|---|---|
| vpulley | 双槽 V 带轮，参数 `{"outer_d":80,"bore":20,"grooves":2,"angle":40,"depth":4,"pitch":12,"margin":3}`。 |
| keyed_pulley | 带键槽七槽轮，参数 `{"pitch_d":140,"bore":42,"grooves":7,"angle":34,"hub_d":90,"hub_w":150,"key_w":12,"key_h":4.3,"light_holes":6,"light_r":53,"light_d":8}`。不需减重孔时一起省略三个 light_ 字段。 |
| arc_extrude | 弓形拉伸，参数 `{"center":[-4,8],"radius":20,"start_deg":-30,"end_deg":200,"closure":"chord","distance":6,"offset":2,"reverse":true}`。扇形使用 sector。角度差必须大于 0 且小于 360 度。 |
| compound | [组合示例](examples/compound-parts.json) 支持以 box、cylinder、cone、sphere 建实体，或以 extrude、revolve 起步。后续可求和、求差、求交、钻孔、矩形和环形孔阵列、按直边范围倒角或倒圆。 |
| parametric | [变量示例](examples/parametric-parts.json) 在宿主机计算变量、派生值与约束，再生成组合零件。修改变量后另建一件。 |
| native_hub | 轮毂参数 `{"od":60,"plate":8,"hub":30,"rise":15,"bore":12}`，总高关联底板厚度与凸台高度。 |
| native_shaft | 阶梯轴参数 `{"d1":50,"d2":35,"d3":22,"l1":10,"l2":20,"l3":15,"bore":8,"recess":16,"depth":5}`，保留分段长度、孔和沉孔尺寸。 |
| native_sketch | 原生 XY 矩形草图和关联拉伸，参数 `{"length":30,"width":22,"height":8}`。结果须有 fully_constrained=true、degrees_of_freedom=0。 |
| native_pattern | 用表达式定位两排三列孔，参数 `{"length":120,"width":64,"height":10,"pitch":40,"margin":12,"d":8}`。核对 holes_verified=6。 |
| native_nodes | 使用上一行的六个参数。特征树保留阵列和镜像，检查 pattern_verified、mirror_verified 均为 true 及 holes_verified=6。 |
| native_bearing | 原生参数化轴承座，参数 `{"length":120,"width":60,"foot":12,"span":64,"web":32,"boss":54,"bore":32,"bolt":10}`。总高由 foot 和 span 驱动，轴向长度由 web 加 10 mm 得到。 |
| native_edit | 只修改隔离副本，限同一任务目录内的上述六类原生特征件。保留原件和历史任务。 |

compound 和 parametric 需要独立计算的 expected_mm3，限 2 至 32 个步骤、最多 32 个孔。展开后的 C# 数字参数串最多 24000 字符。多实体分离、无效切削、孔的贯穿状态不符或边选择不唯一时停止。原生轮毂与阶梯轴的 C# 通道在保存重开后临时改变一项长度，检查实体重建，撤销并复核。仅当结果含 edit_verified=true 和 expressions 时，才能报告该项改参验证成功。不得据此推断支持任意已有零件编辑。

## 修改已验证零件的副本

先用同一后台连接器读取源任务的结果。只接受 completed 且 artifact_integrity=matched 的任务。以下示例把草图宽度从 22 mm 调到 18 mm。尖括号内两项必须替换为实际返回值。

```json
{
  "shape": "native_edit",
  "params": {
    "source_task_id": "<源任务 task_id>",
    "source_sha256": "<源任务 artifact_sha256>",
    "kind": "native_sketch",
    "base": {"length": 30, "width": 22, "height": 8},
    "changes": {"width": 18}
  }
}
```

base 必须与源件实际输入一致。若源件也是编辑副本，合并上次的 base 和 changes 取得当前尺寸。只能修改输入的数值尺寸，不能改派生公式。离线预检不核对源文件。正式提交时重新检查任务、摘要和模型。结果为新任务，示例预期 4320 mm³。使用 C# 时核对 edit_verified=true，source_sha256 与源摘要相同，edited_sha256 与新 artifact_sha256 一致且不同于源摘要。若校验失败，保留记录并停止。本轮不能按路径修改任意外部 PRT 或装配件。

## 安装后出现配方缺失

查看 requested_runtime 中的 unavailable_journals。若返回文件名，表示检测到缺失、空文件或异常链接。检查的是本项目的 C# 脚本，不会修改 UG 安装目录。请从已核对摘要的同版本完整压缩包重新解压到新目录，再重建配置。若只有部分脚本可用，csharp_shapes 和 csharp_limits.native_edit.kinds 会排除受影响的配方。缺少运行器或托管组件时先读 reason 和 next_action，列表为空不能单独证明安装正常。

## Agent 自动检查顺序

1. 用实际 shape 调用 dev_discover_nx。核对目标 build、routing_state、architecture_state、python_shapes、csharp_shapes 与 csharp_limits。遇到 conflict 或 blocked 时停下并读 next_action。unverified 表示证据不完整，需核对安装。static_candidate 只代表静态检查通过。
2. 使用 nxak_check_model 校验具体配方。csharp_recipe_supported 只表示参数可以编码。若自动通道为 C# 且该值为 false，停止。切勿为绕开失败而替换 DLL 或更改系统设置。
3. 确认选定版本、许可和新建零件范围后，用 engine=auto 提交一次。记录 task_id，核对最终 channel、体积、文件摘要和重开信息。版本或架构冲突时先检查对应安装的运行器、Python DLL 和 NXOpen.pyd，保留原有配置。

## NX 12.0.2.9 排障

旧版报错 `No module named contextvars` 时，不用替换 python36.dll 或向 UG 注入第三方模块。使用本轮独立目录生成的配置，新开会话核对 dev_discover_nx 支持 shape。若使用 WorkBuddy 原生插件，可调用 nxak2-api 的 dev_environment 检查 box_runtime，确认插件已升级。official_mcp.available 只描述官方服务，与本项目后台服务分开判断。

本轮以 Python 3.6.5 嵌入版（python36.dll 文件版本 3.6.5150.1013）验证几何模块加载、基础形状与八种组合配方的模拟调用。NX 12 的 NXOpen 与许可仍需实机核对。首次验证请用下方长方体，不要直接提交生产件。

提交后短暂等待启动回执。worker_exited_before_start 表示后台进程在确认前退出。若诊断为 journal_contextvars_missing，核对实际加载的 Journal 版本。若为 managed_compile_error，检查该版本的托管接口。诊断仅匹配部分运行器输出，不回传原始日志。只有 python_candidate=true 时才可显式选择 engine=python，失败后禁止自动切换重试。

任务停在 queued 超过 15 秒且未见启动标记时，状态返回 worker_start_unconfirmed。检查外部 Python 启动权限和任务目录。此提示不能证明任务已停止，不应手动重跑 worker 或重复提交。

## 授权后的验证

只在获准新建隔离零件后提交一次。长方体示例参数为 `{"shape":"box","length":20,"width":12,"height":5}`。显式测试 C# 时，先确认形状在 csharp_shapes 中，再将 `"engine":"csharp"` 加入同一次提交。其他形状使用 params 对象。

保留 task_id，用同一服务查询 nx_background_status 和 nx_background_result。成功时核对 channel、artifact_integrity 和相对路径。C# 还需 reopened=true 和实测体积，示例预期为 1200 mm³。若有 failed_operation，它是孔阵列展开后从 1 开始的操作编号。若请求失败、超时或状态不明，保留记录并停止，不能自动换通道重提。旧任务可能没有 channel 字段。

本轮范围仅限独立后台建模。前台实时桥、图纸 Journal、检查与编辑等操作有各自要求。复杂零件不能自动改成基础形状。
