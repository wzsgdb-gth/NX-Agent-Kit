# NX-Agent-Kit V2 · 独立核心实验版

[07.74 后台建模兼容性检查和 Agent 检测提示词](RUNTIME774.md)

本目录可以单独运行。V1 继续使用原有入口。V2 提供按需启用的文档、会话、检查、计算和建模准备服务，已接入 Windows 离线 CI，已在 NX 1872 和 2612 验证部分后台建模与文件操作。请用测试零件副本，勿用于生产。

[07.23 插件版本授权与资源限制](PLUGINS.md) · [07.54 V1 读取结果](CORE_UPGRADE.md#v1-读取结果) · [07.53 双版本适配](CORE_UPGRADE.md#双版本适配) · [07.52 工程图和 PDF](CORE_UPGRADE.md#工程图和-pdf) · [07.51 文件交换](CORE_UPGRADE.md#文件交换) · [07.50 单面开口抽壳](CORE_UPGRADE.md#单面开口抽壳) · [07.49 选边圆角](CORE_UPGRADE.md#选边圆角) · [07.48 圆柱尺寸编辑](CORE_UPGRADE.md#圆柱尺寸编辑) · [07.47 基准面与直接编辑](CORE_UPGRADE.md#基准面与直接编辑) · [07.46 颜色、视图和零件属性](CORE_UPGRADE.md#颜色视图和零件属性) · [07.45 文件、镜像和阵列](CORE_UPGRADE.md#文件镜像和阵列) · [07.44 多实体选择与合并](CORE_UPGRADE.md#多实体选择与合并) · [07.43 在线选体与编辑](CORE_UPGRADE.md#在线选体与编辑) · [07.42 统一运行入口](CORE_UPGRADE.md#workbuddy-统一运行入口) · [07.41 草图与文件会话](CORE_UPGRADE.md#workbuddy-草图与文件会话) · [07.40 WorkBuddy 在线查询](CORE_UPGRADE.md#workbuddy-在线只读查询) · [07.39 文件会话与 WorkBuddy](CORE_UPGRADE.md#文件会话和-workbuddy-试用) · [07.38 V1 兼容入口](CORE_UPGRADE.md#v1-正式版输入兼容入口) · [07.37 凹轮廓拉伸](BACKGROUND.md#凹轮廓拉伸) · [07.36 草图拉伸核验](CORE_UPGRADE.md#草图拉伸核验) · [07.35.1 文件操作复核](CORE_UPGRADE.md#文件任务升级) · [07.34 已保存零件检查](MEASURE.md#已保存零件检查) · [07.33 发布范围复核](CORE_UPGRADE.md#按发布范围核对工具) · [07.32 零件测量对照](MEASURE.md#两次独立测量) · [07.31 V1 清单复核](CORE_UPGRADE.md#v1-迁移前检查) · [07.30 后台执行器选择](MACHINE_PLAN.md#后台执行器选择) · [07.29 前后台历史几何复核](MODEL.md#前后台历史几何复核) · [07.28 预览核验并释放](MACHINE_PLAN.md#预览核验并释放) · [07.27 绑定预览桥构建](MACHINE_PLAN.md#绑定预览桥构建) · [07.26 只读核验并释放](MACHINE_PLAN.md#只读核验并释放) · [07.25 双目录实时桥](MACHINE_PLAN.md#双目录实时桥) · [07.24 多版本会话选择](MACHINE_PLAN.md#多版本会话选择) · [07.20 本机 Agent 入口](MACHINE_PLAN.md#一条命令准备任务) · [07.19 桥缓存恢复](MACHINE_PLAN.md#桥缓存恢复) · [07.18 实时桥诊断](MACHINE_PLAN.md#实时桥诊断) · [07.17 本机通道适配](MACHINE_PLAN.md) · [07.16 跨版本复核](CORE_BUNDLE.md#跨版本复核) · [07.15 独立核心包](CORE_BUNDLE.md) · [07.14 实体测量](MEASURE.md) · [07.13 兼容计算](PLANNERS.md) · [07.12 后台验收](BACKGROUND_READY.md) · [07.11 本机适配](MACHINE_PLAN.md) · [07.10 可选插件](PLUGINS.md) · [第一次使用](FIRST_RUN.md) · [试用包与校验](PACKAGING.md) · [验收记录](VALIDATION_REPORT.md)

## 07.59 首次安装与配置

在新的可写目录解压完整包，双击 Start-V2.cmd。选 2 安装后重新打开，选 7 检查后台环境并生成独立候选配置。
多套可用安装时按编号选择。可用 [命令行工具](PROFILE_CANDIDATE.md) 核对旧候选和生成修复副本。
[插件配置](PLUGINS.md#目录技能与工具依赖) 支持本地多文件 MCP、Skill 文本资源及工具依赖检查。
WorkBuddy 用户需要完整窗口工具时，请运行 [安装兼容依赖](START.md#workbuddy-可选依赖) 中的命令。
只在单独的测试配置中试用，保留原 V1 客户端。

## 07.55 本机选版与热插拔

在 v2 目录运行 `py -3.12 -I -S -B nx_capability_plan.py --require background` 检查候选安装。
按需重复 `--require`，可选 background、readonly、preview、api、official-mcp。
若同时匹配多个安装，请追加 `--version 1872` 或 `--root "安装目录"`。
未匹配时检查 missing 和 alternate_roots。显式选择不会自动切换到其他版本。
这一步仅核查本机文件和构建号，不启动 NX、不检查实际许可、不执行 next_argv。
使用官方 MCP 前需单独在 Designcenter 内启动服务。

[本机 MCP 多工具插件和单文件 Skill](PLUGINS.md) 使用独立插件库。
客户端需重新查询工具或技能目录，宿主无需重启。更新前重新核对摘要和授权。

## 核心框架升级

先查看 [独立安装与迁移验收](CORE_UPGRADE.md)、[收尾计划](CORE_PLAN.md)、[契约对照](CORE_CONTRACT.md)、[并排版本](CORE_VERSIONS.md) 和 [任务恢复](CORE_RECOVERY.md)。迁移以隔离候选为起点，原 V1 客户端继续保留。

## 选择入口

| 想做什么 | 从这里开始 |
|---|---|
| 首次安装或修复依赖 | 双击 [Start-V2.cmd](Start-V2.cmd)，参阅 [独立启动器](START.md) |
| 图形化诊断、生成配置及预览零件计划 | [桌面管理器](MANAGER.md)，双击 Start-V2.cmd 后选 6 |
| 只读查询、逐项确认、限定一批操作 | [前台执行配置](EXECUTION_MODES.md)，在隔离客户端中选择一种 |
| 一次确认后连续创建 1 至 12 个实体 | [预审批次、停止与撤销](AUTHORIZED.md) |
| 修复包装函数中的关键字绑定错误 | [本机 Python 证据与独立候选](BINDING_REPAIR.md) |
| 保持一段时间的只读连接 | [C# 常驻原型](resident/README.md)，需要本机编译 |
| 排查特定 NX 版本问题 | [保存诊断、反馈与回退](LOCAL_ADAPTERS.md) |
| 让 Agent 写自己的参数化零件模板 | [插件 SDK](PLUGIN_SDK.md)，从阶梯轴示例开始 |
| 在独立 NX 进程生成零件 | [单件参数表](BACKGROUND.md) 或 [串行批处理](BACKGROUND_BATCH.md) |
| 核查源码与依赖边界 | [源码溯源审查](PROVENANCE.md) |
| 验收本机 API、交互和后台结果 | [NX 1872 验收单](NX1872_ACCEPTANCE.md) |

没有 NX 也可以先预览。安装依赖后在管理器点击「一键预览四件套」查看[示例](examples/profile-parts.json)，或在 v2 目录运行 `.\.venv\Scripts\python.exe background_batch.py examples/profile-parts.json`。程序按顺序列出四孔板、梯形拉伸件、回转套筒和扇形拉伸件的参数与理论体积。预览不启动 NX，也不会生成零件文件。

### 技术架构

~~~mermaid
flowchart TD
    A["本机 Agent"] --> B["按需启动 V2 MCP 服务"]
    A --> C["可选资源管理"]
    C --> D["技能与知识库"]
    C --> E["独立第三方 MCP"]
    B --> F["本机 API 索引和诊断"]
    B --> G["只读 Journal"]
    B --> H["前台待确认任务"]
    B --> I["独立后台进程"]
    J["参数化插件模板"] --> H
    K["批处理计划"] --> I
    H --> L["在 NX 中人工确认"]
    O1["绑定进程的预审批次"] --> L
    A --> M["可选常驻只读原型"]
    G --> N["当前 NX 会话"]
    M --> N
    L --> N
    I --> O["独立零件和结果回执"]
~~~

### 核心服务清单

[逐项迁移清单](MIGRATION.md) 记录 126 个运行时声明和 7 个文档入口。serve.py 目前有 150 个工具，含 133 个与 V1 同名的入口及 17 个新入口。保留原有 runtime 配置时仍只加载 2 项。同名仅表示提供相应入口，参数、权限和执行方式可能不同。尤其是本地运动计算和受限脚本，均不能直接替代 V1 原有实现。

| serve.py 参数 | 工具数 | 用途 |
|---|---:|---|
| api --root 安装目录 | 5 | 环境、索引、检索、重载标识和同级成员 |
| runtime | 2 | 会话状态、工作零件统计 |
| session | 3 | 释放只读连接、请求撤销当前预览 |
| inspect | 7 | 集合探测、草图、几何体、特征、图纸和特征异常 |
| plan | 2 | 分拣推杆节拍、滚筒转速与轨迹 |
| model | 1 | 在本机准备待确认的测试长方体尺寸 |
| files | 8 | 新建、打开、保存和关闭测试件，查询任务回执 |
| sketch | 18 | XY 草稿、弓形和扇形、局部约束和尺寸、拉伸和旋转 |
| primitive | 4 | 长方体、圆柱、球、圆锥或圆台 |
| geometry | 3 | 实体测量、体积偏差、边索引 |
| edit | 5 | 布尔、合并、孔、倒角和圆角 |
| copy | 3 | 镜像、直线和圆周复制 |
| machining | 3 | 圆柱沉孔、锥形沉孔、螺旋线 |
| surface | 5 | 面和片体查询、抽壳、加厚、圆截面放样 |
| parameters | 3 | 读取特征表达式、修改数值常量 |
| display | 4 | 实体或面着色、标准视图和适合窗口 |
| exchange | 2 | 测试目录内的 STEP 导入导出 |
| drafting | 8 | 图纸、投影视图、视图读取和刷新、尺寸读取与实验性线性、半径和直径标注 |
| rotary | 3 | 阶梯轴、管件、简化 V 带轮毛坯 |
| analysis | 4 | 拓扑筛选、最小距离、边距和干涉分类 |
| drawings | 6 | 文字注释增删、粗糙度和标题文字、尺寸偏差比较 |
| reports | 2 | 当前图纸 PDF、二进制 STL 和 STEP 入口 |
| batch | 2 | 批量创建实体、查询本机任务历史 |
| adapt | 2 | 发现安装、检查当前会话的 Python 接口 |
| direct | 6 | 基准平面、平面修剪、移动面、删除实体和修补面 |
| motion | 5 | 仅本地开链正运动学计算，不操作 NX Motion |
| assembly | 5 | 装配树、工作部件字符串属性、运动集合检查 |
| background | 7 | 最多 29 种形状（按本机执行通道筛选）、状态、结果、拓扑检查、孔位对比、只读选择与副本倒角预览 |
| compat | 10 | 限量查询、凸轮廓建模、边处理和独立复制 |
| guide | 6 | 组合操作字段查询、曲面与接缝预检、本地调用示例、错误排查、隔离编译诊断、受限程序转建模计划 |
| scripts | 4 | 受限建模指令与任务回执 |
| gui --root 安装目录 | 3 | Windows 窗口统计、可选 UIA 统计和确认后取消打开对话框 |

## 本机方案与常驻原型

- [本机适配方案](LOCAL_ADAPTERS.md) 按安装和服务保存诊断、人工反馈和可回退的配置版本。启用前重查会话，不自动改写 NXOpen 调用。
- [常驻只读原型](resident/README.md) 需要在本机编译独立 C# 插件。仅在用户授权后开放 15 分钟的状态、零件统计和撤销入口，暂未通过 NX 1872 实机验收。默认 Journal 保持原有行为。

## 可选专业资料与外部工具

[扩展接入指南](EXTENSIONS.md)介绍独立的 extensions.py。默认不启动，接入后只公开搜索与分段阅读两个工具。按关键词查找 55 个 Skill、随附参考资料、165 条标准及手册题录、用户笔记和第三方 MCP 标签。指定单个后端后可另开参数查询与授权调用。上表仅统计 serve.py，不含该扩展。

## 模块与边界

| 模块 | 实现 | 当前范围 |
| --- | --- | --- |
| MCP 服务 | serve.py | 使用 Python MCP SDK 的 FastMCP，通过 stdio 启动 |
| 工具注册和路由 | serve.py | 32 个服务按需启动，每个进程只注册本组工具 |
| 本机通信 | channel.py | IPv4 回环、动态端口、单次连接、随机挑战、双向 HMAC、32 KiB 消息体上限 |
| NX 内部执行 | nxak2_journal.py | 只读桥查询工作零件和特征，普通任务使用 box_journal.py 或 task_journal.py，预审批次使用 authorized_journal.py |
| 文档检索 | catalog.py | 提取 .NET XML 成员标识和 HXX 类型线索，SQLite 事务重建 |

这是自建的 NX 连接层，依赖 MCP SDK 和西门子 NXOpen。没有移植 V1 的第三方桥接器，默认不加载第三方技能或知识库。后台实验仅执行固定类型的参数化建模，暂不支持通用无人值守建模、CAM、常驻写入或完整 V1 工具兼容。

## 准备与离线测试

Windows 用户可双击本目录的 [Start-V2.cmd](Start-V2.cmd)，按 [独立启动器说明](START.md) 安装、生成配置或运行测试。下面保留手动步骤。

在本目录打开 Windows PowerShell。外部 Python 与 NX 内置环境分开安装，切勿把外部依赖装进 NX。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试会启动真实 MCP 子进程和本机 TCP 连接。文档与 NX 会话均为模拟数据。测试日志中的零件统计不能当作实机结果。NX 内部十个文件仅做了 Python 3.7 语法检查，实际解释器和 NXOpen 绑定仍需核对。

V2 分支推送及面向 main 的拉取请求会运行独立的 Windows 离线测试。合入主线前请逐项填写 [NX 1872 实机验收单](NX1872_ACCEPTANCE.md)。只读窗口内可接收多个短连接。前台建模按任务确认，批量创建可整批确认。后台几何实验见 [后台建模](BACKGROUND.md)。

## P4 本机适配

在 v2 目录安装依赖后，先运行第一条命令。第二条演示指定安装目录并新建客户端配置。第三条需先按下节在 NX 测试件中播放 nxak2_journal.py，在会话窗口内执行。

~~~powershell
.\.venv\Scripts\python.exe adapt.py
.\.venv\Scripts\python.exe adapt.py --root "D:\Siemens\NX1872" --write nxak2.local.json
.\.venv\Scripts\python.exe adapt.py --root "D:\Siemens\NX1872" --live --enable sketch --write nxak2.sketch.local.json
~~~

扫描 UGII_BASE_DIR、UGII_ROOT_DIR 和 Program Files 下 Siemens 的 NX 开头目录。仅发现一套安装时可省略 --root，多套安装需指定。目录版本号仅供参考。配置文件包含绝对路径，请保存在本机，不要上传。--write 只新建文件。按客户端格式导入 mcpServers，默认仅添加 adapt、runtime 和有 XML 或 HXX 时的 api。每套安装单独建索引，首次检索前运行 dev_api_index。

--live 写配置前核对会话中 UGII_BASE_DIR 对应的安装标识。--enable 可重复选择 model、sketch、direct、assembly，要求匹配安装且部分关键成员存在。该检查无法确认全部方法签名、许可证或操作结果。verified_actions 保持为空。生成配置不会修改客户端设置、执行建模或改写本地源码。

### 检查旧配置并生成修复版

先选定 NX 安装目录和所需服务。以下命令按顺序展示只检查、另存修复版和再次复查。请把文件名与安装目录改成本机实际值。

~~~powershell
.\.venv\Scripts\python.exe adapt.py --root "D:\Siemens\NX1872" --check nxak2.local.json
.\.venv\Scripts\python.exe adapt.py --root "D:\Siemens\NX1872" --check nxak2.local.json --write nxak2.repaired.json
.\.venv\Scripts\python.exe adapt.py --root "D:\Siemens\NX1872" --check nxak2.repaired.json --verify
~~~

- 每次使用相同的 --guide、--background、--enable 等开关。未选中的 nxak2_ 条目会计入 extra_nxak2。使用 --enable 时仍需要匹配的活动 Journal 和工作部件。检查只支持不超过 1 MiB 的本地 mcpServers JSON 文件，拒绝重复键。
- --check 比较服务名、解释器、启动参数和额外字段，不执行旧配置中的命令。audit.status 为 match 表示所选 V2 条目一致，drift 表示存在差异。其他服务和顶层字段只统计数量。单独检查失败时退出码为 2。
- --check 与 --write 同时使用时，程序先按本次参数重新生成独立的 V2 配置，再逐个启动生成的服务并检查 MCP 握手与关键工具名称，每个服务超时设为 20 秒。全部通过才新建文件，并回读检查 output_check。旧文件、第三方服务和客户端设置不会被修改。新文件仅含本次生成的 V2 条目，不要用它覆盖混合配置。
- --verify 也能单独运行。它始终验证本次生成的服务，既不调用工具也不启动 NX。verification.ok 只证明服务能列出关键工具。仍需按下节执行实机检查。--write 单独使用时检查写入结果，不做启动测试。

### 修复混合配置并回退（P4 第三批）

仅用于自己管理的本地 UTF-8 JSON 文件，顶层需有 mcpServers 对象。关闭会自动保存配置的客户端，核对安装目录和服务选项。前两条命令分别预览和应用，第三条仅在需要撤回时运行。

~~~powershell
.\.venv\Scripts\python.exe adapt.py --root "D:\Siemens\NX1872" --repair ".\client.json"
.\.venv\Scripts\python.exe adapt.py --root "D:\Siemens\NX1872" --repair ".\client.json" --apply
.\.venv\Scripts\python.exe adapt.py --rollback ".\client.json" --backup-id "替换为上一步的 repair.backup_id"
~~~

- 预览列出 add、change 和未动条目数。--apply 重新计算差异。无变化时返回 unchanged。变更时仅用新生成的命令做 MCP 握手、列工具，通过后备份原文件并替换，再回读核对。成功返回 applied。未选择的服务、第三方配置与顶层设置保留，JSON 排版会改变。--check 仍会报告额外的 nxak2_ 条目。
- 选中条目含 env、disabled 等额外字段时拒绝修改。输入或输出超过 1 MiB、键重复、文件为符号链接或多重硬链接时也会拒绝。可改用 --check 配合 --write 另存独立配置。
- 备份在用户主目录下的 .nxak-v2/recovery，文件名就是 backup_id。备份包含原始明文配置，可能含密钥，请限制目录访问权限，勿上传。替换使用同目录临时文件，文件权限可能改变，尤其要检查 Windows 目录继承权限。
- 回读失败时尝试恢复原始字节。auto_restored 表示已恢复，recovery_required 表示需手动核对。回退会检查备份完整性、路径和修复后内容，文件已被编辑时拒绝覆盖。替换前会再次比较内容，但无法锁住其他写入程序。手动回退无需启动 NX 或选定安装目录。

### 按服务检查 API 差异（P4 第四批）

例如，旧版能拉伸，新版找不到创建拉伸的接口。先把要排查的安装作为 --root，能工作的安装作为 --compare-root。下面第一条离线比较两套文档。第二条检查目标安装的文档与活动 Python 会话，可同时加 --compare-root。

~~~powershell
.\.venv\Scripts\python.exe adapt.py --root "D:\Siemens\NX2312" --diagnose-api sketch --compare-root "D:\Siemens\NX1872"
.\.venv\Scripts\python.exe adapt.py --root "D:\Siemens\NX2312" --diagnose-api sketch --live
~~~

MCP 客户端可调用 nx_live_capabilities 并传入 `{"diagnose_role":"sketch"}`。可选 model、sketch、direct、assembly。省略参数时仍按原流程探测，不解析 XML 正文。跨安装比较仅在本地命令行提供，无需重建索引。诊断不写配置、不执行建模，也不会据此启用服务。

查看 api_diagnostics.members 中各成员的证据。

| 字段或结果 | 如何处理 |
|---|---|
| python 为 missing，dotnet_matches 大于零 | 核对 Python 绑定、所属对象和安装版本。不同类可能有同名成员 |
| python 为 unknown 或 unavailable | 前者表示成员探测未确认，检查授权和绑定。后者先排查 Journal 连接 |
| installation_mismatch 或 no_work_part | 先切换到目标安装或打开测试件，再探测 |
| delta 为 different_ids | 对照 target_only 和 reference_only，使用 dev_api_detail 核对完整限定名和重载 |
| same_ids 或 no_matches | 分别表示两边同名声明集合一致、两边均未命中。均不能证明 Python 兼容性 |
| inconclusive | 至少一侧没有 XML、没有可识别的成员或扫描不完整。先检查 target_xml 和 reference_xml |

扫描范围是 NXBIN/Managed 下 NXOpen 开头的 XML，只比较 NXOpen 命名空间下与关键成员末段同名的 .NET 方法和属性 ID。每组最多展示两条样例，每条截取前 180 个字符。文档覆盖范围不同也会产生差异。HXX 仅提供类型线索。Python 的 present 仅表示属性可见，调用签名和实际行为仍需在测试件验证。

### 多版本隔离与诊断

新配置把 --root 传给 runtime 和所选 NX 服务。V2 使用安装目录规范化路径的摘要核对只读会话与待确认任务。task_journal.py、preview_journal.py 和 box_journal.py 在执行前检查 NX 的 UGII_BASE_DIR。安装不匹配时拒绝执行，首次检查失败会保留请求。若在确认期间发生变化，停止执行并检查回执。目录标识不能区分同一安装下的两个会话，也不能检测原路径覆盖升级。请始终核对工作部件。

升级时整套替换 V2 文件、重启 MCP 进程并重新播放 Journal。旧版无标识会话不能接受绑定后的读取。为兼容手工配置，未指定 --root 的服务和既有未绑定任务仍按原规则运行。多版本电脑请重新生成配置并核查旧待办。adapt 的会话诊断允许检查不匹配的安装，用于报告差异。

dev_discover_nx 和 nx_live_capabilities 的 plan.findings 提供排查步骤。plan.roles 中 missing 表示成员未找到，unknown 表示未能确认。candidate 仅表示本次探测的关键成员可见。检测不会自动安装依赖、改写 NXOpen 调用或重试建模。

给本机 Agent 的提示词

> 先调用 dev_discover_nx，按 plan.findings 处理。用 adapt.py --check 比较本机配置。需要修复时另存独立配置，确认 verification.ok 和 output_check，再调用 nx_live_capabilities。分开列出安装线索、会话中可见的成员和实测结果。若会话不匹配，停止写操作。只启用本次任务必需的服务，遇到版本差异先检索本机 API，保留错误信息，勿自动重试写操作。

## 实机只读自检

1. 关闭其他测试客户端。在空闲 NX 会话打开测试件副本，先保存工作。
2. 在本目录运行 `.\.venv\Scripts\python.exe probe.py`，等终端提示后，90 秒内在 NX 通过 Alt+F8 播放本目录的 `nxak2_journal.py`。保留同目录的 channel.py 和 engineering.py。
3. 脚本依次调用 nx_status 和 nx_part_info。对照 NX 核对数量。没有工作零件时只能确认连通。若失败，记录版本及去敏错误，不要上传会话文件。

Journal 在前台同步等待，期间界面可能暂时无响应。成功返回零件信息后立即退出，否则接收窗口约 30 秒，进行中的请求可能延长等待。再次读取需要重新播放。退出时会清理会话文件。若异常中断，先确认旧 Journal 已结束，再移除残留的 `%USERPROFILE%\.nxak-v2\live-default.json`。

该文件含临时密钥，仅限本人读写。Windows 上请检查用户目录 ACL。消息认证不提供加密，无法隔离同账号下的其他程序。仅在可信本机使用，一次只连一个会话。

## 接入 Agent

以下为支持 mcpServers 的客户端配置示例。替换项目与 NX 安装目录，按需启用服务。请避免与 V1 同名工具同时加载。

```json
{
  "mcpServers": {
    "nxak2_api": {
      "command": "D:/NX-Agent-Kit/v2/.venv/Scripts/python.exe",
      "args": ["D:/NX-Agent-Kit/v2/serve.py", "api", "--root", "D:/Siemens/NX1872"]
    },
    "nxak2_runtime": {
      "command": "D:/NX-Agent-Kit/v2/.venv/Scripts/python.exe",
      "args": ["D:/NX-Agent-Kit/v2/serve.py", "runtime", "--root", "D:/Siemens/NX1872"]
    }
  }
}
```

- 文档服务依次调用 dev_environment、dev_api_index、dev_api_search。环境结果含本机安装路径，发给外部模型前请留意隐私。默认读取 NXBIN/Managed 下的 NXOpen*.xml 与 UGOPEN/NXOpen 下的 *.hxx。只使用可信安装目录。单文件最大 96 MiB。
- 未指定 --db 时，索引保存在用户目录的 .nxak-v2/docs.sqlite。切换安装或升级后手动重建。重建失败可能保留旧数据。搜索每次最多 25 条，HXX 只做启发式匹配，结果不能证明 Python 调用可用。
- 运行服务需要在播放 Journal 后及时调用 nx_status、nx_part_info。使用 Agent 时不要同时运行 probe.py，二者会争用会话。

## 使用新增服务

复制上面的 runtime 配置，将服务名改为 nxak2_inspect、nxak2_plan 或 nxak2_model，并把第二个参数 runtime 改成对应的 inspect、plan 或 model。用完关闭不需要的服务。

- inspect 使用同一个只读 Journal。先查询集合和特征，最后再调用 nx_part_info，因为它会结束监听。集合探测仅确认属性存在。清单只返回前 50 项，超出会标记 partial。名称最多 32 个可打印字符，标识仅在当前会话使用。结果可能包含内部命名，请注意隐私。nx_feature_health 中缺失的诊断为 null，不能当成零错误或完整质量检验。
- plan 不启动 NX。分拣计算从包裹前缘触发计时，以中心到达时完全伸出为目标。若 feasible 为 false，时间表只表示目标。滚筒按无滑移计算，传动比为电机与滚筒转速绝对值之比。两项均未模拟接触、加速度或驱动能力。
- api 的 dev_api_detail 与 dev_api_related 接收 qualified_name，如 M:Demo.Add(Int32)。前者按完整名称找重载，后者按父级范围找成员，最多 25 条。结果只提供标识和来源。

### 长方体实验（会修改当前零件）

1. 在 model 服务调用 prepare_test_box，传入 length、width、height，例如 100、60、20，单位 mm。只创建一份待处理 JSON，已有请求会拒绝覆盖。
2. 在 NX 中新建无几何体的毫米制测试零件。核对当前工作零件，结束只读 Journal，用 Alt+F8 单独播放 box_journal.py。核对弹窗尺寸后再确认。拒绝会消耗本次请求。若需放弃尚未播放的请求，可删除自己用户目录下的 .nxak-v2/pending-box.json。
3. 目标是在原点创建一个长方体，不自动保存、不做布尔运算。创建异常时尝试撤销。实机需要确认弹窗、单位、实体数量、尺寸和撤销行为。若发生异常，请检查模型并关闭测试件，不保存。切勿在生产零件中使用。

## 四孔底板验收步骤

仅用于本地测试。按上面的 runtime 示例分别配置 nxak2_files 和 nxak2_sketch，第二个参数分别填 files 和 sketch。两个服务共享一个待确认任务。无需启动只读桥。每次需要 NX 执行时，在 NX 里按 Alt+F8 播放本目录的 task_journal.py，核对目标零件、单位和参数，逐页确认。可在任何一页取消。

1. 用 nx_create_part 提交 path 为 plate01.prt 的新件任务并播放 Journal。只接受简单文件名，目录固定为 `%USERPROFILE%\.nxak-v2\test-parts`。新建只用毫米，已有文件会被拒绝。也可以手动打开无几何体的毫米制测试件来单测拉伸。
2. 在同一 sketch 服务中调用 nx_create_sketch，记录返回的 sketch_id。以下绘制、完成和拉伸均传这个 ID。调用 nx_sketch_rectangle，corner1 为 `{"x":0,"y":0}`，corner2 为 `{"x":100,"y":60}`。
3. 调用四次 nx_sketch_circle，diameter 均为 8。center 依次取 (12,12)、(88,12)、(88,48)、(12,48)，格式同上。先调用 nx_finish_sketch，再调用 nx_extrude，distance 为 20。收到 pending_manual_review 说明尺寸已提交，NX 尚未执行。
4. 检查当前工作零件与显示零件一致，播放 Journal 并确认。用 files 服务的 nx_task_status 传入 nx_extrude 返回的 task_id 查询。检查 XY 朝向、实体数 1、外形 100 × 60 × 20 mm、4 个直径 8 mm 通孔，理论体积约 115978.76 mm³。当前程序只自动检查单一实体，尺寸和孔位需额外核对。
5. 需要保存时才调用 nx_save_part，必须额外指定 path 为 plate01.prt，播放 Journal 并确认。保存会写入当前文件。关闭测试件后可用 nx_open_part 同样提交并确认打开。

**限制与恢复**

- 仅支持 XY 草稿，使用 NX 默认新草图平面，实际平面和方向需要实机核对。外形可用矩形、按顺序闭合且不自交的凹或凸多边形或圆。仅支持独立正向或反向拉伸，可设起始偏移。内圆须位于外形内且互不接触。草图拉伸暂不支持切除。已有实体可用 edit 服务单独切圆孔。
- 草稿存在当前进程内，重启会丢失。最多 16 份，可用 discard_draft 丢弃。每份最多 64 条线和 33 个圆。nx_finish_sketch 冻结草稿，成功提交任务后移除草稿。
- 待处理文件位于 `%USERPROFILE%\.nxak-v2\pending-task.json`，有效期 15 分钟。过期后播放一次 Journal 会拒绝并清除过期请求。任务文件及 receipts 目录只限本人访问。只在可信本机使用，不要导入他人提供的任务文件。
- 回执可能为 pending_manual_review、review_or_execution、completed、cancelled、expired 或 failed。completed 只说明 Journal 执行结束。失败或崩溃后请查看 NX 和磁盘的实际状态，不要自动重试。建模过程中发生异常会尝试撤销。文件操作没有自动回滚。长期停在 review_or_execution 时，先检查 NX 有无未处理弹窗。原有 prepare_test_box 使用独立流程，不提供该回执。

## 实体建模与测量

按 runtime 配置示例复制所需服务，将服务名和第二个启动参数分别改为对应名称，例如 nxak2_geometry 和 geometry。只启用需要的组。保留本目录内的 solid_ops.py，两个 Journal 都会从同目录加载它。

### 实机验收示例

用已保存的空白毫米制测试零件，保持显示零件与工作零件一致。每次只提交一个任务，所有新写操作要在 NX 播放 task_journal.py 并核对弹窗。任务状态用 files 的 nx_task_status 查询。建模不自动保存。

1. 在 primitive 调用 nx_box，参数为 `{"l":100,"w":60,"h":20}`。确认任务后核对实体尺寸。预期体积 120000 mm³，表面积 18400 mm²。
2. 在 NX 播放 nxak2_journal.py，在接收窗口内用 geometry 调用 nx_measure。核对体积、包围盒、实体 id 与 snapshot。两者都是字符串。测量依赖 NXOpen.UF，请先用上一步已知数值核对单位。读完可调用 runtime 的 nx_part_info 结束本次监听，或等约 30 秒。
3. 在 edit 调用 nx_hole。传入本次 body_id 和 snapshot，另填 `center={"x":12,"y":12}`、diameter 为 8、depth 为 22。确认后检查是否得到一个贯穿底板的孔。该工具从包围盒最高 Z 减去 start_offset 后沿 −Z 切除圆柱，适用于水平平板，不生成原生孔特征。
4. 再播放只读 Journal，重新测量。对本例可调用 nx_check_body，传入新 body_id、expected_volume 为 118994.69、tolerance 为 0.1。公差单位 mm³。即使体积匹配，也要核对孔位、直径和数量。
5. 若需倒角或圆角，用 nx_list_edges 获取当前边号和 snapshot。确认端点与目标边一致后，在 nx_chamfer 或 nx_edge_blend 中明确提供 edge_indices 数组，序号从 0 开始。每次改动后重新查询。勿复用旧序号。

### 范围与风险

- geometry 支持最多 32 个实体。nx_measure 给出体积、面积、面数、边数和包围盒，合计按各实体体积相加，重叠处会重复计入。nx_list_edges 最多给出前 80 条边。无法根据端点唯一识别时请取消，尤其是闭合曲线。测量不包含材料质量、接触和几何有效性诊断。
- edit 和 copy 需要 snapshot，它记录当前进程、工作零件、实体标签、边面顺序及部分测量值的摘要。选中对象发生变化时可能拒绝执行。它不能检测所有模型变化，仍需用户核对。每次最多显式选择 32 条边。
- primitive 只接受 create。nx_boolean 可对两个已有实体求并、差或交，消耗工具体，只接受单实体结果。nx_unite 一次只接收一个工具体。确认前核对对象和体积，失败后检查撤销结果。
- sketch 的 nx_revolve 接收已冻结、无内圆的凸多边形，旋转轴用两个 XY 点表示，不能横穿轮廓。角度 0.01 到 360 度，支持反向。以矩形 (0,2) 到 (10,4) 绕 X 轴转 360 度为例，理论体积约 376.9911 mm³。
- copy 的 nx_mirror 使用 XY、XZ 或 YZ 主平面加偏移，可能保留辅助基准面。直线与圆周阵列创建独立副本，count 含原件，结果总数最多 32 个。圆周整圈均分，非整圈包含终点。程序检查数量和体积，位置、碰撞、方向和关联性需实机复核。
- 以上为离线模拟通过的实验路径。NXOpen 构造器、枚举、单位、默认坐标系及撤销都需要目标版本实测。禁止将 completed 当作模型验收结论。

## 第四批实验工具

复制上文的 runtime 配置，将第二个参数改成需要的服务名，并给每个服务独立命名。额外保留同目录中的 workshop.py、workshop_tools.py 和 solid_ops.py。按需启用，安装步骤不变。每个读取请求需要正在运行的 nxak2_journal.py。每次写入都单独提交、结束只读监听、在 NX 播放 task_journal.py 并确认。可通过 files 服务中的 nx_task_status 查询回执。以下流程在模拟环境验收，真实 NX 版本、模块许可、枚举及单位须在本机核对。

### 沉孔与曲面

- machining 的两种孔都从目标实体包围盒最高 Z 减去 start_offset 后向下切削。仅用于水平平板，孔深和沉孔深度共用起点。先用 geometry 的 nx_measure 获取 body_id 对应的 id 和 snapshot。孔由两次布尔切除生成，任一步失败都会尝试撤销整组操作。
- 在 100 × 60 × 20 mm 无孔测试板上，调用 nx_counterbore_hole。使用中心 (15,15)、直径 8、深度 22、沉孔直径 16、沉孔深度 4。预期一个实体，上部直径 16、下部直径 8，理论体积约 118391.50 mm³。另用一块无孔板试 nx_countersink_hole，改为直径 16、夹角 90°，计算出的锥段深度为 4 mm。
- nx_helix 生成螺旋引导曲线，位置依赖 NX 默认设置。没有螺纹切削功能。
- surface 的 nx_list_faces 返回前 80 个面的编号、标签、类型、颜色、边数和 snapshot。nx_shell 仅支持去掉一个面并向内抽壳。不能唯一识别目标面时请取消。
- nx_loft 仅接受按 Z 递增的 2 到 12 个水平圆截面。示例参数 `{"profiles":[{"x":0,"y":0,"z":0,"r":15},{"x":2,"y":0,"z":25,"r":10}],"body":"sheet"}`。完成后用 nx_sheet_bodies 查询片体 id 和对应 snapshot，再交给 nx_thicken 加厚整张片体。片体快照仅含会话、片体和面标签，同标签下的几何变更仍需目视核对。

### 参数与显示

- 用 inspect 的 nx_list_features 获取 feature 标签，再用 parameters 的 nx_params 核对表达式。nx_set_param 的 values 按表达式名称填写，例如 `{"p1":35}`，同时提交本次 nx_params 返回的 snapshot。仅允许标记为 editable 的数值常量，不接受公式或任意代码。更新后核对下游特征。nx_expressions 只列出可见表达式，最多 100 条。表达式可能包含设计信息。
- display 的 nx_set_color 对一个实体和全部面应用 NX 色号 1 到 216。nx_set_face_color 需要同一实体的 face_tags 和 nx_list_faces 快照。nx_view 支持标准方向或 fit，nx_fit_view 只调整视图范围。

### STEP 交换

仅处理本人可信的测试文件。使用 `%USERPROFILE%\.nxak-v2\test-parts` 中的简单文件名，扩展名为 .stp 或 .step。最大 128 MiB，要求有 STEP Part 21 文件头和结束标记。这项检查无法证明文件安全或几何正确。

1. 导出前把毫米制测试件保存到上述目录，保持工作零件与显示零件相同。重新用 nx_measure 获取 snapshot，提交 nx_export_step，例如 path 为 plate01.step。确认后调用 AP214 转换器，导出实体。完成文件通过同目录硬链接发布，已有文件不会被覆盖，文件系统必须支持硬链接。
2. 导入时在 NX 手动准备一个没有几何体的毫米制空白测试件。nx_import 只填 path，导入前复核内容摘要和文件副本。导入不会自动保存。核对实体数、方向、尺寸与体积。
3. STEP 转换器、配置和许可可能因安装而异。转换失败后检查磁盘和 NX 会话。NX 撤销无法清除已经生成的外部文件，勿自动重试。

### 工程图与标注

在 NX 制图环境用 nx_create_drawing_sheet 创建 A3 或 A4 横向图纸和一个居中基本视图。选择第一或第三角投影。用 nx_list_drafting_views 查询当前图纸的视图标签。nx_list_dimensions 最多读取 50 个尺寸名称、标签和计算值，不含公差。

nx_create_dimension 是待实机验证的实验入口。选择同一实体上两条可见直边，使用 nx_list_edges 的编号和 snapshot、当前 view_id 及标注位置。仅尝试水平或竖直中点间标注，尚未实现公差和自定义名称。请核对视图投影、捕捉位置和尺寸关联。若当前绑定缺失或创建后无法读取有效尺寸，会报告失败并尝试撤销，不生成替代文本。

## 第五批实验工具

保留同目录内的 production.py 和 production_tools.py。只需要启用本次任务所需的服务。读操作通过 nxak2_journal.py，创建和导出需在 NX 手动播放 task_journal.py 并确认。测试均使用模拟 NX 对象，真实软件的构造器、许可、单位和结果仍需验证。

### 阶梯轴和批量创建

在一个空白毫米制测试件中，调用 batch 的 nx_batch，参数示例如下。整组使用一个撤销标记。此示例按顺序生成一根沿 X 的阶梯轴和一根沿 Z 的管件。

```json
{
  "ops": [
    {"op":"shaft","params":{"segments":[{"d":20,"l":10},{"d":12,"l":20}],"origin":[0,0,0],"dir":[1,0,0]}},
    {"op":"tube","params":{"od":20,"id":10,"h":40,"origin":[50,0,0],"dir":[0,0,1]}}
  ]
}
```

确认前检查每一项。预计两个独立实体，理论体积分别为 1720π 和 3000π mm³。Journal 每步都检查新增实体数量和体积。若失败则停止并尝试撤销整批，需在 NX 复核。nx_task_status 的 failed_item 从 1 开始计数。nx_task_history 只读待确认编号和近期回执，不含模型、文件路径或执行代码。任务过期、失败或回执丢失时勿自动重试。

- 每批 1 到 12 项，最多 32 个实体，任务文件不超过 32 KiB。仅接受 box、sphere、cylinder、cone、shaft、tube、vpulley 的独立创建参数，须显式提供原点和适用的方向。禁止嵌套、脚本、文件操作和依赖上一项的实体引用。按单次任务执行，不在后台排队。
- rotary 服务允许单独调用 nx_shaft、nx_tube 和 nx_vpulley。阶梯轴按 d、l 分段，连续等径段应先合并。V 带轮使用外径 outer_d、内孔 bore 和槽数 grooves，槽底平宽固定为节距的 20%。这是几何毛坯，不含轮毂、键槽、减重孔和标准选型。不能据此直接出生产图。

### 测量与干涉

用 nx_measure 读取当前实体标签。nx_min_distance 返回两个实体间的最小距离和最近点，nx_measure_distance 检查同一实体的两条边。距离为零不能说明发生实体重叠。nx_interference 依赖 NX 的面干涉分析，区分干涉、仅接触和分离。缺少绑定或返回不确定结果时报告错误，不创建临时相交实体。

nx_select_topology 按边或面的包围盒中心坐标及可选边长筛选，最多返回 80 个匹配项。它提供候选对象，不能保证语义唯一。边号或面号超过修改工具限制时请勿直接提交写操作。

### 文字与导出

- 读图纸文字用 nx_list_annotations。nx_create_note、nx_create_roughness、nx_create_title_block 只生成文字注释，须指定当前图纸名。Ra 文字没有原生粗糙度符号及其关联，标题文字没有标准图框。check_dimension_tolerance 读取 nx_list_dimensions 返回的计算值，按给定公称值和上下偏差比较，单位与读取值一致。它不写公差，也不检验实物。
- reports 中的 nx_export_pdf 按 sheet_name 核对当前图纸，nx_export 选择 stl 时输出工作零件的全部实体，选择 step 时转入第四批 STEP 流程。只允许测试目录下未占用的简单文件名。PDF 检查文件头和结束标记，二进制 STL 检查三角形记录长度和数值。目标文件系统需要支持硬链接。导出后请再次打开，人工核对页数、图纸范围、网格、单位和比例。文件格式检查不保证几何或文字正确。

## 第六批实验工具

- 草稿示例。用 nx_sketch_rectangle 建 40 × 30 mm 矩形，将 sketch_id 作为 sketch 传给 nx_sketch_add_dimension，指定 kind=horizontal、ref1=0、value=80。用 nx_sketch_status 查顶点，给第 2 号边指定 40 应报冲突并保持宽度 80。nx_sketch_solve 重算闭合凸轮廓，nx_sketch_add_constraint 支持水平或垂直。线段和内圆分别从 0 编号，内圆尺寸用 diameter。约束仅在进程内有效，不生成 NX 原生约束或自由度报告。
- direct 通过 nx_datum_plane 准备基准平面。执行后用 nx_list_planes 读取最多 32 个平面。nx_trim 仅支持用一个基准平面修剪单个实体，使用 nx_measure 快照，务必在副本核对保留侧。nx_move_face 使用 nx_list_faces 的快照和 1 至 16 个面标签进行平移。
- assembly 的 nx_tree 最多返回 60 个组件，深度上限 12。nx_list_attributes 列出至多 30 个工作部件标量字符串属性，nx_set_attribute 需要对应快照。注意组件名称和属性可能含敏感数据。nx_motion_status 和 nx_motion_preflight 仅检查运动对象集合，不创建机构或求解运动。direct 和 assembly 的写任务均需在 NX 内播放 task_journal.py 并确认。
- background 默认关闭。仅在信任安装路径且允许消耗 NX 许可证时，给第二条配置命令追加 --background，使用新的配置文件名。需 Windows 和 NXBIN/run_journal.exe 或 UGII/run_journal.exe。调用 nx_background_submit 会直接启动独立进程，无交互确认，在空会话创建一个毫米制实体。支持长方体、球、圆柱、圆锥、阶梯轴、套筒、简化带轮、带键槽带轮、简化法兰、带孔板、阵列倒角孔板、凹凸多边形拉伸、回转和圆弧拉伸。不可指定脚本或输出路径。用 task_id 调用 nx_background_status 和 nx_background_result。通过 nx_background_inspect 或 nx_background_compare_holes 可重开已核验的任务副本并分析孔位，详见 [后台任务](BACKGROUND.md)。用户主目录下 .nxak-v2/jobs/任务号 中的长方体保存为 block.prt，其他形状为 model.prt。运行器超时 600 秒，状态异常时先查本机进程和文件，不自动重试。

## 第七批兼容入口

按需启动 serve.py compat 或 serve.py guide。两者默认关闭。生成配置时可追加 --guide 启用本地排查工具。使用前检查 MCP 发布的参数定义。files、sketch、compat、drafting 遇到未声明的顶层参数会拒绝请求。每次只提交一项写任务，手动播放 task_journal.py 并核对回执后再继续。

1. files 中用 nx_new_part 传入 label=底板，默认补 .prt。nx_legacy_open_part 仅接受测试目录内的简单文件名。nx_save 仅保存同名工作部件，不支持另存覆盖。
2. 同一个 sketch 进程中调用 nx_sketch_new，把 sketch_id 作为 sketch 交给 nx_sketch_add_line 顺序画闭合凸轮廓。nx_sketch_add_circle 的 radius 是半径。用 nx_sketch_close 冻结草稿，再将 sketch_id 交给 nx_extrude 或 nx_revolve。
3. 也可直接在 compat 用 nx_legacy_extrude 或 nx_legacy_revolve 提交有序 XY 点对象数组。旋转轴以平面内的起点和方向向量表示。仅支持在无实体的毫米测试件中创建单个独立实体。用 nx_inspect 读数量，nx_edges 获取边索引和快照，供 nx_fillet 或 nx_legacy_chamfer 使用。每次编辑后更新快照。
4. nx_legacy_hole 仅从包围盒顶部沿负 Z 切直孔，nx_pattern 仅沿主轴线性复制，nx_mirror_body 仅按主平面和偏移复制。三者需要 geometry 的 nx_measure 快照。nx_legacy_shell 需要 surface 的 nx_list_faces 快照和一个面索引。
5. 用 guide 的 nxak_operation_info 查询可用步骤和参数。示例需要替换为当前设计数据。nxak_plan_program 可把受限程序展开为可复核的[组合计划](COMPOUND.md)。nxak_journal_review 提供代码审阅和可选隔离编译诊断。两者都不执行用户源码。
6. guide 的 dev_api_examples 接收方法名，例如 CreateBlockFeatureBuilder。静态查找项目内固定的 Python 文件，返回至多五条调用表达式和位置，不能证明实机可执行。dev_api_errors 仅接收脱敏后的短错误摘要，按关键词返回建议，不读取日志、不修改代码、不重发任务。

## 第八批圆弧与标注

在无实体的毫米测试件中试用。所有模型和图纸写入仍需播放 task_journal.py 并手动确认。以下流程仅通过离线测试。

1. sketch 服务调用 nx_create_sketch。将返回的 sketch_id 传给 nx_sketch_arc，另传 center 为 {"x":0,"y":0}、radius 为 10、start_angle 为 0、end_angle 为 90、closure 为 sector。旧名 nx_sketch_add_arc 用 sketch、cx、cy、radius、start_deg、end_deg 和 closure。
2. 角度以度为单位，从正 X 轴逆时针计算，终角减起角须在 0 和 360 之间。sector 用两条半径封闭，chord 用弦封闭。仅支持空草稿内单个固定轮廓，不支持混合曲线、约束求解或旋转。NX 内用原生圆弧创建截面。调用 nx_finish_sketch 后用 nx_extrude 拉伸 5 mm。上述扇形预期体积约 392.6991 mm³，改用弓形则约 142.6991 mm³。体积检查相对容差为 0.1%，绝对容差为 1e-8 mm³，失败时尝试撤销。
3. 在当前工程图用 nx_list_drafting_views 获取 view_id，用 geometry 的 nx_list_edges 获取 body_id 对应的边索引和 snapshot。对圆边调用 nx_create_radius_dimension 或 nx_create_diameter_dimension，传入 view_id、body_id、edge_index、pos_x、pos_y、snapshot、expected_mm。最后一项为独立核对的预期半径或直径。新标注必须恰好一个，计算值不符则尝试撤销。不支持自定义名称和公差。圆边拾取和径向标注构建器的 Python 接口需在本机核对，失败后先检查图纸和回执。

## 第九批会话和图纸操作

按需启动 serve.py session。默认 runtime 工具数量不变。nx_release 要求当前只读 Journal 结束监听，不退出 NX，也不关闭零件。此操作不影响独立的预览窗口。

### 撤销当前预览任务

1. 准备一项 solid、extrude、revolve 或 engineering 任务并记录 task_id。仅在需要交互撤销时播放 preview_journal.py，保持 channel.py 和 task_journal.py 在同目录。普通 task_journal.py 不增加等待时间。
2. 在 NX 确认后执行建模。成功后同步等待约 20 秒，期间 NX 前台被占用。通过 session 服务调用 nx_undo，传入刚才的 task_id。nx_legacy_undo 只支持相同任务和 count=1。请求仅在当前窗口有效，不能撤销历史任务或手动编辑。
3. requested 表示已收到请求。还要在 NX 对话框确认撤销。未请求、超时或拒绝时保留已执行的修改。最后用 files 的 nx_task_status 核对回执。rolled_back 表示撤销调用正常返回，completed 表示保留修改。review_unavailable 表示建模后无法完成预览交互，rollback_uncertain 表示无法确认撤销结果。异常时检查模型，不重发写任务。
4. files 的 nx_close_part 要求传入测试目录中的简单 .prt 文件名 path，仅支持 save=false。只能关闭已保存、未修改、单独加载的非装配工作部件，须与显示部件相同。先保存并确认回执，再独立提交关闭任务。全程不会主动丢弃未保存的修改。
5. drafting 的 nx_list_drafting_views 会返回 sheet_id 和 snapshot。将两者传给 nx_update_views，用普通 task_journal.py 确认刷新当前图纸中过期的视图。仅接受含 1 至 50 个视图的图纸，刷新前后核对图纸和视图标签。标签一致无法证明视图内容正确，需在 NX 核对。
6. assembly 的 nx_motion_preflight 将读取失败的集合列入 unavailable，对应数量为 null。仅确认空集合时才列入 missing。尚未执行运动求解。

## 第十批运动计算与模型编辑

### 本地运动计算

通过 serve.py motion 单独启动。同一进程保留一套计算模型，重启即清空。以下是两秒移动 20 mm 的滑块示例。

1. nx_motion_setup 返回 study。后续调用均传入该值。重复调用可查数量，reset=true 会清空并更换编号。
2. 两次调用 nx_motion_link。底座用 name=base、bodies=["1"]、fixed=true，滑块用 name=slider、bodies=["2"]。标签仅用于本地分组，未查询 NX。最多 16 个构件，首个固定。
3. nx_motion_joint 指定 joint_type=prismatic、link1=base、link2=slider、origin=[0,0,0]、axis=[0,0,1]。返回的 joint 与子构件名相同。按从固定端向外的顺序连接，所有轴线均用初始世界坐标表示。
4. nx_motion_driver 指定 joint=slider、value=10。移动副单位为 mm/s，旋转副 revolute 为度/秒，按右手定则。每个关节均需指定恒速，零表示静止。
5. nx_motion_solve 指定 link=slider、point=[0,0,1]、duration_s=2、steps=2。初始世界坐标点的 Z 值依次为 1、11、21 mm。支持 1 至 100 个区间，时间上限 3600 秒。

计算结果标记 nx_executed=false。该服务不创建 NX 机构，不调用 NX Motion，不求解闭环、碰撞、动力学或载荷。assembly 下的两个只读工具仍用于查看 NX 会话。

### 实验性建模与制图

先用 adapt 的 nx_live_capabilities 核对构建器是否可见。仅在测试副本使用，需在 NX 内播放 task_journal.py 并确认。以下绑定尚未实机验证。

- nx_create_projected_view 使用 nx_list_drafting_views 的 sheet_id、snapshot 和父视图标签 parent_view_id，传入纸内坐标 x、y。当前图纸须少于 50 个视图。提交后检查同一图纸是否只新增一个视图，方向、比例和重叠需人工复核。
- nx_delete_body 使用 nx_measure 的 snapshot 和只含一个标签的 body_tags，至少保留一个实体。nx_delete_face 使用 nx_list_faces 的 snapshot、body_id、face_tags，只支持修补模式，选择同一实体的 1 至 8 个面，不能选中全部面。
- 删除前后比较其余实体快照与片体标签。发现误删、其他实体快照改变或所选面仍在时尝试撤销。快照只包含部分几何信息，无法排除所有关联特征变化。核对特征树和模型后再单独保存。

## 第十一批受限脚本、窗口和文字注释

scripts 和 gui 默认关闭。以下流程需要在 Windows 与 NX 测试环境中验收。

### 脚本与回执

1. 使用 serve.py scripts。先在 NX 内播放 nxak2_journal.py，在 adapt 的 nx_live_capabilities 结果中读取 live.work_part_tag。核对当前毫米测试件。可用 session 的 nx_release 结束只读监听。
2. 调用 nx_script_execute，传入字符串 expected_work_part_tag 和下面示例的 code。nx_exec 与 nx_gui_script 共享这一实现。请求只生成待确认任务，run_id 由服务生成。
3. 在 NX 内播放 task_journal.py，核对零件和参数后确认。用 nx_script_report 查询 run_id。completed 时 verified_steps 表示通过新增实体数量与体积校验的步数。建模失败会尝试撤销整个批次，failed_item 可指示失败步骤。状态不明时不要自动重发。

~~~python
box(l=40, w=20, h=5, origin=[0, 0, 0])
sphere(d=6, center=[50, 10, 5])
~~~

每次 1 至 12 条，最多 4096 个字符。支持 box、sphere、cylinder、cone、shaft、tube、vpulley 的具名常量参数。只解析调用结构，不支持导入、变量、循环、动态表达式或直接调用 NXOpen。V1 的任意 Python 脚本、同步执行、用户自定义断言与超时参数未迁移。

### Windows 窗口检查

在外部虚拟环境安装 pywin32 和 psutil。使用 UIA 统计时另装 pywinauto。示例命令如下。

~~~powershell
.\.venv\Scripts\python.exe -m pip install pywin32 psutil pywinauto
.\.venv\Scripts\python.exe serve.py gui --root "D:\Siemens\NX1872"
~~~

- nx_gui_observe 只统计指定安装目录 NXBIN 或 UGII 下 ugraf.exe 的可见窗口。nx_gui_observe_pywinauto 在独立进程统计直接子控件数，每个窗口返回值上限为 100，超时 30 秒。不返回窗口标题或控件文本。
- 仅识别唯一、前台、标题为“打开”或“Open”的标准对话框，同时检查所属进程、父窗口和按钮。符合条件时返回一次性 dialog_token，30 秒内可传给 nx_gui_cancel_open_dialog。本机确认后再次检查，最多发送一次取消消息。结果为 unknown 时请人工核对。自定义 NX 对话框可能无法识别。
- Windows 逻辑只有模拟测试，尚未验证真实窗口层次和按钮。

### 删除单行文字

drawings 下先调用 nx_list_annotations。仅当 partial=false 时，用返回的 id 作为 annotation_id，连同精确 text 和 snapshot 调用 nx_delete_annotation，再在 NX 播放 task_journal.py 确认。工作部件最多 30 条文字，目标须为单行、可打印、无尖括号且不超过 140 个字符。检查已有待删除对象，核对其余文字是否保留。不能删除原生尺寸、形位公差或粗糙度符号。检查关联对象后再决定是否保存。

## 来源与迁移记录

[可复现的源码检查](PROVENANCE.md)列出了本次比较使用的 V1 快照、开发包、检查范围与已知限制。

旧版 DEV-A 至 DEV-F 共 246 条校验记录匹配。对其中 66 个 Python 文件与 V1 非资源区 Python 文件做连续十行文本比对，忽略空白、空行与整行注释，未发现相同片段。此检查覆盖有限，不能证明原创或授权完整。旧包的授权说明仍有待核实之处，本目录没有导入旧交付包源码。保留仓库原有许可证与第三方声明。

迁移顺序为先核对真实 NX 文档和只读会话，再逐项对照 V1 的调用参数、结果、权限和失败行为。写操作与扩展加载需单独验收。通过前保持 V1 默认入口不变。
