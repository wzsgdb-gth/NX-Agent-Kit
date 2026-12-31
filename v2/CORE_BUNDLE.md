# 07.69.0 标准库核心包

从源码根目录用 Python 3.12 运行。下列命令既不装 pip 包，也不需要 UG、旧版目录或插件库。使用新的本机目录。验证通过后可将 core.zip 与 core.zip.sha256 一起保存，单独解压 core.zip 即可使用离线入口。

~~~powershell
$out = Join-Path $env:LOCALAPPDATA 'NXAK-07690-check'
New-Item -ItemType Directory -Path $out -ErrorAction Stop
python -I -S -B v2/core_bundle.py build "$out/core.zip"
python -I -S -B licensing/check_core_independence.py "$out/core.zip"
python -I -S -B v2/core_bundle.py check "$out/core.zip" --report "$out/check.json"
~~~

离线包支持计划校验、状态与回执检查等控制逻辑。MCP 服务、全部环境检查和完整后台提交需要对应适配器，不能用精简包代替完整试用包。正式接入 UG 时仍需官方运行环境和许可。已批准的 MCP 和 Skill 使用独立插件宿主，停用宿主不改变核心安装。

## 历史功能

核心包保留控制流程、版本管理、只读桥与预览桥的编译输入、NX 后台适配和实体测量。插件宿主、原生 MCP 角色服务、V1 目录及客户端配置不随包分发。可选插件宿主由独立的 plugins.zip 分发，使用同级 nxak-plugins 安装库。使用 Windows 外部 Python 3.12，无需 pip 安装。实际建模仍需本机 NX 和对应许可，实时桥编译还需 .NET Framework 编译器。

07.34 用 [part_inspect.py](MEASURE.md#已保存零件检查) 读取毫米实体的包围盒、尺寸、面积、体积与面边数。

07.33 可用标准库离线核对内部目录、发布白名单、服务实际导出的完整清单。参数依次为三个本地 JSON 路径。前两份可用纯名称列表，最后一份须带输入声明。支持数组或 tools 对象。只核对范围，不推断工具行为。缺失、多出、无声明或白名单超出目录时返回非零。完整包可再检查原生角色。

~~~powershell
python -I -S -B core_migration.py --release --scope-only $inventory $allowed $observed
~~~

07.32 可对同一已保存毫米件做[两次独立测量](MEASURE.md#两次独立测量)，对照两套 NX 安装，或复核单套安装的重复性。

07.31 可在安装目录 v2 下用标准库核对三个独立适配入口。将 $catalog 换成旧工具 JSON 清单路径。仅有名称时需先采集参数定义。其他工具请用完整包检查。两项[规划计算](PLANNERS.md)可离线运行，[实体测量](MEASURE.md)另需 NX。

~~~powershell
python -I -S -B core_migration.py --adapters-only $catalog
python -I -S -B planners.py call nx_roller_conveyor_plan
python -I -S -B planners.py call nx_sorting_cycle_plan
~~~

07.30 支持[后台执行器选择](MACHINE_PLAN.md#后台执行器选择)，覆盖 NXBIN 和 UGII 两种布局。

07.29 增加[前后台历史几何复核](MODEL.md#前后台历史几何复核)。可在没有 NX 和插件的环境核对本用户保存的记录。

## 解压即用

从可信来源取得核心包和同名 .zip.sha256，核对发行摘要后解压至新目录。在核心包 v2 下执行。

~~~powershell
python -I -S -B core_check.py
python -I -S -B model.py plan ..\tools\preview2\mixed.json --intent create
python -I -S -B machine_plan.py
python -I -S -B agent_local.py sessions
~~~

第一条执行隔离自检，阻止外部进程和网络访问，NX 调用由测试替身代替。第二条仅校验计划。第三条使用 Windows PowerShell 检查本机安装。第四条双次核对安装与进程，列出前台会话选择参数。自检通过不能证明许可证、现场会话或实际建模可用。

- [一条命令准备前台桥或后台任务](MACHINE_PLAN.md#一条命令准备任务)
- [建模与任务查询](MODEL.md) 和 [后台验收](BACKGROUND_READY.md)
- [按进程或安装指纹匹配只读桥、预览桥和后台执行器](MACHINE_PLAN.md) 和 [只读桥核对](BRIDGE_CHECK.md)
- [已保存零件测量](MEASURE.md) 仅使用 read 命令，serve 需完整版与 MCP 依赖。

## 独立安装及回退

从与目标核心包相同版本的可信工具目录运行。把路径替换为本机路径，报告使用尚不存在的新文件。每个步骤成功后再进行下一步。

~~~powershell
$zip = 'D:\Releases\NXAK-07.15.1-core.zip'
$report = 'D:\Releases\core-offline.json'
$store = Join-Path $env:LOCALAPPDATA 'NXAK-Releases'
python -I -S -B core_bundle.py verify $zip
python -I -S -B core_bundle.py check $zip --report $report
if ($LASTEXITCODE) { throw 'Core checks failed' }
$r = python -I -S -B core_bundle.py install $zip --store $store | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Install failed' }
python -I -S -B core_bundle.py activate $r.package_sha256 --report $report --store $store
python -I -S -B core_bundle.py status --store $store
$active = python -I -S -B core_bundle.py path --store $store | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'No verified active release' }
python -I -S -B (Join-Path $active.directory 'machine_plan.py')
~~~

verify 核对固定清单和摘要。check 还逐项比对可信工具目录的源码，在新的临时目录中运行完整核心自检。只接受对应版本的核心包。校验和本地报告都不能认证未知来源，请保护工具目录、报告和安装库。

安装在 $store 下的 nxak-core 子目录，与完整版分开。首次安装没有上一版。升级后可执行以下命令退回上一个已验收且内容未变的版本。再次调用 path 获取当前路径，已运行的进程不切换。不要在安装目录保存试验产物或生成字节码。

~~~powershell
python -I -S -B core_bundle.py rollback --store $store
~~~

## 07.15.1 与历史任务

Windows 并发创建任务目录时允许同一绝对路径带扩展长度前缀。建模入口源码摘要随修复变化，旧版准备的授权不用于新版本。已提交过的任务请保留原登记，用下方命令核对，勿因版本变化重新提交。核心版与同版完整版使用相同建模代码和用户任务目录。

## 跨版本复核

在当前可信发行包的 v2 目录运行。保留原 Windows 账户、原 NX 安装和原输出目录。将 $job 设为此次任务的输出绝对路径，$approval 设为其 64 位审批摘要，$store 沿用安装时的目录。多套 NX 时追加 --root 和原安装路径。

~~~powershell
python -I -S -B history_review.py --store $store --output $job --review $approval
~~~

如任务来自完整安装库，改用 --full-store 指定 core_versions.py 的安装库。工具按摘要顺序检查最多 64 个验收有效的版本，跳过损坏项。它核对原包与安装树，按原审批中的代码摘要筛选，仅允许 model.py 与当前版本不同。当前程序重建其余绑定并复查回执。不会导入旧代码、切换版本、重放任务或启动 NX。安装探测可调用本机 PowerShell。

- 退出 0 且 historical_verified 表示历史结果可核对。matched_packages 列出所有匹配包，多个版本可能共用建模代码，不能据此确定唯一发行版。
- 退出 3 且 incomplete 表示绑定匹配但结果证据不完整，按 progress 检查各项。禁止自动重试。
- 退出 2 且 unverified 表示证据不足。检查原版本是否仍在库中、安装与输出位置、程序文件字节及记录是否有变化。不要重新审批来补记录。

本地摘要仅用于一致性检查。复核不证明当前许可证可用，也不重新测量零件。

## 从可信源码打包

~~~powershell
python -I -S -B core_bundle.py build $zip
~~~

输出文件和摘要必须不存在。完整版的 core_gate.py 也会隔离复测相同的核心子集，并在 standalone_core 中记录结果与核心包摘要。
